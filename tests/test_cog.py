"""Unit tests for the pure-Python TIFF/BigTIFF COG inspector."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from above_viewer.cog import CogInspectError, inspect_cog


def _write_mini_bigtiff_cog(path: Path) -> Path:
    """Create a minimal valid BigTIFF COG header with 1 base IFD + 1 overview IFD."""
    base_ifd_off = 16
    base_count = 9
    base_size = 8 + base_count * 20 + 8
    ov_ifd_off = base_ifd_off + base_size
    ov_count = 4
    ov_size = 8 + ov_count * 20 + 8
    data_off = ov_ifd_off + ov_size

    pixel_scale = struct.pack("<3d", 30.0, 30.0, 0.0)
    tiepoint = struct.pack("<6d", 0.0, 0.0, 0.0, -1000.0, 2000.0, 0.0)
    geokeys = struct.pack("<8H", 1, 1, 0, 1, 3072, 0, 1, 3338)

    ps_off = data_off
    tp_off = ps_off + len(pixel_scale)
    gk_off = tp_off + len(tiepoint)

    def entry_u64(tag: int, ttype: int, count: int, val: int) -> bytes:
        return struct.pack("<HHQQ", tag, ttype, count, val)

    def entry_bytes(tag: int, ttype: int, count: int, raw: bytes) -> bytes:
        return struct.pack("<HHQ8s", tag, ttype, count, raw.ljust(8, b"\x00"))

    base_entries = b"".join(
        [
            entry_u64(256, 4, 1, 1024),        # Width
            entry_u64(257, 4, 1, 512),         # Height
            entry_u64(259, 3, 1, 8),           # Compression = Deflate
            entry_u64(322, 4, 1, 512),         # TileWidth
            entry_u64(323, 4, 1, 512),         # TileLength
            entry_u64(33550, 12, 3, ps_off),   # PixelScale
            entry_u64(33922, 12, 6, tp_off),   # Tiepoint
            entry_u64(34735, 3, 8, gk_off),    # GeoKeyDirectory (EPSG:3338)
            entry_bytes(42113, 2, 2, b"0\x00"),  # GDAL_NODATA = "0"
        ]
    )
    base_ifd = struct.pack("<Q", base_count) + base_entries + struct.pack("<Q", ov_ifd_off)

    ov_entries = b"".join(
        [
            entry_u64(256, 4, 1, 512),
            entry_u64(257, 4, 1, 256),
            entry_u64(322, 4, 1, 512),
            entry_u64(323, 4, 1, 512),
        ]
    )
    ov_ifd = struct.pack("<Q", ov_count) + ov_entries + struct.pack("<Q", 0)

    hdr = struct.pack("<2sHHHQ", b"II", 43, 8, 0, base_ifd_off)
    path.write_bytes(hdr + base_ifd + ov_ifd + pixel_scale + tiepoint + geokeys)
    return path


def test_inspect_mini_bigtiff_cog(tmp_path: Path) -> None:
    tif = _write_mini_bigtiff_cog(tmp_path / "ABoVE_Statewide_1995_cog.tif")
    meta = inspect_cog(tif)
    assert meta.bigtiff is True
    assert meta.is_cog is True
    assert meta.width == 1024
    assert meta.height == 512
    assert meta.tile_width == 512
    assert meta.tile_height == 512
    assert meta.compression_name == "Deflate"
    assert meta.nodata == "0"
    assert meta.epsg == 3338
    assert meta.extent == (-1000.0, 2000.0 - 512 * 30.0, -1000.0 + 1024 * 30.0, 2000.0)
    assert len(meta.overviews) == 1
    assert meta.overviews[0].width == 512
    assert meta.overviews[0].height == 256


def test_inspect_truncated_file(tmp_path: Path) -> None:
    bad = tmp_path / "broken.tif"
    bad.write_bytes(struct.pack("<2sHHHQ", b"II", 43, 8, 0, 999_999))
    with pytest.raises(CogInspectError):
        inspect_cog(bad)


def test_inspect_real_cog_if_present() -> None:
    candidates = [
        Path("above_tifs/ABoVE_Statewide_1995_cog.tif"),
        Path("ABoVE_Statewide_1995_cog.tif"),
    ]
    real = next((p for p in candidates if p.is_file()), None)
    if real is None:
        pytest.skip("Local COG fixture not present")
    meta = inspect_cog(real)
    assert meta.is_cog is True
    assert meta.epsg == 3338
    assert meta.width == 82190
    assert meta.height == 58120
    assert meta.nodata == "0"
    assert len(meta.overviews) == 7
