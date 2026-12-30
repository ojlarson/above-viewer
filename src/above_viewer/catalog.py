"""Multi-dataset catalog builder for the OpenLayers viewer."""

from __future__ import annotations

import fnmatch
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .cog import CogInspectError, inspect_cog
from .config import DEFAULT_YEAR_REGEX, default_config, load_config

YEAR_RE = re.compile(DEFAULT_YEAR_REGEX)


def extract_year(filename: str, year_regex: str | None = None) -> int | None:
    """Extract a 4-digit year from a filename using the provided regex."""
    pattern = re.compile(year_regex) if year_regex else YEAR_RE
    match = pattern.search(filename)
    if not match:
        return None
    raw = match.group(1) if pattern.groups >= 1 else match.group(0)
    try:
        return int(raw)
    except ValueError:
        return None


def _matches_pattern(name: str, pattern: str) -> bool:
    return fnmatch.fnmatch(name.lower(), pattern.lower())


def _discover_files(
    data_dir: Path | None,
    pattern: str,
    root_dir: Path | None = None,
    include_root: bool = False,
) -> list[tuple[Path, str]]:
    """Return list of (path, relative_url_path) tuples matching `pattern`."""
    candidates: list[tuple[Path, str]] = []
    seen_names: set[str] = set()

    if data_dir is not None and data_dir.is_dir():
        for path in sorted(data_dir.iterdir()):
            if not path.is_file() or not _matches_pattern(path.name, pattern):
                continue
            url_path = f"{data_dir.name}/{path.name}"
            candidates.append((path, url_path))
            seen_names.add(path.name)

    if include_root and root_dir is not None and root_dir.is_dir():
        for path in sorted(root_dir.iterdir()):
            if not path.is_file() or not _matches_pattern(path.name, pattern):
                continue
            if path.name in seen_names:
                continue
            candidates.append((path, path.name))

    return candidates


def _scan_cog_dataset(
    ds: dict[str, Any],
    base_dir: Path,
    root_dir: Path | None,
    cog_only: bool,
) -> dict[str, Any]:
    ds_dir = (base_dir / ds["dir"]) if ds.get("dir") else None
    discovered = _discover_files(
        data_dir=ds_dir,
        pattern=ds["pattern"],
        root_dir=root_dir,
        include_root=ds.get("includeRoot", False),
    )

    items_by_year: dict[int, dict[str, Any]] = {}
    unassigned: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for tif_path, url_path in discovered:
        year = (
            extract_year(tif_path.name, ds.get("yearRegex"))
            if ds.get("temporal", True)
            else None
        )
        try:
            meta = inspect_cog(tif_path)
        except CogInspectError as exc:
            skipped.append(
                {
                    "year": year,
                    "file": tif_path.name,
                    "url": url_path,
                    "status": "error",
                    "reason": str(exc),
                }
            )
            continue

        if cog_only and not meta.is_cog:
            skipped.append(
                {
                    "year": year,
                    "file": tif_path.name,
                    "url": url_path,
                    "status": "not_cog",
                    "reason": "File lacks internal COG tiling/overviews.",
                }
            )
            continue

        entry: dict[str, Any] = {
            "year": year,
            "file": tif_path.name,
            "url": url_path,
            "status": "ok",
            **meta.to_dict(),
        }

        if year is None:
            unassigned.append(entry)
            continue

        existing = items_by_year.get(year)
        in_ds_dir = bool(ds.get("dir")) and url_path.startswith(f"{ds['dir']}/")
        existing_in_ds_dir = bool(
            existing and ds.get("dir") and str(existing["url"]).startswith(f"{ds['dir']}/")
        )
        if (
            existing is None
            or (entry["isCog"] and not existing["isCog"])
            or (in_ds_dir and not existing_in_ds_dir)
        ):
            items_by_year[year] = entry

    items = sorted(items_by_year.values(), key=lambda x: x["year"])
    items.extend(unassigned)

    extents = [item["extent"] for item in items if item.get("extent")]
    union_extent: list[float] | None = None
    if extents:
        union_extent = [
            min(e[0] for e in extents),
            min(e[1] for e in extents),
            max(e[2] for e in extents),
            max(e[3] for e in extents),
        ]

    years_list = [item["year"] for item in items if item.get("year") is not None]
    out = dict(ds)
    out.update(
        {
            "itemCount": len(items),
            "yearRange": [min(years_list), max(years_list)] if years_list else None,
            "extent": union_extent,
            "items": items,
            "skipped": skipped,
        }
    )
    return out


def _scan_geojson_dataset(
    ds: dict[str, Any],
    base_dir: Path,
    root_dir: Path | None,
) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    if ds.get("staticUrl"):
        items.append(
            {
                "year": None,
                "file": Path(ds["staticUrl"]).name,
                "url": ds["staticUrl"],
                "status": "ok",
            }
        )
    else:
        ds_dir = (base_dir / ds["dir"]) if ds.get("dir") else None
        discovered = _discover_files(
            data_dir=ds_dir,
            pattern=ds["pattern"],
            root_dir=root_dir,
            include_root=ds.get("includeRoot", False),
        )
        items_by_year: dict[int, dict[str, Any]] = {}
        unassigned: list[dict[str, Any]] = []
        for gj_path, url_path in discovered:
            year = (
                extract_year(gj_path.name, ds.get("yearRegex"))
                if ds.get("temporal", True)
                else None
            )
            try:
                file_size = gj_path.stat().st_size
            except OSError as exc:
                skipped.append(
                    {
                        "year": year,
                        "file": gj_path.name,
                        "url": url_path,
                        "status": "error",
                        "reason": str(exc),
                    }
                )
                continue

            entry: dict[str, Any] = {
                "year": year,
                "file": gj_path.name,
                "url": url_path,
                "status": "ok",
                "fileSize": file_size,
            }
            if year is None:
                unassigned.append(entry)
            else:
                items_by_year[year] = entry
        items = sorted(items_by_year.values(), key=lambda x: x["year"])
        items.extend(unassigned)

    years_list = [item["year"] for item in items if item.get("year") is not None]
    out = dict(ds)
    out.update(
        {
            "itemCount": len(items),
            "yearRange": [min(years_list), max(years_list)] if years_list else None,
            "extent": None,
            "items": items,
            "skipped": skipped,
        }
    )
    return out


def build_catalog(
    data_dir: str | Path = "above_tifs",
    root_dir: str | Path | None = ".",
    include_root: bool = True,
    cog_only: bool = True,
    config: dict[str, Any] | None = None,
    config_path: str | Path | None = None,
) -> dict[str, Any]:
    """Scan all configured datasets and return a schema-v3 JSON catalog."""
    if config is None:
        if config_path is not None:
            cfg = load_config(config_path)
            base_dir = Path(config_path).resolve().parent
        else:
            cfg = default_config()
            cfg["datasets"][0]["dir"] = Path(data_dir).name
            cfg["datasets"][0]["includeRoot"] = include_root
            if not cog_only:
                cfg["datasets"][0]["pattern"] = "*.tif"
            base_dir = Path(data_dir).parent
    else:
        cfg = config
        base_dir = Path(root_dir) if root_dir is not None else Path(".")

    root_path = Path(root_dir) if root_dir is not None else None

    catalog_datasets: list[dict[str, Any]] = []
    for ds in cfg["datasets"]:
        if ds["type"] == "cog":
            catalog_datasets.append(
                _scan_cog_dataset(ds, base_dir=base_dir, root_dir=root_path, cog_only=cog_only)
            )
        elif ds["type"] == "geojson":
            catalog_datasets.append(
                _scan_geojson_dataset(ds, base_dir=base_dir, root_dir=root_path)
            )

    extents = [ds["extent"] for ds in catalog_datasets if ds.get("extent")]
    union_extent: list[float] | None = None
    if extents:
        union_extent = [
            min(e[0] for e in extents),
            min(e[1] for e in extents),
            max(e[2] for e in extents),
            max(e[3] for e in extents),
        ]

    all_years = [
        item["year"]
        for ds in catalog_datasets
        for item in ds["items"]
        if item.get("year") is not None
    ]
    total_items = sum(ds["itemCount"] for ds in catalog_datasets)

    return {
        "schemaVersion": 3,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app": cfg["app"],
        "crs": cfg["crs"],
        "basemaps": cfg["basemaps"],
        "defaultBasemap": cfg["defaultBasemap"],
        "extent": union_extent,
        "yearRange": [min(all_years), max(all_years)] if all_years else None,
        "datasetCount": len(catalog_datasets),
        "itemCount": total_items,
        "datasets": catalog_datasets,
    }


def write_catalog(catalog: dict[str, Any], output_path: str | Path) -> Path:
    """Write catalog JSON cleanly to disk."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    return out
