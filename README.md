# ABoVE Land Cover COG Viewer

An **OpenLayers + Cloud-Optimized GeoTIFF (COG)** web viewer and Python package for exploring 30 m annual ABoVE vegetation classification rasters (classes `1–15` + nodata `0`) in native **EPSG:3338 (NAD83 / Alaska Albers)**.

Built for zero-bloat static hosting (**GitHub Pages** / **Cloudflare Pages**) paired with remote COG storage on **AWS S3** or **Cloudflare R2** — with **no pre-generated overview PNGs** and **no custom tile server** required.

## Highlights
- **Native COG Pyramid Streaming** — OpenLayers `WebGLTileLayer` + `ol/source/GeoTIFF` streams internal `512×512` Deflate COG overviews directly over HTTP `206` Range requests (`ABoVE_Statewide_1995_cog.tif` loads all of Alaska from its top overview in ~68 KB!).
- **Exact 30 m Categorical Styling on GPU** — Uses `normalize: false` and `interpolate: false` for crisp nearest-neighbor classes `1–15` and instant legend-click class isolation via WebGL style expressions.
- **Pixel Time-Series Graph & Timeslider** — Clicking any pixel queries exact 30 m full-resolution values via `geotiff.js` across every COG in `web/catalog.json` and plots them (`0–15` vs. years) with the active timeslider year highlighted.
- **Full Python Package** — Pure-stdlib `above-viewer` CLI (`inspect`, `catalog`, `serve`) with `pyproject.toml`, `src/` layout, `pytest` tests, and `ruff` linting.

## Quickstart (Python)

Install the package in editable mode (Python ≥ 3.10, zero required runtime dependencies):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Run the local Range-capable dev server:

```bash
above-viewer serve
```

Then open `http://localhost:8080/`. (Or without installing: `PYTHONPATH=src python3 -m above_viewer serve`.)

## CLI Commands

```bash
# Inspect any GeoTIFF/COG header, CRS, extent, and internal overview pyramid
above-viewer inspect ABoVE_Statewide_1995_cog.tif

# Scan above_tifs/ (and root *_cog.tif fallback) to rebuild web/catalog.json
above-viewer catalog

# Rebuild catalog automatically and start the HTTP 206 Range server
above-viewer serve --rebuild-catalog --port 8080
```

### Adding More Years or Datasets

Everything — app title/subtitle, projection, basemaps, and datasets — is configured in [`datasets.json`](datasets.json):

- **More years of vegetation**: Drop additional `*_cog.tif` files into `above_tifs/` (gitignored) and run `above-viewer catalog`.
- **New datasets** (another vegetation product, yearly fire perimeters GeoJSON, continuous/categorical disturbance COGs): Add an entry to `datasets.json` and run `above-viewer catalog`. See [`docs/adding-layers.md`](docs/adding-layers.md) for copy-paste examples.

When multiple datasets are configured, a **Layers** panel appears automatically on the right sidebar with per-layer visibility, opacity, active-year status, and focus selection for the chart and legend.

## Remote Hosting (GitHub Pages / Cloudflare Pages + S3 / R2)

The GeoTIFF/COG files (`*.tif`, `above_tifs/`) are **excluded from git** and designed to live in object storage supporting HTTP `Range` requests:

1. Upload your `*_cog.tif` files to AWS S3 or Cloudflare R2 (e.g. `s3://your-bucket/above_tifs/`).
2. Apply CORS rules from [`docs/cors-s3-r2.json`](docs/cors-s3-r2.json) (replace `"*"` with your site domain in production). Key settings:
   - `AllowedHeaders`: `["Range", "If-Range"]`
   - `ExposeHeaders`: `["Accept-Ranges", "Content-Range", "Content-Length", "ETag"]`
   - `AllowedMethods`: `["GET", "HEAD"]`
3. Set `dataBaseUrl` in [`web/config.json`](web/config.json):

```json
{
  "dataBaseUrl": "https://your-bucket-or-domain.example.com/above_tifs",
  "catalogUrl": "catalog.json"
}
```

You can also test a remote bucket without editing `web/config.json`:

```
https://your-site.example.com/?data=https://your-bucket.example.com/above_tifs
```

### GitHub Pages
[`.github/workflows/deploy-pages.yml`](.github/workflows/deploy-pages.yml) deploys `web/` automatically on push to `main`. In **Settings → Pages**, set **Source** to **GitHub Actions**.

### Cloudflare Pages
Connect the repo with:
- **Build command**: *(empty)*
- **Build output directory**: `web`

## Current COG Reference (`ABoVE_Statewide_1995_cog.tif`)

| Property | Value |
|---|---|
| Format | BigTIFF, Cloud-Optimized GeoTIFF (7 internal overviews, `IFD 0–7` at file start) |
| CRS | `EPSG:3338` (NAD83 / Alaska Albers) |
| Dimensions | `82,190 × 58,120` px (`30 m`) |
| Extent (m) | `[-861630, 832620, 1604070, 2576220]` |
| Tiling / Compression | `512 × 512`, Deflate (predictor 1), `NEAREST` overviews |
| Data / Nodata | 1-band `uint8` (`1–15` vegetation classes, `nodata = 0`) |
| Size | `694 MB` (`~68 KB` for full-state top overview IFD 7) |

## Project Structure

```text
pyproject.toml                  Python packaging, CLI entry point, ruff & pytest config
src/above_viewer/
  cog.py                        Pure-Python TIFF/BigTIFF COG metadata inspector
  catalog.py                    COG scanner & web/catalog.json generator
  server.py                     Threaded HTTP/1.1 server with RFC 9110 Range & CORS
  classes.py                    Canonical 0–15 vegetation classification schema
  cli.py                        `above-viewer` CLI (inspect, catalog, serve)
tests/                          pytest unit & HTTP Range integration tests
web/                            Static OpenLayers site (GitHub/Cloudflare Pages root)
  index.html
  styles.css
  app.js                        OpenLayers 10 WebGLTile + GeoTIFF COG viewer
  config.json                   Remote dataBaseUrl config for S3 / R2
  catalog.json                  Generated layer catalog
docs/cors-s3-r2.json            Example S3 / Cloudflare R2 CORS policy
.github/workflows/
  ci.yml                        Ruff, pytest, JSON & JS syntax checks
  deploy-pages.yml              GitHub Pages deployment from web/
```

## Development

```bash
ruff check src tests
pytest
```

## License

[MIT](LICENSE)
