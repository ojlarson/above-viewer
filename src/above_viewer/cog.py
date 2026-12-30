"""Pure-Python TIFF / BigTIFF Cloud-Optimized GeoTIFF (COG) metadata inspector.

Requires only the Python standard library so catalog generation and validation
work everywhere without GDAL/rasterio installed.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

COMPRESSION_NAMES: dict[int, str] = {
    1: "None",
    5: "LZW",
    7: "JPEG",
    8: "Deflate",
    32773: "PackBits",
    32946: "Deflate (old)",
    50000: "ZSTD",
    50001: "WebP",
}

TYPE_SIZES: dict[int, int] = {
    1: 1,   # BYTE
    2: 1,   # ASCII
    3: 2,   # SHORT
    4: 4,   # LONG
    5: 8,   # RATIONAL
    6: 1,   # SBYTE
    7: 1,   # UNDEFINED
    8: 2,   # SSHORT
    9: 4,   # SLONG
    10: 8,  # SRATIONAL
    11: 4,  # FLOAT
    12: 8,  # DOUBLE
    16: 8,  # LONG8 (BigTIFF)
    17: 8,  # SLONG8 (BigTIFF)
    18: 8,  # IFD8 (BigTIFF)
}

TAG_SUBFILE_TYPE = 254
TAG_IMAGE_WIDTH = 256
TAG_IMAGE_LENGTH = 257
TAG_BITS_PER_SAMPLE = 258
TAG_COMPRESSION = 259
TAG_SAMPLES_PER_PIXEL = 277
TAG_PREDICTOR = 317
TAG_TILE_WIDTH = 322
TAG_TILE_LENGTH = 323
TAG_SAMPLE_FORMAT = 339
TAG_PIXEL_SCALE = 33550
TAG_TIEPOINT = 33922
TAG_GEO_KEY_DIRECTORY = 34735
TAG_GEO_ASCII_PARAMS = 34737
TAG_GDAL_METADATA = 42112
TAG_GDAL_NODATA = 42113

GEOKEY_PROJECTED_CS_TYPE = 3072
GEOKEY_GEOGRAPHIC_CS_TYPE = 2048


class CogInspectError(ValueError):
    """Raised when a TIFF/BigTIFF file cannot be parsed or is truncated."""


@dataclass
class OverviewInfo:
    """Metadata describing a single internal COG overview IFD."""

    level: int
    width: int
    height: int
    tile_width: int
    tile_height: int
    ifd_offset: int

    @property
    def tiles_x(self) -> int:
        return math.ceil(self.width / self.tile_width) if self.tile_width else 0

    @property
    def tiles_y(self) -> int:
        return math.ceil(self.height / self.tile_height) if self.tile_height else 0

    def to_dict(self) -> dict[str, int]:
        return {
            "level": self.level,
            "width": self.width,
            "height": self.height,
            "tileWidth": self.tile_width,
            "tileHeight": self.tile_height,
            "tilesX": self.tiles_x,
            "tilesY": self.tiles_y,
        }


@dataclass
class CogMetadata:
    """Parsed metadata for a Cloud-Optimized GeoTIFF."""

    path: Path
    file_size: int
    bigtiff: bool
    byte_order: str
    width: int
    height: int
    tile_width: int
    tile_height: int
    samples_per_pixel: int
    bits_per_sample: list[int]
    sample_format: list[int]
    compression: int
    predictor: int | None
    nodata: str | None
    pixel_scale: tuple[float, float] | None
    origin: tuple[float, float] | None
    extent: tuple[float, float, float, float] | None
    epsg: int | None
    geo_ascii: str | None
    gdal_metadata: str | None
    first_ifd_offset: int
    overviews: list[OverviewInfo] = field(default_factory=list)

    @property
    def is_tiled(self) -> bool:
        return self.tile_width > 0 and self.tile_height > 0

    @property
    def compression_name(self) -> str:
        return COMPRESSION_NAMES.get(self.compression, f"Unknown({self.compression})")

    @property
    def is_cog(self) -> bool:
        """Heuristic COG check: tiled, has internal overviews, and header IFD near file start."""
        if not self.is_tiled or not self.overviews:
            return False
        # Real COGs place IFD chain right at the beginning of the file (typically < 64 KB).
        return self.first_ifd_offset < 1_048_576 and all(
            ov.tile_width > 0 and ov.tile_height > 0 for ov in self.overviews
        )

    def to_dict(self) -> dict[str, object]:
        data: dict[str, object] = {
            "file": self.path.name,
            "fileSize": self.file_size,
            "bigtiff": self.bigtiff,
            "isCog": self.is_cog,
            "isTiled": self.is_tiled,
            "width": self.width,
            "height": self.height,
            "tileWidth": self.tile_width,
            "tileHeight": self.tile_height,
            "samplesPerPixel": self.samples_per_pixel,
            "bitsPerSample": self.bits_per_sample,
            "sampleFormat": self.sample_format,
            "compression": self.compression,
            "compressionName": self.compression_name,
            "predictor": self.predictor,
            "nodata": self._parsed_nodata(),
            "epsg": self.epsg,
            "geoAscii": self.geo_ascii,
            "firstIfdOffset": self.first_ifd_offset,
            "overviewCount": len(self.overviews),
            "overviews": [ov.to_dict() for ov in self.overviews],
        }
        if self.pixel_scale is not None:
            data["pixelScale"] = [self.pixel_scale[0], self.pixel_scale[1]]
        if self.origin is not None:
            data["origin"] = [self.origin[0], self.origin[1]]
        if self.extent is not None:
            data["extent"] = list(self.extent)
        return data

    def _parsed_nodata(self) -> int | float | str | None:
        if self.nodata is None or self.nodata == "":
            return None
        try:
            if "." in self.nodata:
                return float(self.nodata)
            return int(self.nodata)
        except ValueError:
            return self.nodata


def _read_exact(fh: BinaryIO, offset: int, size: int, file_size: int) -> bytes:
    if offset < 0 or offset + size > file_size:
        raise CogInspectError(
            f"Truncated TIFF: requested {size} bytes at offset {offset} (file size {file_size})"
        )
    fh.seek(offset)
    data = fh.read(size)
    if len(data) != size:
        raise CogInspectError(
            f"Short read at offset {offset}: expected {size} bytes, got {len(data)}"
        )
    return data


def _unpack_ints(raw: bytes, tiff_type: int, count: int, endian: str) -> list[int]:
    if tiff_type == 3:
        fmt = f"{endian}{count}H"
    elif tiff_type == 4:
        fmt = f"{endian}{count}I"
    elif tiff_type in (16, 18):
        fmt = f"{endian}{count}Q"
    elif tiff_type == 1:
        fmt = f"{endian}{count}B"
    else:
        return []
    return list(struct.unpack(fmt, raw[: count * TYPE_SIZES[tiff_type]]))


def _read_ifd(
    fh: BinaryIO,
    offset: int,
    file_size: int,
    endian: str,
    bigtiff: bool,
) -> tuple[dict[int, tuple[int, int, bytes]], int]:
    if bigtiff:
        count = struct.unpack(f"{endian}Q", _read_exact(fh, offset, 8, file_size))[0]
        entry_size = 20
        inline_limit = 8
        entries_raw = _read_exact(fh, offset + 8, count * entry_size, file_size)
        next_off_bytes = _read_exact(fh, offset + 8 + count * entry_size, 8, file_size)
        next_offset = struct.unpack(f"{endian}Q", next_off_bytes)[0]
    else:
        count = struct.unpack(f"{endian}H", _read_exact(fh, offset, 2, file_size))[0]
        entry_size = 12
        inline_limit = 4
        entries_raw = _read_exact(fh, offset + 2, count * entry_size, file_size)
        next_off_bytes = _read_exact(fh, offset + 2 + count * entry_size, 4, file_size)
        next_offset = struct.unpack(f"{endian}I", next_off_bytes)[0]

    tags: dict[int, tuple[int, int, bytes]] = {}
    wanted = {
        TAG_SUBFILE_TYPE,
        TAG_IMAGE_WIDTH,
        TAG_IMAGE_LENGTH,
        TAG_BITS_PER_SAMPLE,
        TAG_COMPRESSION,
        TAG_SAMPLES_PER_PIXEL,
        TAG_PREDICTOR,
        TAG_TILE_WIDTH,
        TAG_TILE_LENGTH,
        TAG_SAMPLE_FORMAT,
        TAG_PIXEL_SCALE,
        TAG_TIEPOINT,
        TAG_GEO_KEY_DIRECTORY,
        TAG_GEO_ASCII_PARAMS,
        TAG_GDAL_METADATA,
        TAG_GDAL_NODATA,
    }
    for i in range(count):
        entry = entries_raw[i * entry_size : (i + 1) * entry_size]
        if bigtiff:
            tag, tiff_type, val_count, val_raw = struct.unpack(f"{endian}HHQ8s", entry)
        else:
            tag, tiff_type, val_count, val_raw = struct.unpack(f"{endian}HHI4s", entry)
        if tag not in wanted:
            continue
        unit_size = TYPE_SIZES.get(tiff_type, 0)
        byte_len = val_count * unit_size
        if byte_len <= inline_limit:
            data = val_raw[:byte_len]
        else:
            val_offset = struct.unpack(
                f"{endian}Q" if bigtiff else f"{endian}I",
                val_raw,
            )[0]
            if byte_len > 65_536:
                continue
            data = _read_exact(fh, val_offset, byte_len, file_size)
        tags[tag] = (tiff_type, val_count, data)
    return tags, next_offset


def _get_first_int(tags: dict[int, tuple[int, int, bytes]], tag: int, endian: str) -> int | None:
    if tag not in tags:
        return None
    tiff_type, val_count, data = tags[tag]
    vals = _unpack_ints(data, tiff_type, val_count, endian)
    return vals[0] if vals else None


def _get_ints(tags: dict[int, tuple[int, int, bytes]], tag: int, endian: str) -> list[int]:
    if tag not in tags:
        return []
    tiff_type, val_count, data = tags[tag]
    return _unpack_ints(data, tiff_type, val_count, endian)


def _get_ascii(tags: dict[int, tuple[int, int, bytes]], tag: int) -> str | None:
    if tag not in tags:
        return None
    _, _, data = tags[tag]
    return data.rstrip(b"\x00").decode("utf-8", errors="replace")


def _get_doubles(tags: dict[int, tuple[int, int, bytes]], tag: int, endian: str) -> list[float]:
    if tag not in tags:
        return []
    tiff_type, val_count, data = tags[tag]
    if tiff_type != 12 or len(data) < val_count * 8:
        return []
    return list(struct.unpack(f"{endian}{val_count}d", data[: val_count * 8]))


def _extract_epsg(geo_keys: list[int]) -> int | None:
    if len(geo_keys) < 4:
        return None
    projected = None
    geographic = None
    for i in range(4, len(geo_keys), 4):
        if i + 3 >= len(geo_keys):
            break
        key_id, tiff_tag_loc, count, value_offset = geo_keys[i : i + 4]
        if key_id == 0:
            break
        if tiff_tag_loc == 0 and count == 1 and value_offset not in (0, 32767):
            if key_id == GEOKEY_PROJECTED_CS_TYPE:
                projected = value_offset
            elif key_id == GEOKEY_GEOGRAPHIC_CS_TYPE:
                geographic = value_offset
    return projected or geographic


def inspect_cog(path: str | Path) -> CogMetadata:
    """Inspect a TIFF/BigTIFF file and return structured COG metadata."""
    tif_path = Path(path)
    if not tif_path.is_file():
        raise CogInspectError(f"File not found: {tif_path}")
    file_size = tif_path.stat().st_size
    if file_size < 16:
        raise CogInspectError(f"File too small to be a TIFF: {file_size} bytes")

    with tif_path.open("rb") as fh:
        hdr = _read_exact(fh, 0, 16, file_size)
        bo = hdr[:2].decode("ascii", errors="replace")
        if bo == "II":
            endian = "<"
        elif bo == "MM":
            endian = ">"
        else:
            raise CogInspectError(f"Invalid TIFF byte order marker: {hdr[:2]!r}")

        magic = struct.unpack(f"{endian}H", hdr[2:4])[0]
        if magic == 42:
            bigtiff = False
            first_ifd = struct.unpack(f"{endian}I", hdr[4:8])[0]
        elif magic == 43:
            bigtiff = True
            first_ifd = struct.unpack(f"{endian}Q", hdr[8:16])[0]
        else:
            raise CogInspectError(f"Unsupported TIFF magic number: {magic}")

        if first_ifd == 0 or first_ifd >= file_size:
            raise CogInspectError(
                f"Truncated or invalid TIFF: first IFD offset {first_ifd} >= file size {file_size}"
            )

        base_tags, next_off = _read_ifd(fh, first_ifd, file_size, endian, bigtiff)

        width = _get_first_int(base_tags, TAG_IMAGE_WIDTH, endian) or 0
        height = _get_first_int(base_tags, TAG_IMAGE_LENGTH, endian) or 0
        tile_width = _get_first_int(base_tags, TAG_TILE_WIDTH, endian) or 0
        tile_height = _get_first_int(base_tags, TAG_TILE_LENGTH, endian) or 0
        spp = _get_first_int(base_tags, TAG_SAMPLES_PER_PIXEL, endian) or 1
        bps = _get_ints(base_tags, TAG_BITS_PER_SAMPLE, endian) or [8]
        sf = _get_ints(base_tags, TAG_SAMPLE_FORMAT, endian) or [1]
        comp = _get_first_int(base_tags, TAG_COMPRESSION, endian) or 1
        pred = _get_first_int(base_tags, TAG_PREDICTOR, endian)
        nodata = _get_ascii(base_tags, TAG_GDAL_NODATA)
        geo_ascii = _get_ascii(base_tags, TAG_GEO_ASCII_PARAMS)
        gdal_meta = _get_ascii(base_tags, TAG_GDAL_METADATA)

        ps_vals = _get_doubles(base_tags, TAG_PIXEL_SCALE, endian)
        tp_vals = _get_doubles(base_tags, TAG_TIEPOINT, endian)
        pixel_scale = (ps_vals[0], ps_vals[1]) if len(ps_vals) >= 2 else None
        origin = (tp_vals[3], tp_vals[4]) if len(tp_vals) >= 5 else None
        extent = None
        if pixel_scale and origin and width and height:
            min_x = origin[0]
            max_x = origin[0] + width * pixel_scale[0]
            max_y = origin[1]
            min_y = origin[1] - height * pixel_scale[1]
            extent = (min_x, min_y, max_x, max_y)

        epsg = _extract_epsg(_get_ints(base_tags, TAG_GEO_KEY_DIRECTORY, endian))

        overviews: list[OverviewInfo] = []
        seen = {first_ifd}
        level = 1
        while next_off and next_off not in seen and level <= 24:
            cur_off = next_off
            seen.add(cur_off)
            ov_tags, next_off = _read_ifd(fh, cur_off, file_size, endian, bigtiff)
            ov_w = _get_first_int(ov_tags, TAG_IMAGE_WIDTH, endian) or 0
            ov_h = _get_first_int(ov_tags, TAG_IMAGE_LENGTH, endian) or 0
            ov_tw = _get_first_int(ov_tags, TAG_TILE_WIDTH, endian) or 0
            ov_tl = _get_first_int(ov_tags, TAG_TILE_LENGTH, endian) or 0
            overviews.append(
                OverviewInfo(
                    level=level,
                    width=ov_w,
                    height=ov_h,
                    tile_width=ov_tw,
                    tile_height=ov_tl,
                    ifd_offset=cur_off,
                )
            )
            level += 1

    return CogMetadata(
        path=tif_path,
        file_size=file_size,
        bigtiff=bigtiff,
        byte_order=bo,
        width=width,
        height=height,
        tile_width=tile_width,
        tile_height=tile_height,
        samples_per_pixel=spp,
        bits_per_sample=bps,
        sample_format=sf,
        compression=comp,
        predictor=pred,
        nodata=nodata,
        pixel_scale=pixel_scale,
        origin=origin,
        extent=extent,
        epsg=epsg,
        geo_ascii=geo_ascii,
        gdal_metadata=gdal_meta,
        first_ifd_offset=first_ifd,
        overviews=overviews,
    )
