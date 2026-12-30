"""Unit tests for multi-dataset catalog generation."""

from __future__ import annotations

import json
import struct
from pathlib import Path

from above_viewer.catalog import build_catalog, extract_year, write_catalog
from above_viewer.config import validate_config


def _write_cog(path: Path, width: int = 512, height: int = 512, epsg: int = 3338) -> None:
    base_ifd_off = 16
    base_count = 6
    base_size = 8 + base_count * 20 + 8
    ov_ifd_off = base_ifd_off + base_size
    ov_count = 4
    ov_size = 8 + ov_count * 20 + 8
    gk_off = ov_ifd_off + ov_size
    ps_off = gk_off + 16
    tp_off = ps_off + 24

    def e(tag: int, ttype: int, count: int, val: int) -> bytes:
        return struct.pack("<HHQQ", tag, ttype, count, val)

    base = struct.pack("<Q", base_count) + b"".join(
        [
            e(256, 4, 1, width),
            e(257, 4, 1, height),
            e(322, 4, 1, 512),
            e(323, 4, 1, 512),
            e(33550, 12, 3, ps_off),
            e(33922, 12, 6, tp_off),
        ]
    ) + struct.pack("<Q", ov_ifd_off)
    ov = struct.pack("<Q", ov_count) + b"".join(
        [
            e(256, 4, 1, width // 2),
            e(257, 4, 1, height // 2),
            e(322, 4, 1, 256),
            e(323, 4, 1, 256),
        ]
    ) + struct.pack("<Q", 0)
    geokeys = struct.pack("<8H", 1, 1, 0, 1, 3072, 0, 1, epsg)
    ps = struct.pack("<3d", 30.0, 30.0, 0.0)
    tp = struct.pack("<6d", 0.0, 0.0, 0.0, 0.0, height * 30.0, 0.0)
    hdr = struct.pack("<2sHHHQ", b"II", 43, 8, 0, base_ifd_off)
    path.write_bytes(hdr + base + ov + geokeys + ps + tp)


def test_extract_year() -> None:
    assert extract_year("ABoVE_Statewide_1995_cog.tif") == 1995
    assert extract_year("ABoVE_2014_cog.tiff") == 2014
    assert extract_year("fires_2004.geojson") == 2004
    assert extract_year("no_year_here_cog.tif") is None
    assert extract_year("fire_v2_y2018.geojson", r"y(\d{4})") == 2018


def test_build_catalog_default_single_dataset(tmp_path: Path) -> None:
    data_dir = tmp_path / "above_tifs"
    data_dir.mkdir()
    _write_cog(data_dir / "ABoVE_Statewide_1995_cog.tif")
    _write_cog(data_dir / "ABoVE_Statewide_2000_cog.tif")
    (data_dir / "legacy_1990.tif").write_bytes(b"not a cog")
    _write_cog(tmp_path / "ABoVE_Statewide_1995_cog.tif")  # duplicate in root

    catalog = build_catalog(data_dir=data_dir, root_dir=tmp_path, include_root=True, cog_only=True)
    assert catalog["schemaVersion"] == 3
    assert catalog["datasetCount"] == 1
    assert catalog["itemCount"] == 2
    ds = catalog["datasets"][0]
    assert [item["year"] for item in ds["items"]] == [1995, 2000]
    assert ds["items"][0]["url"] == "above_tifs/ABoVE_Statewide_1995_cog.tif"
    assert catalog["yearRange"] == [1995, 2000]

    out = write_catalog(catalog, tmp_path / "web" / "catalog.json")
    loaded = json.loads(out.read_text(encoding="utf-8"))
    assert loaded["schemaVersion"] == 3


def test_build_catalog_multi_dataset_without_collision(tmp_path: Path) -> None:
    veg_dir = tmp_path / "above_tifs"
    dist_dir = tmp_path / "disturbance"
    fire_dir = tmp_path / "fire_perimeters"
    veg_dir.mkdir()
    dist_dir.mkdir()
    fire_dir.mkdir()

    _write_cog(veg_dir / "veg_2004_cog.tif")
    _write_cog(dist_dir / "dist_2004_cog.tif")
    (fire_dir / "fires_2004.geojson").write_text(
        '{"type":"FeatureCollection","features":[]}', encoding="utf-8"
    )

    cfg = validate_config(
        {
            "datasets": [
                {
                    "id": "veg",
                    "label": "Vegetation",
                    "type": "cog",
                    "dataKind": "categorical",
                    "dir": "above_tifs",
                    "pattern": "*_cog.tif",
                    "classes": [
                        {"id": 1, "label": "Forest", "color": "#006600", "rgb": [0, 102, 0]}
                    ],
                },
                {
                    "id": "disturbance",
                    "label": "Disturbance Severity",
                    "type": "cog",
                    "dataKind": "continuous",
                    "dir": "disturbance",
                    "pattern": "*_cog.tif",
                    "valueRange": [0, 100],
                    "colorRamp": [[0, [255, 255, 255, 0]], [100, [220, 38, 38, 1]]],
                },
                {
                    "id": "fires",
                    "label": "Fire Perimeters",
                    "type": "geojson",
                    "dir": "fire_perimeters",
                    "pattern": "*.geojson",
                },
            ]
        }
    )

    catalog = build_catalog(root_dir=tmp_path, config=cfg)
    assert catalog["datasetCount"] == 3
    assert catalog["itemCount"] == 3
    by_id = {d["id"]: d for d in catalog["datasets"]}
    assert by_id["veg"]["items"][0]["year"] == 2004
    assert by_id["disturbance"]["items"][0]["year"] == 2004
    assert by_id["fires"]["items"][0]["url"] == "fire_perimeters/fires_2004.geojson"
