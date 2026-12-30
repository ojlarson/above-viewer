"""Command-line interface for ABoVE Land Cover Viewer."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .catalog import build_catalog, write_catalog
from .cog import CogInspectError, inspect_cog
from .config import ConfigError, dataset_dirs, load_config
from .server import serve


def _resolve_config_path(raw: str | None) -> Path | None:
    if raw is not None:
        return Path(raw)
    default = Path("datasets.json")
    return default if default.is_file() else None


def _cmd_inspect(args: argparse.Namespace) -> int:
    exit_code = 0
    for raw_path in args.files:
        try:
            meta = inspect_cog(raw_path)
        except CogInspectError as exc:
            print(f"ERROR {raw_path}: {exc}", file=sys.stderr)
            exit_code = 1
            continue
        if args.json:
            print(json.dumps(meta.to_dict(), indent=2))
        else:
            status = "VALID COG" if meta.is_cog else "NOT COG"
            print(
                f"{meta.path.name} [{status}] | "
                f"{meta.width}x{meta.height} | "
                f"tile={meta.tile_width}x{meta.tile_height} | "
                f"comp={meta.compression_name} | "
                f"epsg={meta.epsg} | "
                f"nodata={meta.nodata} | "
                f"overviews={len(meta.overviews)}"
            )
            if meta.extent:
                print(
                    f"  extent: [{meta.extent[0]:.1f}, {meta.extent[1]:.1f}, "
                    f"{meta.extent[2]:.1f}, {meta.extent[3]:.1f}]"
                )
            for ov in meta.overviews:
                print(
                    f"  ovr {ov.level}: {ov.width}x{ov.height} "
                    f"({ov.tiles_x}x{ov.tiles_y} tiles of {ov.tile_width}x{ov.tile_height})"
                )
    return exit_code


def _cmd_catalog(args: argparse.Namespace) -> int:
    cfg_path = _resolve_config_path(args.config)
    try:
        catalog = build_catalog(
            data_dir=args.data_dir,
            root_dir=args.root_dir,
            include_root=not args.no_root,
            cog_only=not args.all_tifs,
            config_path=cfg_path,
        )
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 1

    out = write_catalog(catalog, args.output)
    print(
        f"Wrote {out} ({catalog['datasetCount']} dataset(s), "
        f"{catalog['itemCount']} item(s))"
    )
    for ds in catalog["datasets"]:
        yr = f"{ds['yearRange'][0]}–{ds['yearRange'][1]}" if ds.get("yearRange") else "static"
        print(f"  [{ds['id']}] {ds['label']} ({ds['type']}/{ds['dataKind']}): "
              f"{ds['itemCount']} item(s), {yr}")
        for skip in ds.get("skipped", []):
            print(f"    SKIPPED {skip['file']}: {skip['reason']}", file=sys.stderr)
    return 0


def _check_catalog_files(catalog_path: Path, repo_root: Path) -> None:
    if not catalog_path.is_file():
        return
    try:
        existing = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return

    missing: list[str] = []
    for ds in existing.get("datasets", []):
        for item in ds.get("items", []):
            url = str(item.get("url", ""))
            if not url or url.startswith(("http://", "https://")):
                continue
            if not (repo_root / url).is_file():
                missing.append(url)
    if missing:
        print(
            "WARNING: web/catalog.json references missing file(s): " + ", ".join(missing[:10]),
            file=sys.stderr,
        )
        print(
            "  Run `above-viewer catalog` (or pass `--rebuild-catalog`) to update.",
            file=sys.stderr,
        )


def _cmd_serve(args: argparse.Namespace) -> int:
    cfg_path = _resolve_config_path(args.config)
    catalog_path = Path(args.web_dir) / "catalog.json"
    repo_root = Path(args.root_dir)

    mounted_dirs: list[Path] = []
    if cfg_path is not None:
        try:
            cfg = load_config(cfg_path)
            mounted_dirs = [repo_root / d for d in dataset_dirs(cfg)]
        except ConfigError as exc:
            print(f"CONFIG ERROR: {exc}", file=sys.stderr)
            return 1
    if not mounted_dirs:
        mounted_dirs = [Path(args.data_dir)]

    if args.rebuild_catalog:
        try:
            catalog = build_catalog(
                data_dir=args.data_dir,
                root_dir=args.root_dir,
                include_root=not args.no_root,
                cog_only=not args.all_tifs,
                config_path=cfg_path,
            )
        except ConfigError as exc:
            print(f"CONFIG ERROR: {exc}", file=sys.stderr)
            return 1
        out = write_catalog(catalog, catalog_path)
        print(
            f"Refreshed {out} ({catalog['datasetCount']} dataset(s), "
            f"{catalog['itemCount']} item(s))"
        )
    else:
        _check_catalog_files(catalog_path, repo_root)

    serve(
        web_dir=args.web_dir,
        data_dir=args.data_dir,
        root_dir=args.root_dir,
        host=args.host,
        port=args.port,
        data_dirs=mounted_dirs,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="above-viewer",
        description="Config-driven OpenLayers Cloud-Optimized GeoTIFF & vector viewer tooling.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="Inspect one or more TIFF/COG files.")
    p_inspect.add_argument("files", nargs="+", help="Path(s) to GeoTIFF/COG files.")
    p_inspect.add_argument("--json", action="store_true", help="Output metadata as JSON.")
    p_inspect.set_defaults(func=_cmd_inspect)

    p_cat = sub.add_parser("catalog", help="Scan configured datasets and write web/catalog.json.")
    p_cat.add_argument("--config", default=None, help="Path to datasets.json config file.")
    p_cat.add_argument("--data-dir", default="above_tifs", help="Fallback data folder.")
    p_cat.add_argument("--root-dir", default=".", help="Repo root for local file resolution.")
    p_cat.add_argument("--no-root", action="store_true", help="Do not scan root-dir.")
    p_cat.add_argument("--all-tifs", action="store_true", help="Include non-COG TIFFs too.")
    p_cat.add_argument("--output", default="web/catalog.json", help="Output catalog JSON path.")
    p_cat.set_defaults(func=_cmd_catalog)

    p_srv = sub.add_parser("serve", help="Run the local HTTP Range (206) dev server.")
    p_srv.add_argument("--config", default=None, help="Path to datasets.json config file.")
    p_srv.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1).")
    p_srv.add_argument("--port", type=int, default=8080, help="Port (default: 8080).")
    p_srv.add_argument("--web-dir", default="web", help="Static site directory (default: web).")
    p_srv.add_argument("--data-dir", default="above_tifs", help="Fallback data folder.")
    p_srv.add_argument("--root-dir", default=".", help="Repo root for local file resolution.")
    p_srv.add_argument("--no-root", action="store_true", help="Disable root *_cog.tif fallback.")
    p_srv.add_argument("--all-tifs", action="store_true", help="Include non-COG TIFFs on rebuild.")
    p_srv.add_argument(
        "--rebuild-catalog",
        action="store_true",
        help="Regenerate web/catalog.json before starting the server.",
    )
    p_srv.set_defaults(func=_cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
