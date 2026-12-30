import WebGLTileLayer from "ol/layer/WebGLTile.js";
import VectorLayer from "ol/layer/Vector.js";
import GeoTIFF from "ol/source/GeoTIFF.js";
import VectorSource from "ol/source/Vector.js";
import GeoJSON from "ol/format/GeoJSON.js";
import { Fill, Stroke, Style } from "ol/style.js";
import { fromUrl } from "geotiff";

const tiffHandleCache = new Map();

function joinUrl(base, path) {
  const cleanBase = String(base || "").replace(/\/+$/, "");
  const cleanPath = String(path || "").replace(/^\/+/, "");
  return cleanBase ? `${cleanBase}/${cleanPath}` : cleanPath;
}

/**
 * Resolve a dataset item URL with priority:
 *  1) Absolute http(s) URL already on item.url
 *  2) Per-dataset dataset.baseUrl + item.file
 *  3) Global config.dataBaseUrl + item.url (or item.file if dataset.dir omitted)
 *  4) Relative item.url resolved against window.location.href
 */
export function resolveItemUrl(globalConfig, dataset, item) {
  if (/^https?:\/\//i.test(item.url || "")) {
    return item.url;
  }
  if (dataset.baseUrl) {
    return new URL(joinUrl(dataset.baseUrl, item.file), window.location.href).href;
  }
  if (globalConfig.dataBaseUrl) {
    const rel = item.url || item.file;
    return new URL(joinUrl(globalConfig.dataBaseUrl, rel), window.location.href).href;
  }
  return new URL(item.url || item.file, window.location.href).href;
}

/**
 * Build an OpenLayers WebGLTileLayer style expression from dataset config.
 * Supports:
 *  - categorical: discrete `classes` array with optional click-to-isolate filter
 *  - continuous: linear `colorRamp` interpolation over `valueRange`
 */
export function buildCogStyle(dataset, filterClass = null) {
  const v = ["band", 1];
  if (dataset.dataKind === "continuous") {
    const ramp = dataset.colorRamp || [];
    const nodata = typeof dataset.nodata === "number" ? dataset.nodata : null;
    const interp = ["interpolate", ["linear"], v];
    for (const [val, rgba] of ramp) {
      const a = rgba.length >= 4 ? rgba[3] : 1;
      interp.push(val, ["color", rgba[0], rgba[1], rgba[2], a]);
    }
    if (nodata !== null) {
      return {
        color: ["case", ["==", v, nodata], ["color", 0, 0, 0, 0], interp],
      };
    }
    return { color: interp };
  }

  // Categorical styling (dynamic class IDs, safe against float quirks)
  const dimmedAlpha = filterClass === null ? 1 : 0.14;
  const classes = (dataset.classes || [])
    .filter((c) => c.id !== dataset.nodata && c.id > 0)
    .sort((a, b) => a.id - b.id);

  const expr = ["case", ["<=", v, 0.5], ["color", 0, 0, 0, 0]];
  for (const cls of classes) {
    const alpha = filterClass === null || filterClass === cls.id ? 1 : dimmedAlpha;
    expr.push(["<=", v, cls.id + 0.5], ["color", cls.rgb[0], cls.rgb[1], cls.rgb[2], alpha]);
  }
  expr.push(["color", 0, 0, 0, 0]);
  return { color: expr };
}

export function createCogLayer(dataset, item, opts) {
  const { url, crsCode, visible, opacity, filterClass, onError, onTileLoadEnd } = opts;
  const nodata = typeof item.nodata === "number" ? item.nodata : dataset.nodata;
  const epsgCode = item.epsg ? `EPSG:${item.epsg}` : crsCode;
  const band = dataset.band || 1;

  const source = new GeoTIFF({
    normalize: false,
    interpolate: false,
    convertToRGB: false,
    projection: epsgCode,
    sourceOptions: {
      allowFullFile: false,
    },
    sources: [
      {
        url,
        bands: [band],
        ...(typeof nodata === "number" ? { nodata } : {}),
      },
    ],
  });

  source.on("change", () => {
    if (source.getState() === "error") {
      const err = typeof source.getError === "function" ? source.getError() : null;
      console.error("GeoTIFF source error:", url, err);
      if (onError) onError(url, err);
    }
  });

  let reportedTileErr = false;
  source.on("tileloaderror", (evt) => {
    console.error("Tile load error:", url, evt);
    if (reportedTileErr) return;
    reportedTileErr = true;
    if (onError) onError(url, new Error("Failed loading map tile."));
  });

  if (onTileLoadEnd) {
    source.on("tileloadend", () => onTileLoadEnd());
  }

  return new WebGLTileLayer({
    source,
    style: buildCogStyle(dataset, filterClass),
    opacity,
    visible,
    preload: 0,
    zIndex: dataset.zIndex ?? 10,
  });
}

export function createGeoJsonLayer(dataset, item, opts) {
  const { url, crsCode, visible, opacity, onError } = opts;
  const st = dataset.style || {};
  const strokeColor = st.strokeColor || "#d9480f";
  const strokeWidth = st.strokeWidth ?? 1.8;
  const fillColor = st.fillColor || "rgba(255, 107, 53, 0.28)";

  const source = new VectorSource({
    url,
    format: new GeoJSON({
      featureProjection: crsCode,
    }),
  });

  source.on("featuresloaderror", () => {
    if (onError) onError(url, new Error("Failed loading vector layer."));
  });

  const layer = new VectorLayer({
    source,
    opacity,
    visible,
    zIndex: dataset.zIndex ?? 15,
    style: new Style({
      stroke: new Stroke({ color: strokeColor, width: strokeWidth }),
      fill: new Fill({ color: fillColor }),
    }),
  });
  layer.set("datasetId", dataset.id);
  layer.set("itemYear", item.year);
  return layer;
}

export function getTiffHandle(url) {
  if (!tiffHandleCache.has(url)) {
    const p = (async () => {
      const tiff = await fromUrl(url, { allowFullFile: false });
      const image = await tiff.getImage(0);
      return { tiff, image };
    })();
    p.catch(() => tiffHandleCache.delete(url));
    tiffHandleCache.set(url, p);
  }
  return tiffHandleCache.get(url);
}

/**
 * Query a single pixel value from a COG at map coordinate `coord`.
 * Returns normalized numeric value (or null if outside raster / nodata).
 */
export async function queryCogPixel(url, coord, dataset) {
  const { image } = await getTiffHandle(url);
  const [ox, oy] = image.getOrigin();
  const [rx, ry] = image.getResolution();
  const w = image.getWidth();
  const h = image.getHeight();
  const col = Math.floor((coord[0] - ox) / rx);
  const row = Math.floor((coord[1] - oy) / ry);
  if (col < 0 || row < 0 || col >= w || row >= h) {
    return dataset.dataKind === "categorical" ? 0 : null;
  }
  const sampleIdx = Math.max(0, (dataset.band || 1) - 1);
  const rasters = await image.readRasters({
    window: [col, row, col + 1, row + 1],
    samples: [sampleIdx],
  });
  const rawVal = Number(rasters[0][0]);
  if (Number.isNaN(rawVal)) return null;

  if (dataset.dataKind === "continuous") {
    if (typeof dataset.nodata === "number" && rawVal === dataset.nodata) return null;
    return rawVal;
  }
  const validIds = new Set((dataset.classes || []).map((c) => c.id));
  return validIds.has(rawVal) ? rawVal : 0;
}

export function getItemForYear(dataset, year) {
  if (!dataset || !Array.isArray(dataset.items)) return null;
  if (!dataset.temporal) {
    return dataset.items[0] || null;
  }
  return dataset.items.find((it) => it.year === year) || null;
}

export function computeRampCss(colorRamp) {
  if (!Array.isArray(colorRamp) || colorRamp.length < 2) {
    return "linear-gradient(90deg, #e2e8f0, #334155)";
  }
  const minV = colorRamp[0][0];
  const maxV = colorRamp[colorRamp.length - 1][0];
  const span = Math.max(1e-9, maxV - minV);
  const stops = colorRamp.map(([val, rgba]) => {
    const pct = (((val - minV) / span) * 100).toFixed(1);
    const a = rgba.length >= 4 ? rgba[3] : 1;
    return `rgba(${rgba[0]}, ${rgba[1]}, ${rgba[2]}, ${a}) ${pct}%`;
  });
  return `linear-gradient(90deg, ${stops.join(", ")})`;
}
