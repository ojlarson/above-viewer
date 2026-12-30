"""Dataset configuration loader and validator for `datasets.json`."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .classes import VEGETATION_CLASSES

SUPPORTED_TYPES = frozenset({"cog", "geojson"})
SUPPORTED_DATA_KINDS = frozenset({"categorical", "continuous", "vector"})
DEFAULT_YEAR_REGEX = r"(?<!\d)((?:19|20)\d{2})(?!\d)"


class ConfigError(ValueError):
    """Raised when `datasets.json` is malformed or violates schema rules."""


def default_config() -> dict[str, Any]:
    """Return a fallback config matching the original single-dataset setup."""
    return {
        "schemaVersion": 3,
        "app": {
            "title": "ABoVE Land Cover Viewer",
            "subtitle": "Alaska Annual Vegetation Classification (1984–2014)",
            "defaultYearRange": [1984, 2014],
            "defaultYear": 1995,
        },
        "crs": {
            "epsg": 3338,
            "code": "EPSG:3338",
            "name": "NAD83 / Alaska Albers",
            "proj4": (
                "+proj=aea +lat_0=50 +lon_0=-154 +lat_1=55 +lat_2=65 "
                "+x_0=0 +y_0=0 +datum=NAD83 +units=m +no_defs +type=crs"
            ),
            "extent": [-2200000, 350000, 1900000, 2700000],
            "worldExtent": [-180, 50, -120, 74],
        },
        "basemaps": [
            {
                "id": "streets",
                "label": "Streets",
                "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                "maxZoom": 19,
                "attributions": (
                    '&copy; <a href="https://www.openstreetmap.org/copyright" '
                    'target="_blank" rel="noopener">OpenStreetMap</a> contributors'
                ),
            },
            {
                "id": "topo",
                "label": "Topo",
                "url": "https://{a-c}.tile.opentopomap.org/{z}/{x}/{y}.png",
                "maxZoom": 17,
                "attributions": (
                    "Map data: &copy; OpenStreetMap contributors, SRTM | Map style: &copy; "
                    '<a href="https://opentopomap.org" target="_blank" '
                    'rel="noopener">OpenTopoMap</a> (CC-BY-SA)'
                ),
            },
            {
                "id": "satellite",
                "label": "Satellite",
                "url": (
                    "https://server.arcgisonline.com/ArcGIS/rest/services/"
                    "World_Imagery/MapServer/tile/{z}/{y}/{x}"
                ),
                "maxZoom": 19,
                "attributions": (
                    "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, "
                    "and the GIS User Community"
                ),
            },
        ],
        "defaultBasemap": "streets",
        "datasets": [
            {
                "id": "above_vegetation",
                "label": "ABoVE Vegetation",
                "shortLabel": "Vegetation",
                "description": "Annual 30 m land cover classification (15 vegetation classes).",
                "type": "cog",
                "dataKind": "categorical",
                "dir": "above_tifs",
                "pattern": "*_cog.tif",
                "includeRoot": True,
                "yearRegex": DEFAULT_YEAR_REGEX,
                "temporal": True,
                "primary": True,
                "chartable": True,
                "filterable": True,
                "defaultVisible": True,
                "defaultOpacity": 0.92,
                "zIndex": 10,
                "band": 1,
                "nodata": 0,
                "legendTitle": "Vegetation Classes",
                "classes": VEGETATION_CLASSES,
            }
        ],
    }


def _validate_dataset(raw: Any, index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ConfigError(f"datasets[{index}] must be an object")

    ds_id = raw.get("id")
    if not isinstance(ds_id, str) or not re.match(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$", ds_id):
        raise ConfigError(f"datasets[{index}].id must be a non-empty slug (got {ds_id!r})")

    label = raw.get("label")
    if not isinstance(label, str) or not label.strip():
        raise ConfigError(f"datasets[{index}].label must be a non-empty string")

    ds_type = raw.get("type", "cog")
    if ds_type not in SUPPORTED_TYPES:
        raise ConfigError(
            f"datasets[{index}].type must be one of {sorted(SUPPORTED_TYPES)} (got {ds_type!r})"
        )

    default_kind = "vector" if ds_type == "geojson" else "categorical"
    data_kind = raw.get("dataKind", default_kind)
    if data_kind not in SUPPORTED_DATA_KINDS:
        raise ConfigError(
            f"datasets[{index}].dataKind must be one of {sorted(SUPPORTED_DATA_KINDS)} "
            f"(got {data_kind!r})"
        )

    year_regex = raw.get("yearRegex", DEFAULT_YEAR_REGEX)
    if not isinstance(year_regex, str):
        raise ConfigError(f"datasets[{index}].yearRegex must be a string")
    try:
        compiled = re.compile(year_regex)
    except re.error as exc:
        raise ConfigError(f"datasets[{index}].yearRegex is invalid: {exc}") from exc
    if compiled.groups < 1:
        raise ConfigError(
            f"datasets[{index}].yearRegex must contain at least one capture group for the year"
        )

    default_dir = "above_tifs" if ds_type == "cog" else ds_id
    ds_dir = raw.get("dir", default_dir)
    if ds_dir is not None and not isinstance(ds_dir, str):
        raise ConfigError(f"datasets[{index}].dir must be a string or null")

    default_pattern = "*_cog.tif" if ds_type == "cog" else "*.geojson"
    pattern = raw.get("pattern", default_pattern)
    if not isinstance(pattern, str) or not pattern.strip():
        raise ConfigError(f"datasets[{index}].pattern must be a non-empty glob string")

    opacity = raw.get("defaultOpacity", 0.9 if ds_type == "cog" else 0.85)
    if not isinstance(opacity, (int, float)) or not (0.0 <= float(opacity) <= 1.0):
        raise ConfigError(f"datasets[{index}].defaultOpacity must be between 0 and 1")

    normalized: dict[str, Any] = {
        "id": ds_id,
        "label": label.strip(),
        "shortLabel": str(raw.get("shortLabel") or label.strip()),
        "description": str(raw.get("description") or ""),
        "type": ds_type,
        "dataKind": data_kind,
        "dir": ds_dir.strip("/") if isinstance(ds_dir, str) and ds_dir.strip("/") else None,
        "pattern": pattern.strip(),
        "includeRoot": bool(raw.get("includeRoot", False)),
        "yearRegex": year_regex,
        "temporal": bool(raw.get("temporal", True)),
        "primary": bool(raw.get("primary", False)),
        "chartable": bool(raw.get("chartable", ds_type == "cog")),
        "filterable": bool(raw.get("filterable", data_kind == "categorical")),
        "defaultVisible": bool(raw.get("defaultVisible", True)),
        "defaultOpacity": float(opacity),
        "zIndex": int(raw.get("zIndex", 10 if ds_type == "cog" else 15)),
        "legendTitle": str(raw.get("legendTitle") or f"{label.strip()} Legend"),
    }

    if raw.get("baseUrl"):
        normalized["baseUrl"] = str(raw["baseUrl"]).strip()
    if raw.get("staticUrl"):
        normalized["staticUrl"] = str(raw["staticUrl"]).strip()

    if ds_type == "cog":
        normalized["band"] = int(raw.get("band", 1))
        normalized["nodata"] = raw.get("nodata", 0)
        if data_kind == "categorical":
            classes = raw.get("classes")
            if not isinstance(classes, list) or not classes:
                raise ConfigError(
                    f"datasets[{index}] ({ds_id}): categorical COG requires non-empty 'classes'"
                )
            seen_class_ids: set[int] = set()
            for ci, cls in enumerate(classes):
                if not isinstance(cls, dict) or not isinstance(cls.get("id"), int):
                    raise ConfigError(f"datasets[{index}].classes[{ci}] must have integer 'id'")
                if cls["id"] in seen_class_ids:
                    raise ConfigError(f"datasets[{index}].classes has duplicate id {cls['id']}")
                seen_class_ids.add(cls["id"])
                rgb = cls.get("rgb")
                if not (isinstance(rgb, list) and len(rgb) == 3):
                    raise ConfigError(f"datasets[{index}].classes[{ci}].rgb must be [r, g, b]")
            normalized["classes"] = classes
        elif data_kind == "continuous":
            vr = raw.get("valueRange")
            if not (isinstance(vr, list) and len(vr) == 2 and vr[0] < vr[1]):
                raise ConfigError(
                    f"datasets[{index}] ({ds_id}): continuous COG requires valueRange [min, max]"
                )
            ramp = raw.get("colorRamp")
            if not (isinstance(ramp, list) and len(ramp) >= 2):
                raise ConfigError(
                    f"datasets[{index}] ({ds_id}): continuous COG requires colorRamp with >=2 stops"
                )
            normalized["valueRange"] = [float(vr[0]), float(vr[1])]
            normalized["colorRamp"] = ramp
            normalized["unit"] = str(raw.get("unit") or "")
            normalized["decimals"] = int(raw.get("decimals", 1))
    else:
        style = raw.get("style") or {}
        if not isinstance(style, dict):
            raise ConfigError(f"datasets[{index}].style must be an object")
        normalized["style"] = {
            "strokeColor": str(style.get("strokeColor") or "#d9480f"),
            "strokeWidth": float(style.get("strokeWidth", 1.8)),
            "fillColor": str(style.get("fillColor") or "rgba(255, 107, 53, 0.28)"),
            "legendColor": str(style.get("legendColor") or style.get("strokeColor") or "#d9480f"),
        }
        if isinstance(raw.get("popupFields"), list):
            normalized["popupFields"] = [str(f) for f in raw["popupFields"]]

    return normalized


def validate_config(raw: Any) -> dict[str, Any]:
    """Validate and normalize a loaded `datasets.json` dict."""
    if not isinstance(raw, dict):
        raise ConfigError("Config root must be a JSON object")

    datasets_raw = raw.get("datasets")
    if not isinstance(datasets_raw, list) or not datasets_raw:
        raise ConfigError("Config must define a non-empty 'datasets' array")

    datasets: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for i, item in enumerate(datasets_raw):
        ds = _validate_dataset(item, i)
        if ds["id"] in seen_ids:
            raise ConfigError(f"Duplicate dataset id: {ds['id']!r}")
        seen_ids.add(ds["id"])
        datasets.append(ds)

    if not any(ds["primary"] for ds in datasets):
        datasets[0]["primary"] = True

    app = raw.get("app") or {}
    crs = raw.get("crs") or default_config()["crs"]
    basemaps = raw.get("basemaps") or default_config()["basemaps"]
    default_basemap = str(raw.get("defaultBasemap") or basemaps[0]["id"])

    return {
        "schemaVersion": 3,
        "app": {
            "title": str(app.get("title") or "ABoVE Land Cover Viewer"),
            "subtitle": str(app.get("subtitle") or ""),
            "defaultYearRange": app.get("defaultYearRange"),
            "defaultYear": app.get("defaultYear"),
        },
        "crs": crs,
        "basemaps": basemaps,
        "defaultBasemap": default_basemap,
        "datasets": datasets,
    }


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load and validate `datasets.json`, or return the default config if not provided."""
    if config_path is None:
        return default_config()
    path = Path(config_path)
    if not path.is_file():
        raise ConfigError(f"Config file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {path}: {exc}") from exc
    return validate_config(raw)


def dataset_dirs(config: dict[str, Any]) -> list[str]:
    """Return unique local data directory names referenced by configured datasets."""
    dirs: list[str] = []
    for ds in config.get("datasets", []):
        d = ds.get("dir")
        if isinstance(d, str) and d and d not in dirs:
            dirs.append(d)
    return dirs
