import OlMap from "ol/Map.js";
import View from "ol/View.js";
import TileLayer from "ol/layer/Tile.js";
import VectorLayer from "ol/layer/Vector.js";
import Graticule from "ol/layer/Graticule.js";
import XYZ from "ol/source/XYZ.js";
import VectorSource from "ol/source/Vector.js";
import Feature from "ol/Feature.js";
import Point from "ol/geom/Point.js";
import { register } from "ol/proj/proj4.js";
import { get as getProjection, transform } from "ol/proj.js";
import { ScaleLine, defaults as defaultControls } from "ol/control.js";
import { Style, Circle as CircleStyle, Fill, Stroke } from "ol/style.js";
import proj4 from "proj4";

import {
  buildCogStyle,
  computeRampCss,
  createCogLayer,
  createGeoJsonLayer,
  getItemForYear,
  queryCogPixel,
  resolveItemUrl,
} from "./layers.js";
import { computeAxisYears, renderTimeSeriesChart, yearFromChartEvent } from "./chart.js";

const state = {
  config: { dataBaseUrl: "", catalogUrl: "catalog.json" },
  catalog: null,
  crsCode: "EPSG:3338",
  datasets: [],                // catalog dataset definitions
  datasetsById: new Map(),     // id -> dataset
  classesByDataset: new Map(), // id -> Map(classId -> classObj)
  layerState: new Map(),       // id -> { visible, opacity, filterClass, olLayers: Map(key->layer) }
  activeDatasetId: null,       // focused dataset for chart & legend
  years: [],
  activeYear: 1995,
  activeBasemap: "streets",
  showGrid: true,
  playing: false,
  playTimer: null,
  selected: null,              // { coord, lonLat, valuesByDataset: Map(dsId->Map(yr->val)), vectorHits: [], loading }
  queryToken: 0,
  hoverChartYear: null,
  map: null,
  basemapLayers: new Map(),
  graticuleLayer: null,
  markerSource: null,
  markerFeature: null,
};

const el = {
  appTitle: document.getElementById("app-title"),
  appSubtitle: document.getElementById("app-subtitle"),
  noticeBanner: document.getElementById("notice-banner"),
  btnZoomIn: document.getElementById("btn-zoom-in"),
  btnZoomOut: document.getElementById("btn-zoom-out"),
  btnReset: document.getElementById("btn-reset-view"),
  btnGrid: document.getElementById("btn-toggle-grid"),
  basemapSwitcher: document.getElementById("basemap-switcher"),
  opacitySlider: document.getElementById("opacity-slider"),
  filterBanner: document.getElementById("filter-banner"),
  filterSwatch: document.getElementById("filter-swatch"),
  filterLabel: document.getElementById("filter-label"),
  btnClearFilter: document.getElementById("btn-clear-filter"),
  missingOverlay: document.getElementById("missing-year-overlay"),
  missingTitle: document.getElementById("missing-title"),
  missingDesc: document.getElementById("missing-desc"),
  cursorCoords: document.getElementById("cursor-coords"),
  cursorValue: document.getElementById("cursor-value"),
  btnPlay: document.getElementById("btn-play"),
  btnPrev: document.getElementById("btn-prev"),
  btnNext: document.getElementById("btn-next"),
  yearLabel: document.getElementById("active-year-label"),
  yearSlider: document.getElementById("year-slider"),
  sliderTicks: document.getElementById("slider-ticks"),
  speedSelect: document.getElementById("speed-select"),
  layersList: document.getElementById("layers-list"),
  layersCard: document.getElementById("layers-card"),
  pixelEmpty: document.getElementById("pixel-empty"),
  pixelDetails: document.getElementById("pixel-details"),
  detailSwatch: document.getElementById("detail-swatch"),
  detailId: document.getElementById("detail-id"),
  detailYear: document.getElementById("detail-year"),
  detailName: document.getElementById("detail-name"),
  detailDesc: document.getElementById("detail-desc"),
  detailLatLon: document.getElementById("detail-latlon"),
  vectorHitsWrap: document.getElementById("vector-hits"),
  statsRow: document.getElementById("stats-row"),
  statValid: document.getElementById("stat-valid"),
  statChanges: document.getElementById("stat-changes"),
  statUnique: document.getElementById("stat-unique"),
  statSpan: document.getElementById("stat-span"),
  chartWrap: document.getElementById("chart-wrap"),
  chartSvg: document.getElementById("ts-chart"),
  chartTooltip: document.getElementById("chart-tooltip"),
  chartStatus: document.getElementById("chart-status"),
  stripBar: document.getElementById("timeline-strip"),
  stripAxis: document.getElementById("strip-axis"),
  legendTitle: document.getElementById("legend-title"),
  legendHint: document.getElementById("legend-hint"),
  legendList: document.getElementById("legend-list"),
};

function showNotice(html) {
  el.noticeBanner.innerHTML = html;
  el.noticeBanner.classList.remove("hidden");
}

function getActiveDataset() {
  return state.datasetsById.get(state.activeDatasetId) || state.datasets[0] || null;
}

function getActiveClassesById(ds = getActiveDataset()) {
  if (!ds) return new Map();
  return state.classesByDataset.get(ds.id) || new Map();
}

function getAvailableYearsSet(ds = getActiveDataset()) {
  const out = new Set();
  if (!ds) return out;
  if (!ds.temporal) {
    for (const y of state.years) out.add(y);
    return out;
  }
  for (const item of ds.items || []) {
    if (typeof item.year === "number") out.add(item.year);
  }
  return out;
}

function registerCrs(crs) {
  const code = crs?.code || "EPSG:3338";
  state.crsCode = code;
  if (crs?.proj4) {
    proj4.defs(code, crs.proj4);
    register(proj4);
  }
  const proj = getProjection(code);
  if (proj) {
    if (Array.isArray(crs?.extent) && !proj.getExtent()) {
      proj.setExtent(crs.extent);
    }
    if (Array.isArray(crs?.worldExtent) && !proj.getWorldExtent()) {
      proj.setWorldExtent(crs.worldExtent);
    }
  }
  return proj;
}

function renderBasemapSwitcher() {
  const basemaps = state.catalog.basemaps || [];
  el.basemapSwitcher.innerHTML = "";
  const items = [{ id: "none", label: "None" }, ...basemaps];
  for (const bm of items) {
    const btn = document.createElement("button");
    btn.className = "bm-btn" + (bm.id === state.activeBasemap ? " active" : "");
    btn.dataset.basemap = bm.id;
    btn.type = "button";
    btn.textContent = bm.label;
    btn.setAttribute("aria-pressed", String(bm.id === state.activeBasemap));
    btn.addEventListener("click", () => setBasemap(bm.id));
    el.basemapSwitcher.appendChild(btn);
  }
}

function setBasemap(key) {
  state.activeBasemap = key;
  for (const [bmKey, layer] of state.basemapLayers.entries()) {
    layer.setVisible(bmKey === key);
  }
  for (const btn of el.basemapSwitcher.querySelectorAll(".bm-btn")) {
    const isActive = btn.dataset.basemap === key;
    btn.classList.toggle("active", isActive);
    btn.setAttribute("aria-pressed", String(isActive));
  }
}

function handleLayerError(dataset, url, err) {
  showNotice(
    `Could not load <strong>${dataset.label}</strong> (<code>${url}</code>)` +
      (err?.message ? ` — ${err.message}` : "") +
      ". Verify the file exists and range/CORS headers are enabled."
  );
}

function getOrCreateLayerForItem(dataset, item, visible) {
  const ls = state.layerState.get(dataset.id);
  const key = dataset.temporal ? String(item.year) : "static";
  if (ls.olLayers.has(key)) {
    return ls.olLayers.get(key);
  }
  const url = resolveItemUrl(state.config, dataset, item);
  let olLayer;
  if (dataset.type === "geojson") {
    olLayer = createGeoJsonLayer(dataset, item, {
      url,
      crsCode: state.crsCode,
      visible,
      opacity: ls.opacity,
      onError: (u, e) => handleLayerError(dataset, u, e),
    });
  } else {
    olLayer = createCogLayer(dataset, item, {
      url,
      crsCode: state.crsCode,
      visible,
      opacity: ls.opacity,
      filterClass: ls.filterClass,
      onError: (u, e) => handleLayerError(dataset, u, e),
      onTileLoadEnd: () => {
        if (state.map) state.map.render();
      },
    });
  }
  ls.olLayers.set(key, olLayer);
  state.map.addLayer(olLayer);
  return olLayer;
}

function syncMapLayers() {
  for (const ds of state.datasets) {
    const ls = state.layerState.get(ds.id);
    const activeItem = getItemForYear(ds, state.activeYear);
    const activeKey = activeItem ? (ds.temporal ? String(activeItem.year) : "static") : null;

    for (const [k, layer] of ls.olLayers.entries()) {
      layer.setVisible(ls.visible && k === activeKey);
      layer.setOpacity(ls.opacity);
    }

    if (ls.visible && activeItem) {
      const layer = getOrCreateLayerForItem(ds, activeItem, true);
      layer.setVisible(true);
      layer.setOpacity(ls.opacity);
    }
  }

  const activeDs = getActiveDataset();
  const activeItem = activeDs ? getItemForYear(activeDs, state.activeYear) : null;
  const activeLs = activeDs ? state.layerState.get(activeDs.id) : null;
  if (activeDs && activeLs?.visible && !activeItem) {
    el.missingTitle.textContent = `No Data for ${state.activeYear}`;
    el.missingDesc.textContent = `No ${activeDs.shortLabel || activeDs.label} layer is available for ${state.activeYear}.`;
    el.missingOverlay.classList.remove("hidden");
  } else {
    el.missingOverlay.classList.add("hidden");
  }
}

function renderLayersPanel() {
  // Keep UI ultra-clean when only a single dataset is configured
  if (state.datasets.length <= 1) {
    el.layersCard.classList.add("hidden");
    return;
  }
  el.layersCard.classList.remove("hidden");
  el.layersList.innerHTML = "";

  for (const ds of state.datasets) {
    const ls = state.layerState.get(ds.id);
    const isFocused = ds.id === state.activeDatasetId;
    const hasYear = Boolean(getItemForYear(ds, state.activeYear));

    const row = document.createElement("div");
    row.className = "layer-row" + (isFocused ? " focused" : "");

    const head = document.createElement("div");
    head.className = "layer-row-head";

    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = ls.visible;
    check.title = `Toggle ${ds.label}`;
    check.addEventListener("change", () => {
      ls.visible = check.checked;
      syncMapLayers();
    });

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "layer-name-btn";
    btn.textContent = ds.label;
    btn.title = ds.description || ds.label;
    btn.addEventListener("click", () => setActiveDataset(ds.id));

    const dot = document.createElement("span");
    dot.className = "layer-status-dot " + (hasYear ? "ok" : "missing");
    dot.title = hasYear ? `Available for ${state.activeYear}` : `No data for ${state.activeYear}`;

    head.appendChild(check);
    head.appendChild(btn);
    head.appendChild(dot);

    const opRow = document.createElement("div");
    opRow.className = "layer-opacity-row";
    const op = document.createElement("input");
    op.type = "range";
    op.min = "0.05";
    op.max = "1";
    op.step = "0.05";
    op.value = String(ls.opacity);
    op.setAttribute("aria-label", `${ds.label} opacity`);
    op.addEventListener("input", () => {
      ls.opacity = parseFloat(op.value);
      if (isFocused) el.opacitySlider.value = String(ls.opacity);
      for (const layer of ls.olLayers.values()) layer.setOpacity(ls.opacity);
    });
    opRow.appendChild(op);

    row.appendChild(head);
    row.appendChild(opRow);
    el.layersList.appendChild(row);
  }
}

function setActiveDataset(dsId) {
  if (!state.datasetsById.has(dsId)) return;
  state.activeDatasetId = dsId;
  const ds = getActiveDataset();
  const ls = state.layerState.get(dsId);
  el.opacitySlider.value = String(ls.opacity);
  updateFilterUI();
  renderLayersPanel();
  renderSliderTicks();
  updatePixelPanel();
  renderChart();
  renderStrip();
  renderLegend();
  syncMapLayers();
  if (ds && !ds.chartable) {
    el.chartStatus.textContent = "Click chart to jump year";
  } else {
    el.chartStatus.textContent = "Click chart to jump year";
  }
}

function initMap() {
  const proj = registerCrs(state.catalog.crs);

  const basemapList = [];
  for (const bm of state.catalog.basemaps || []) {
    const layer = new TileLayer({
      source: new XYZ({
        url: bm.url,
        maxZoom: bm.maxZoom ?? 19,
        attributions: bm.attributions || "",
        crossOrigin: "anonymous",
      }),
      visible: bm.id === state.activeBasemap,
      zIndex: 0,
    });
    state.basemapLayers.set(bm.id, layer);
    basemapList.push(layer);
  }

  state.graticuleLayer = new Graticule({
    strokeStyle: new Stroke({
      color: "rgba(30, 58, 95, 0.22)",
      width: 1,
      lineDash: [2, 4],
    }),
    showLabels: true,
    wrapX: false,
    visible: state.showGrid,
    zIndex: 20,
  });

  state.markerSource = new VectorSource();
  const markerLayer = new VectorLayer({
    source: state.markerSource,
    zIndex: 30,
    style: [
      new Style({
        image: new CircleStyle({
          radius: 9,
          stroke: new Stroke({ color: "#ffffff", width: 3.5 }),
        }),
      }),
      new Style({
        image: new CircleStyle({
          radius: 9,
          stroke: new Stroke({ color: "#0f172a", width: 1.8 }),
        }),
      }),
      new Style({
        image: new CircleStyle({
          radius: 3,
          fill: new Fill({ color: "#e11d48" }),
        }),
      }),
    ],
  });

  const view = new View({
    projection: proj,
    center: [370000, 1700000],
    zoom: 4,
    minZoom: 1,
    maxZoom: 20,
  });

  state.map = new OlMap({
    target: "map",
    layers: [...basemapList, state.graticuleLayer, markerLayer],
    view,
    controls: defaultControls({ zoom: false, rotate: false }).extend([
      new ScaleLine({ units: "metric" }),
    ]),
  });

  fitExtent(false);

  state.map.on("pointermove", (evt) => {
    if (evt.dragging) return;
    const coord = evt.coordinate;
    const lonLat = transform(coord, state.crsCode, "EPSG:4326");
    el.cursorCoords.textContent =
      `${lonLat[1].toFixed(4)}°, ${lonLat[0].toFixed(4)}°  |  ` +
      `${Math.round(coord[0]).toLocaleString()}, ${Math.round(coord[1]).toLocaleString()} m`;

    const ds = getActiveDataset();
    if (!ds || ds.type !== "cog") {
      el.cursorValue.textContent = "";
      return;
    }
    const ls = state.layerState.get(ds.id);
    const activeItem = getItemForYear(ds, state.activeYear);
    if (!activeItem) {
      el.cursorValue.textContent = `${state.activeYear} unavailable`;
      return;
    }
    const key = ds.temporal ? String(activeItem.year) : "static";
    const olLayer = ls?.olLayers.get(key);
    if (!olLayer) {
      el.cursorValue.textContent = "";
      return;
    }
    try {
      const data = olLayer.getData(evt.pixel);
      if (data && data.length > 0) {
        const raw = data[0];
        if (ds.dataKind === "continuous") {
          if (typeof ds.nodata === "number" && raw === ds.nodata) {
            el.cursorValue.textContent = "No Data";
            return;
          }
          const dec = ds.decimals ?? 1;
          el.cursorValue.textContent = `${raw.toFixed(dec)}${ds.unit ? " " + ds.unit : ""}`;
          return;
        }
        const val = Math.round(raw);
        const cls = getActiveClassesById(ds).get(val);
        if (cls && val !== ds.nodata && val > 0) {
          el.cursorValue.innerHTML =
            `<span class="swatch" style="background:${cls.color}"></span>${val} ${cls.label}`;
          return;
        }
        el.cursorValue.textContent = "0 No Data";
        return;
      }
    } catch {
      // Ignore while WebGL tile uploads
    }
    el.cursorValue.textContent = "";
  });

  state.map.on("singleclick", (evt) => {
    queryCoordinate(evt.coordinate, evt.pixel);
  });
}

function fitExtent(animate = true) {
  if (!state.map) return;
  const extent = state.catalog?.extent || state.catalog?.crs?.extent;
  if (!extent) return;
  state.map.getView().fit(extent, {
    padding: [28, 28, 42, 28],
    duration: animate ? 200 : 0,
  });
}

function setMarker(coord) {
  if (!state.markerSource) return;
  if (!state.markerFeature) {
    state.markerFeature = new Feature({ geometry: new Point(coord) });
    state.markerSource.addFeature(state.markerFeature);
  } else {
    state.markerFeature.getGeometry().setCoordinates(coord);
  }
}

function collectVectorHits(pixel) {
  const hits = [];
  if (!state.map || !pixel) return hits;
  state.map.forEachFeatureAtPixel(pixel, (feature, layer) => {
    const dsId = layer?.get?.("datasetId");
    if (!dsId) return;
    const ds = state.datasetsById.get(dsId);
    if (!ds) return;
    const props = feature.getProperties();
    const fields = ds.popupFields?.length
      ? ds.popupFields
      : Object.keys(props).filter((k) => k !== feature.getGeometryName()).slice(0, 6);
    const summary = {};
    for (const f of fields) {
      if (props[f] !== undefined && props[f] !== null && props[f] !== "") {
        summary[f] = props[f];
      }
    }
    hits.push({ datasetLabel: ds.label, color: ds.style?.legendColor || "#d9480f", summary });
  });
  return hits;
}

async function queryCoordinate(coord, pixel = null) {
  const lonLat = transform(coord, state.crsCode, "EPSG:4326");
  const token = ++state.queryToken;
  setMarker(coord);

  const valuesByDataset = new Map();
  for (const ds of state.datasets) {
    if (ds.type === "cog" && ds.chartable) {
      const m = new Map();
      for (const yr of state.years) m.set(yr, null);
      valuesByDataset.set(ds.id, m);
    }
  }

  state.selected = {
    coord,
    lonLat,
    valuesByDataset,
    vectorHits: collectVectorHits(pixel),
    loading: true,
  };
  updatePixelPanel();
  renderChart();
  renderStrip();

  // Build tasks for every chartable COG dataset (focused dataset first for snappy feedback)
  const orderedDatasets = state.datasets
    .filter((ds) => ds.type === "cog" && ds.chartable)
    .sort((a, b) => (a.id === state.activeDatasetId ? -1 : b.id === state.activeDatasetId ? 1 : 0));

  const tasks = [];
  for (const ds of orderedDatasets) {
    const items = (ds.items || []).slice().sort((a, b) => (a.year ?? 0) - (b.year ?? 0));
    for (const item of items) {
      tasks.push({ ds, item });
    }
  }

  if (!tasks.length) {
    state.selected.loading = false;
    updatePixelPanel();
    return;
  }

  let done = 0;
  let idx = 0;
  el.chartStatus.textContent = `Querying pixels… 0/${tasks.length}`;

  async function worker() {
    while (idx < tasks.length) {
      if (token !== state.queryToken) return;
      const { ds, item } = tasks[idx++];
      const url = resolveItemUrl(state.config, ds, item);
      try {
        const val = await queryCogPixel(url, coord, ds);
        if (token === state.queryToken && typeof item.year === "number") {
          valuesByDataset.get(ds.id)?.set(item.year, val);
        }
      } catch (err) {
        console.warn(`Pixel query failed (${ds.id} ${item.year}):`, err);
      }
      done++;
      if (token === state.queryToken) {
        if (done === tasks.length) {
          state.selected.loading = false;
          el.chartStatus.textContent = "Click chart to jump year";
        } else {
          el.chartStatus.textContent = `Querying pixels… ${done}/${tasks.length}`;
        }
        updatePixelPanel();
        renderChart();
        renderStrip();
      }
    }
  }

  const concurrency = Math.min(6, tasks.length);
  await Promise.all(Array.from({ length: concurrency }, worker));
}

function updatePixelPanel() {
  if (!state.selected) {
    el.pixelEmpty.classList.remove("hidden");
    el.pixelDetails.classList.add("hidden");
    return;
  }
  el.pixelEmpty.classList.add("hidden");
  el.pixelDetails.classList.remove("hidden");

  const ds = getActiveDataset();
  const { lonLat, valuesByDataset, vectorHits, loading } = state.selected;
  const yr = state.activeYear;
  const values = ds ? valuesByDataset.get(ds.id) : null;
  const val = values ? values.get(yr) : null;
  const activeItem = ds ? getItemForYear(ds, yr) : null;

  el.detailYear.textContent = String(yr);
  el.detailLatLon.textContent = `${lonLat[1].toFixed(4)}°, ${lonLat[0].toFixed(4)}°`;

  if (!ds || ds.type !== "cog") {
    el.detailSwatch.style.background = ds?.style?.legendColor || "#d9480f";
    el.detailId.textContent = ds ? ds.shortLabel.toUpperCase() : "LAYER";
    el.detailName.textContent = ds?.label || "Vector Layer";
    el.detailDesc.textContent = ds?.description || "Click features on the map to inspect attributes.";
    el.statsRow.classList.add("hidden");
  } else {
    el.statsRow.classList.remove("hidden");
    if (!activeItem) {
      el.detailSwatch.style.background = "#e2e8f0";
      el.detailId.textContent = "UNAVAILABLE";
      el.detailName.textContent = `No data for ${yr}`;
      el.detailDesc.textContent = `No ${ds.shortLabel || ds.label} record exists for ${yr}.`;
    } else if (loading && val === null) {
      el.detailSwatch.style.background = "#e2e8f0";
      el.detailId.textContent = "LOADING";
      el.detailName.textContent = "Loading value…";
      el.detailDesc.textContent = `Reading ${ds.shortLabel || ds.label} data for ${yr}.`;
    } else if (ds.dataKind === "continuous") {
      el.detailSwatch.style.background = computeRampCss(ds.colorRamp);
      el.detailId.textContent = ds.shortLabel.toUpperCase();
      el.detailName.textContent =
        val === null ? "No Data" : `${val.toFixed(ds.decimals ?? 1)}${ds.unit ? " " + ds.unit : ""}`;
      el.detailDesc.textContent = ds.description || "";
    } else if (val === null || val === 0) {
      const cls = getActiveClassesById(ds).get(0);
      el.detailSwatch.style.background =
        "repeating-linear-gradient(-45deg, #fff, #fff 3px, #cbd5e1 3px, #cbd5e1 5px)";
      el.detailId.textContent = "ID 0 / NODATA";
      el.detailName.textContent = cls?.label || "No Data";
      el.detailDesc.textContent = cls?.desc || "";
    } else {
      const cls = getActiveClassesById(ds).get(val);
      el.detailSwatch.style.background = cls?.color || "#475569";
      el.detailId.textContent = `ID ${val}`;
      el.detailName.textContent = cls?.label || `Class ${val}`;
      el.detailDesc.textContent = cls?.desc || "";
    }

    // Stats for focused dataset
    let validCount = 0;
    let transitions = 0;
    const unique = new Set();
    let prev = null;
    let first = null;
    let last = null;
    if (values) {
      for (const y of state.years) {
        const v = values.get(y);
        const valid =
          ds.dataKind === "continuous" ? v !== null && v !== undefined : v !== null && v > 0;
        if (valid) {
          validCount++;
          unique.add(v);
          if (prev !== null && prev !== v) transitions++;
          prev = v;
          if (first === null) first = v;
          last = v;
        }
      }
    }
    el.statValid.textContent = String(validCount);
    el.statChanges.textContent = ds.dataKind === "continuous" ? "—" : String(transitions);
    el.statUnique.textContent = ds.dataKind === "continuous" ? "—" : String(unique.size);
    if (first !== null && last !== null) {
      const dec = ds.decimals ?? 1;
      const fmt = (x) => (ds.dataKind === "continuous" ? x.toFixed(dec) : String(x));
      el.statSpan.textContent = first === last ? fmt(first) : `${fmt(first)} → ${fmt(last)}`;
    } else {
      el.statSpan.textContent = "—";
    }
  }

  // Intersecting vector feature attributes (e.g. fire perimeters)
  if (vectorHits && vectorHits.length) {
    el.vectorHitsWrap.classList.remove("hidden");
    el.vectorHitsWrap.innerHTML = vectorHits
      .map((hit) => {
        const rows = Object.entries(hit.summary)
          .map(([k, v]) => `<div class="vh-row"><span>${k}</span><strong>${v}</strong></div>`)
          .join("");
        return (
          `<div class="vh-card" style="border-left-color:${hit.color}">` +
          `<div class="vh-title">${hit.datasetLabel}</div>${rows}</div>`
        );
      })
      .join("");
  } else {
    el.vectorHitsWrap.classList.add("hidden");
    el.vectorHitsWrap.innerHTML = "";
  }
}

function renderChart() {
  const ds = getActiveDataset();
  const values = state.selected && ds ? state.selected.valuesByDataset.get(ds.id) : null;
  renderTimeSeriesChart(el.chartSvg, el.chartWrap, {
    dataset: ds,
    years: state.years,
    availableYears: getAvailableYearsSet(ds),
    activeYear: state.activeYear,
    hoverYear: state.hoverChartYear,
    values,
    classesById: getActiveClassesById(ds),
    hasSelection: Boolean(state.selected && ds?.chartable),
  });
}

function renderStrip() {
  const ds = getActiveDataset();
  const avail = getAvailableYearsSet(ds);
  const classesById = getActiveClassesById(ds);
  const values = state.selected && ds ? state.selected.valuesByDataset.get(ds.id) : null;

  el.stripBar.style.gridTemplateColumns = `repeat(${state.years.length}, minmax(0, 1fr))`;
  el.stripBar.innerHTML = "";
  for (const yr of state.years) {
    const cell = document.createElement("div");
    cell.className = "strip-cell";
    if (!avail.has(yr)) {
      cell.classList.add("missing");
      cell.title = `${yr}: no data`;
    } else if (values && ds?.dataKind === "categorical") {
      const v = values.get(yr);
      if (v !== null && v !== undefined && v > 0) {
        const cls = classesById.get(v);
        cell.style.background = cls?.color || "#475569";
        cell.title = `${yr}: ID ${v} — ${cls?.label || v}`;
      } else {
        cell.title = `${yr}: ${v === 0 ? "No Data (0)" : "loading…"}`;
      }
    } else {
      cell.style.background = ds?.style?.legendColor || "#99cbbd";
      cell.title = `${yr}: available`;
    }
    if (yr === state.activeYear) cell.classList.add("active");
    cell.addEventListener("click", () => setActiveYear(yr));
    el.stripBar.appendChild(cell);
  }
}

function renderSliderTicks() {
  el.sliderTicks.innerHTML = "";
  const avail = getAvailableYearsSet(getActiveDataset());
  const axisYears = new Set(computeAxisYears(state.years, 6));
  for (const yr of state.years) {
    const dot = document.createElement("span");
    dot.className = "tick-dot";
    if (avail.has(yr)) {
      dot.classList.add("available");
      dot.title = `${yr} (available)`;
    }
    if (yr === state.activeYear) dot.classList.add("active");
    if (axisYears.has(yr)) {
      const lbl = document.createElement("span");
      lbl.className = "tick-label";
      lbl.textContent = String(yr);
      dot.appendChild(lbl);
    }
    el.sliderTicks.appendChild(dot);
  }
}

function renderLegend() {
  const ds = getActiveDataset();
  const ls = ds ? state.layerState.get(ds.id) : null;
  el.legendList.innerHTML = "";
  if (!ds) return;

  el.legendTitle.textContent = ds.legendTitle || `${ds.label} Legend`;

  if (ds.type === "geojson") {
    el.legendHint.textContent = "Vector overlay";
    const li = document.createElement("li");
    li.className = "legend-item";
    const st = ds.style || {};
    li.innerHTML =
      `<div class="legend-row">` +
      `<span class="legend-swatch" style="background:${st.fillColor};border:2px solid ${st.strokeColor}"></span>` +
      `<span class="legend-name">${ds.label}</span></div>` +
      (ds.description ? `<p class="legend-desc">${ds.description}</p>` : "");
    el.legendList.appendChild(li);
    return;
  }

  if (ds.dataKind === "continuous") {
    el.legendHint.textContent = ds.unit || "";
    const li = document.createElement("li");
    li.className = "legend-item";
    const [minV, maxV] = ds.valueRange || [0, 1];
    li.innerHTML =
      `<div class="legend-ramp" style="background:${computeRampCss(ds.colorRamp)}"></div>` +
      `<div class="legend-ramp-labels"><span>${minV}${ds.unit ? " " + ds.unit : ""}</span>` +
      `<span>${maxV}${ds.unit ? " " + ds.unit : ""}</span></div>` +
      (ds.description ? `<p class="legend-desc" style="margin-left:0">${ds.description}</p>` : "");
    el.legendList.appendChild(li);
    return;
  }

  el.legendHint.textContent = ds.filterable ? "Click to isolate on map" : "";
  const classes = (ds.classes || []).slice();
  const nonZero = classes.filter((c) => c.id !== 0).sort((a, b) => a.id - b.id);
  const zero = classes.filter((c) => c.id === 0);
  const ordered = [...nonZero, ...zero];

  for (const cls of ordered) {
    const li = document.createElement("li");
    li.className = "legend-item" + (ls?.filterClass === cls.id ? " selected" : "");
    const row = document.createElement("div");
    row.className = "legend-row";
    row.innerHTML =
      `<span class="legend-id">${cls.id}</span>` +
      `<span class="legend-swatch${cls.id === 0 ? " nodata" : ""}"${cls.id > 0 ? ` style="background:${cls.color}"` : ""}></span>` +
      `<span class="legend-name">${cls.label}</span>`;
    li.appendChild(row);
    if (cls.desc) {
      const desc = document.createElement("p");
      desc.className = "legend-desc";
      desc.textContent = cls.desc;
      li.appendChild(desc);
    }

    if (ds.filterable && cls.id > 0) {
      li.addEventListener("click", () => {
        ls.filterClass = ls.filterClass === cls.id ? null : cls.id;
        updateFilterUI();
        applyStyleToDataset(ds);
        renderLegend();
      });
    }
    el.legendList.appendChild(li);
  }
}

function updateFilterUI() {
  const ds = getActiveDataset();
  const ls = ds ? state.layerState.get(ds.id) : null;
  if (!ds || !ls || ls.filterClass === null) {
    el.filterBanner.classList.add("hidden");
    return;
  }
  const cls = getActiveClassesById(ds).get(ls.filterClass);
  if (!cls) {
    el.filterBanner.classList.add("hidden");
    return;
  }
  el.filterSwatch.style.background = cls.color;
  el.filterLabel.textContent = `Highlighting ID ${cls.id}: ${cls.label}`;
  el.filterBanner.classList.remove("hidden");
}

function applyStyleToDataset(ds) {
  if (ds.type !== "cog") return;
  const ls = state.layerState.get(ds.id);
  const style = buildCogStyle(ds, ls.filterClass);
  for (const layer of ls.olLayers.values()) {
    layer.setStyle(style);
  }
}

function setActiveYear(year) {
  const yMin = state.years[0];
  const yMax = state.years[state.years.length - 1];
  const clamped = Math.max(yMin, Math.min(yMax, Math.round(year)));
  state.activeYear = clamped;
  el.yearSlider.value = String(clamped);
  el.yearLabel.textContent = String(clamped);

  syncMapLayers();
  renderLayersPanel();
  renderSliderTicks();
  updatePixelPanel();
  renderChart();
  renderStrip();
}

function stepYear(delta, availableOnly = false) {
  if (availableOnly) {
    const avail = Array.from(getAvailableYearsSet(getActiveDataset())).sort((a, b) => a - b);
    if (avail.length === 0) return;
    const idx = avail.indexOf(state.activeYear);
    const nextIdx = idx === -1 ? 0 : (idx + delta + avail.length) % avail.length;
    setActiveYear(avail[nextIdx]);
    return;
  }
  const yMin = state.years[0];
  const yMax = state.years[state.years.length - 1];
  let next = state.activeYear + delta;
  if (next > yMax) next = yMin;
  if (next < yMin) next = yMax;
  setActiveYear(next);
}

function togglePlay() {
  const avail = getAvailableYearsSet(getActiveDataset());
  if (avail.size <= 1 && !state.playing) {
    const only = [...avail][0];
    if (only !== undefined) setActiveYear(only);
    return;
  }
  state.playing = !state.playing;
  if (state.playing) {
    el.btnPlay.textContent = "❚❚";
    const ms = parseInt(el.speedSelect.value, 10) || 700;
    state.playTimer = setInterval(() => stepYear(1, true), ms);
  } else {
    el.btnPlay.textContent = "▶";
    clearInterval(state.playTimer);
    state.playTimer = null;
  }
}

function wireEvents() {
  el.btnZoomIn.addEventListener("click", () => {
    const v = state.map.getView();
    v.animate({ zoom: v.getZoom() + 1, duration: 150 });
  });
  el.btnZoomOut.addEventListener("click", () => {
    const v = state.map.getView();
    v.animate({ zoom: v.getZoom() - 1, duration: 150 });
  });
  el.btnReset.addEventListener("click", () => fitExtent(true));
  el.btnGrid.addEventListener("click", () => {
    state.showGrid = !state.showGrid;
    state.graticuleLayer.setVisible(state.showGrid);
    el.btnGrid.classList.toggle("active", state.showGrid);
    el.btnGrid.setAttribute("aria-pressed", String(state.showGrid));
  });
  el.opacitySlider.addEventListener("input", (e) => {
    const val = parseFloat(e.target.value);
    const ds = getActiveDataset();
    if (!ds) return;
    const ls = state.layerState.get(ds.id);
    ls.opacity = val;
    for (const layer of ls.olLayers.values()) layer.setOpacity(val);
    renderLayersPanel();
  });
  el.btnClearFilter.addEventListener("click", () => {
    const ds = getActiveDataset();
    if (!ds) return;
    state.layerState.get(ds.id).filterClass = null;
    updateFilterUI();
    applyStyleToDataset(ds);
    renderLegend();
  });

  el.yearSlider.addEventListener("input", (e) => setActiveYear(parseInt(e.target.value, 10)));
  el.btnPrev.addEventListener("click", () => stepYear(-1));
  el.btnNext.addEventListener("click", () => stepYear(1));
  el.btnPlay.addEventListener("click", togglePlay);
  el.speedSelect.addEventListener("change", () => {
    if (state.playing) {
      togglePlay();
      togglePlay();
    }
  });

  el.chartSvg.addEventListener("pointermove", (e) => {
    const yr = yearFromChartEvent(el.chartSvg, e);
    if (yr === null) {
      el.chartTooltip.classList.add("hidden");
      if (state.hoverChartYear !== null) {
        state.hoverChartYear = null;
        renderChart();
      }
      return;
    }
    if (yr !== state.hoverChartYear) {
      state.hoverChartYear = yr;
      renderChart();
    }
    const ds = getActiveDataset();
    const avail = getAvailableYearsSet(ds);
    const rect = el.chartWrap.getBoundingClientRect();
    let html = `<div class="tt-head"><span class="tt-year">${yr}</span>`;
    if (!avail.has(yr)) {
      html += `<span>No data</span></div><div class="tt-desc">No record available for ${yr}.</div>`;
    } else if (state.selected && ds?.chartable) {
      const v = state.selected.valuesByDataset.get(ds.id)?.get(yr);
      if (ds.dataKind === "continuous") {
        const txt = v === null || v === undefined ? "—" : `${v.toFixed(ds.decimals ?? 1)}${ds.unit ? " " + ds.unit : ""}`;
        html += `<span>${txt}</span></div>`;
      } else {
        const cls = getActiveClassesById(ds).get(v ?? 0);
        html += `${v > 0 ? `<span class="swatch" style="background:${cls?.color || "#475569"}"></span>` : ""}<span>${v ?? "—"} — ${v === null ? "loading…" : cls?.label || "No Data"}</span></div>`;
        if (cls?.desc) {
          html += `<div class="tt-desc">${cls.desc.slice(0, 140)}${cls.desc.length > 140 ? "…" : ""}</div>`;
        }
      }
    } else {
      html += `<span>Click to view ${yr}</span></div>`;
    }
    el.chartTooltip.innerHTML = html;
    el.chartTooltip.classList.remove("hidden");
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const ttW = el.chartTooltip.offsetWidth || 200;
    el.chartTooltip.style.left = `${Math.min(rect.width - ttW - 6, Math.max(6, mx + 12))}px`;
    el.chartTooltip.style.top = `${Math.max(6, my - 10)}px`;
  });

  el.chartSvg.addEventListener("pointerleave", () => {
    el.chartTooltip.classList.add("hidden");
    if (state.hoverChartYear !== null) {
      state.hoverChartYear = null;
      renderChart();
    }
  });

  el.chartSvg.addEventListener("click", (e) => {
    const yr = yearFromChartEvent(el.chartSvg, e);
    if (yr !== null) setActiveYear(yr);
  });

  window.addEventListener("keydown", (e) => {
    if (e.target.matches("input, select, textarea")) return;
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      stepYear(-1);
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      stepYear(1);
    } else if (e.key === " ") {
      e.preventDefault();
      togglePlay();
    } else if (e.key === "r" || e.key === "R") {
      fitExtent(true);
    } else if (e.key === "+" || e.key === "=") {
      const v = state.map.getView();
      v.animate({ zoom: v.getZoom() + 1, duration: 120 });
    } else if (e.key === "-") {
      const v = state.map.getView();
      v.animate({ zoom: v.getZoom() - 1, duration: 120 });
    }
  });

  new ResizeObserver(() => {
    renderChart();
    if (state.map) state.map.updateSize();
  }).observe(el.chartWrap);
}

async function probeRange(url) {
  try {
    const resp = await fetch(url, { headers: { Range: "bytes=0-15" } });
    if (resp.status === 206) return { ok: true, status: 206 };
    return { ok: false, status: resp.status, reason: resp.statusText || `HTTP ${resp.status}` };
  } catch (err) {
    return { ok: false, status: 0, reason: err.message || "Network or CORS error" };
  }
}

async function init() {
  if (location.protocol === "file:") {
    showNotice(
      "<strong>Start the Python server:</strong> Run <code>above-viewer serve</code>, " +
        "then open <code>http://localhost:8080/</code>."
    );
    return;
  }

  try {
    const cfgResp = await fetch("config.json", { cache: "no-store" });
    if (cfgResp.ok) {
      const cfg = await cfgResp.json();
      if (typeof cfg.dataBaseUrl === "string") state.config.dataBaseUrl = cfg.dataBaseUrl.trim();
      if (typeof cfg.catalogUrl === "string" && cfg.catalogUrl.trim()) {
        state.config.catalogUrl = cfg.catalogUrl.trim();
      }
    }
  } catch {
    // Keep defaults
  }

  const params = new URLSearchParams(location.search);
  if (params.get("data")) state.config.dataBaseUrl = params.get("data").trim();
  if (params.get("catalog")) state.config.catalogUrl = params.get("catalog").trim();

  let catalog;
  try {
    const resp = await fetch(state.config.catalogUrl, { cache: "no-store" });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    catalog = await resp.json();
  } catch (err) {
    showNotice(
      `Could not load <code>${state.config.catalogUrl}</code> (${err.message}). ` +
        "Run <code>above-viewer catalog</code> to generate it."
    );
    return;
  }

  state.catalog = catalog;
  state.datasets = catalog.datasets || [];
  state.activeBasemap = catalog.defaultBasemap || catalog.basemaps?.[0]?.id || "streets";

  // Apply configurable app metadata
  const appMeta = catalog.app || {};
  if (appMeta.title) {
    document.title = appMeta.title;
    el.appTitle.textContent = appMeta.title;
  }
  if (appMeta.subtitle) {
    el.appSubtitle.textContent = appMeta.subtitle;
  }

  // Index datasets and initialize per-layer state
  for (const ds of state.datasets) {
    state.datasetsById.set(ds.id, ds);
    if (ds.dataKind === "categorical" && Array.isArray(ds.classes)) {
      const m = new Map();
      for (const c of ds.classes) m.set(c.id, c);
      state.classesByDataset.set(ds.id, m);
    }
    state.layerState.set(ds.id, {
      visible: ds.defaultVisible !== false,
      opacity: ds.defaultOpacity ?? 0.9,
      filterClass: null,
      olLayers: new Map(),
    });
  }

  const primary = state.datasets.find((d) => d.primary) || state.datasets[0] || null;
  state.activeDatasetId = primary ? primary.id : null;

  // Timeline extent derived from config defaultYearRange + all discovered item years
  const defaultRange = appMeta.defaultYearRange || [1984, 2014];
  const discoveredYears = [];
  for (const ds of state.datasets) {
    for (const item of ds.items || []) {
      if (typeof item.year === "number") discoveredYears.push(item.year);
    }
  }
  const yMin = Math.min(defaultRange[0], ...discoveredYears);
  const yMax = Math.max(defaultRange[1], ...discoveredYears);
  state.years = [];
  for (let y = yMin; y <= yMax; y++) state.years.push(y);

  el.yearSlider.min = String(yMin);
  el.yearSlider.max = String(yMax);
  el.stripAxis.innerHTML = computeAxisYears(state.years, 6).map((y) => `<span>${y}</span>`).join("");

  if (primary) {
    el.opacitySlider.value = String(state.layerState.get(primary.id).opacity);
  }

  initMap();
  renderBasemapSwitcher();
  wireEvents();
  renderLegend();

  const availPrimary = Array.from(getAvailableYearsSet(primary)).sort((a, b) => a - b);
  const startYear =
    appMeta.defaultYear && availPrimary.includes(appMeta.defaultYear)
      ? appMeta.defaultYear
      : availPrimary[0] ?? appMeta.defaultYear ?? yMin;

  setActiveYear(startYear);

  // Quick range-request sanity check on active raster dataset
  if (primary && primary.type === "cog") {
    const startItem = getItemForYear(primary, startYear);
    if (startItem) {
      const startUrl = resolveItemUrl(state.config, primary, startItem);
      const probe = await probeRange(startUrl);
      if (!probe.ok) {
        if (probe.status === 404) {
          showNotice(
            `Map data file not found at <code>${startUrl}</code> (HTTP 404). ` +
              "Run <code>above-viewer catalog</code> if files were moved."
          );
        } else if (probe.status === 200) {
          showNotice(
            `Server returned HTTP <code>200</code> instead of <code>206 Partial Content</code> for ` +
              `<code>${startUrl}</code>. Use <code>above-viewer serve</code> or enable Range requests.`
          );
        } else {
          showNotice(
            `Could not read <code>${startUrl}</code> (${probe.reason}). ` +
              "Check that the server is running and CORS allows <code>Range</code> requests."
          );
        }
      }
    }
  }
}

init();
