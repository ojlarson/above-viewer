# Adding New Datasets & Layers

All datasets, basemaps, projection settings, and app labels live in **`datasets.json`** at the repository root. You do **not** need to edit Python or JavaScript code to add new annual layers.

After editing `datasets.json` and adding files to the dataset's folder:

```bash
above-viewer catalog
```

Then refresh the browser (and restart `above-viewer serve` if you added a new local directory). When more than one dataset is defined, a **Layers** panel automatically appears on the right sidebar with independent visibility checkboxes, opacity sliders, active-year availability dots, and a click-to-focus selector for the chart and legend.

## Example 1: Annual Fire Perimeters (GeoJSON Vector Polygons)

Create a folder `fire_perimeters/` with yearly files like `fires_2004.geojson`, `fires_2005.geojson`, then add to `datasets.json` → `"datasets"`:

```json
{
  "id": "fire_perimeters",
  "label": "Fire Perimeters",
  "shortLabel": "Fires",
  "description": "Annual wildfire perimeter polygons.",
  "type": "geojson",
  "dataKind": "vector",
  "dir": "fire_perimeters",
  "pattern": "*.geojson",
  "temporal": true,
  "chartable": false,
  "defaultVisible": true,
  "defaultOpacity": 0.85,
  "zIndex": 18,
  "style": {
    "strokeColor": "#d9480f",
    "strokeWidth": 1.6,
    "fillColor": "rgba(255, 107, 53, 0.25)",
    "legendColor": "#d9480f"
  },
  "popupFields": ["FIRE_NAME", "ACRES", "FIRE_YEAR"]
}
```

Clicking inside any polygon shows its `popupFields` in the **Selected Pixel** card right above the stats row.

## Example 2: Continuous Disturbance / Burn Severity (COG)

Create a folder `disturbance_tifs/` with yearly `*_cog.tif` files, then add:

```json
{
  "id": "burn_severity",
  "label": "Burn Severity (dNBR)",
  "shortLabel": "dNBR",
  "description": "Annual differenced Normalized Burn Ratio.",
  "type": "cog",
  "dataKind": "continuous",
  "dir": "disturbance_tifs",
  "pattern": "*_cog.tif",
  "temporal": true,
  "chartable": true,
  "defaultVisible": false,
  "defaultOpacity": 0.8,
  "zIndex": 12,
  "band": 1,
  "nodata": -9999,
  "unit": "dNBR",
  "decimals": 0,
  "valueRange": [0, 1000],
  "colorRamp": [
    [0, [255, 255, 204, 0.0]],
    [250, [254, 217, 118, 0.75]],
    [550, [253, 141, 60, 0.9]],
    [1000, [189, 0, 38, 1.0]]
  ]
}
```

## Example 3: Second Categorical Vegetation / Disturbance Product (COG)

```json
{
  "id": "disturbance_agent",
  "label": "Disturbance Agent",
  "shortLabel": "Disturbance",
  "description": "Annual disturbance attribution (fire, harvest, insect).",
  "type": "cog",
  "dataKind": "categorical",
  "dir": "disturbance_agent",
  "pattern": "*_cog.tif",
  "temporal": true,
  "chartable": true,
  "filterable": true,
  "defaultVisible": false,
  "defaultOpacity": 0.9,
  "zIndex": 14,
  "band": 1,
  "nodata": 0,
  "legendTitle": "Disturbance Classes",
  "classes": [
    { "id": 0, "label": "None", "short": "None", "color": "#d9e3ec", "rgb": [0, 0, 0], "desc": "No disturbance." },
    { "id": 1, "label": "Fire", "short": "Fire", "color": "#e03131", "rgb": [224, 49, 49], "desc": "Wildfire disturbance." },
    { "id": 2, "label": "Harvest", "short": "Harv.", "color": "#f08c00", "rgb": [240, 140, 0], "desc": "Timber harvest." },
    { "id": 3, "label": "Insect", "short": "Insct", "color": "#7048e8", "rgb": [112, 72, 232], "desc": "Insect defoliation/mortality." }
  ]
}
```

## Hosting Each Dataset Remotely (AWS S3 / Cloudflare R2)

- **Shared bucket**: Set `"dataBaseUrl": "https://cdn.example.com"` in `web/config.json`. Item paths like `above_tifs/...` and `fire_perimeters/...` resolve relative to that base URL.
- **Separate bucket per dataset**: Add `"baseUrl": "https://fires-bucket.example.com"` directly on that dataset object in `datasets.json`.
