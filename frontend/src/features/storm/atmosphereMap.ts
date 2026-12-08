import type {
  GeoJSONSource,
  ImageSource,
  Map as MapLibreMap,
  RasterTileSource,
} from "maplibre-gl";
import {
  bilinearSample,
  nearestTimeIndex,
  pressureContours,
  satelliteProductId,
  windVectors,
  type AtmosphereField,
  type AtmosphereLayer,
  type AtmosphereLayersResponse,
  type SatelliteId,
  type SatelliteResponse,
} from "./atmosphere";

const SAT_SOURCE = "storm-atmo-satellite";
const SAT_LAYER = "storm-atmo-satellite";
const WIND_SOURCE = "storm-atmo-wind";
const WIND_LAYER = "storm-atmo-wind";
const WIND_TIP_SOURCE = "storm-atmo-wind-tips";
const WIND_TIP_LAYER = "storm-atmo-wind-tips";
const CONTOUR_PREFIX = "storm-atmo-contour-";
const SCALAR_PREFIX = "storm-atmo-field-";
const BOUNDS_GRID = "nexus-grid";

const scalarLayerIds = new Set([
  "temperature",
  "pressure_msl",
  "surface_pressure",
  "precipitation",
  "cloud_cover",
  "humidity",
  "wind_gusts",
]);

const imageCache = new Map<string, { url: string; key: string }>();
let satelliteTemplate: string | null = null;
let satelliteMaxZoom: number | null = null;

function scalarLayerId(id: string) {
  return `${SCALAR_PREFIX}${id}`;
}

function contourLayerId(variable: string) {
  return `${CONTOUR_PREFIX}${variable}`;
}

function beforeAtmosphere(map: MapLibreMap) {
  if (map.getLayer("storm-radar-layer-a")) return "storm-radar-layer-a";
  if (map.getLayer(BOUNDS_GRID)) return BOUNDS_GRID;
  return undefined;
}

function orderAtmosphere(map: MapLibreMap) {
  const ids = [
    SAT_LAYER,
    ...[...scalarLayerIds].map(scalarLayerId),
    contourLayerId("pressure_msl"),
    `${contourLayerId("pressure_msl")}-labels`,
    contourLayerId("surface_pressure"),
    `${contourLayerId("surface_pressure")}-labels`,
    WIND_LAYER,
    WIND_TIP_LAYER,
  ];
  const before = beforeAtmosphere(map);
  for (const id of ids) {
    if (!map.getLayer(id)) continue;
    try {
      map.moveLayer(id, before);
    } catch {
      // A style transition can invalidate the insertion point; the next sync fixes it.
    }
  }
}

function removeLayerAndSource(map: MapLibreMap, layer: string, source: string) {
  if (map.getLayer(layer)) map.removeLayer(layer);
  if (!map.getSource(source)) return;
  try {
    map.removeSource(source);
  } catch {
    // A source still referenced by a pending render is removed on the next sync.
  }
}

function colorFromStops(
  stops: { value: number; color: string }[],
  value: number,
): [number, number, number, number] {
  if (!stops.length) return [120, 160, 190, 255];
  if (value <= stops[0].value) return hexToRgba(stops[0].color);
  if (value >= stops[stops.length - 1].value)
    return hexToRgba(stops[stops.length - 1].color);
  for (let index = 1; index < stops.length; index += 1) {
    if (value > stops[index].value) continue;
    const lower = stops[index - 1];
    const upper = stops[index];
    const fraction = (value - lower.value) / (upper.value - lower.value);
    const a = hexToRgba(lower.color);
    const b = hexToRgba(upper.color);
    return [
      Math.round(a[0] + (b[0] - a[0]) * fraction),
      Math.round(a[1] + (b[1] - a[1]) * fraction),
      Math.round(a[2] + (b[2] - a[2]) * fraction),
      255,
    ];
  }
  return [120, 160, 190, 255];
}

function hexToRgba(value: string): [number, number, number, number] {
  const normalized = value.replace("#", "");
  if (normalized.length !== 6) return [120, 160, 190, 255];
  return [
    Number.parseInt(normalized.slice(0, 2), 16),
    Number.parseInt(normalized.slice(2, 4), 16),
    Number.parseInt(normalized.slice(4, 6), 16),
    255,
  ];
}

function renderFieldImage(
  field: AtmosphereField,
  layer: AtmosphereLayer,
  timeIndex: number,
) {
  const variable = layer.variable;
  if (!variable || !layer.legend) return null;
  const canvas = document.createElement("canvas");
  const size = 512;
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  if (!context) return null;
  const pixels = context.createImageData(size, size);
  const values = field.samples.map(
    (sample) => sample.values[variable]?.[timeIndex] ?? null,
  );
  const stops = layer.legend.stops.map((stop) => ({
    value: stop.value,
    color: stop.color,
  }));
  for (let py = 0; py < size; py += 1) {
    const y = (py / (size - 1)) * (field.ny - 1);
    for (let px = 0; px < size; px += 1) {
      const x = (px / (size - 1)) * (field.nx - 1);
      const value = bilinearSample(values, field.nx, field.ny, x, y);
      const offset = (py * size + px) * 4;
      if (value === null) {
        pixels.data[offset + 3] = 0;
        continue;
      }
      const rgba = colorFromStops(stops, value);
      pixels.data[offset] = rgba[0];
      pixels.data[offset + 1] = rgba[1];
      pixels.data[offset + 2] = rgba[2];
      pixels.data[offset + 3] = rgba[3];
    }
  }
  context.putImageData(pixels, 0, 0);
  return canvas.toDataURL("image/png");
}

function fieldImage(
  field: AtmosphereField,
  layer: AtmosphereLayer,
  timeIndex: number,
) {
  const key = `${field.fetched_at}/${layer.id}/${timeIndex}/${field.state}`;
  const cached = imageCache.get(layer.id);
  if (cached?.key === key) return cached.url;
  const url = renderFieldImage(field, layer, timeIndex);
  if (!url) return null;
  imageCache.set(layer.id, { key, url });
  return url;
}

function syncSatellite(
  map: MapLibreMap,
  satellite: SatelliteResponse | undefined,
  active: SatelliteId | null,
  time: string | null,
  opacity: number,
) {
  const product = satellite?.products.find((item) => item.id === active);
  if (!product || product.state === "unavailable" || !product.frames.length) {
    removeLayerAndSource(map, SAT_LAYER, SAT_SOURCE);
    satelliteMaxZoom = null;
    return;
  }
  const frameIndex = nearestTimeIndex(product.frames, time);
  const frame = product.frames[frameIndex];
  if (!frame) {
    removeLayerAndSource(map, SAT_LAYER, SAT_SOURCE);
    return;
  }
  const template = `/api/storm/atmosphere/satellite/tiles/${product.id}/${frame}/{z}/{x}/{y}.png`;
  const source = map.getSource(SAT_SOURCE) as RasterTileSource | undefined;
  if (!source || satelliteMaxZoom !== product.max_zoom) {
    if (source) removeLayerAndSource(map, SAT_LAYER, SAT_SOURCE);
    map.addSource(SAT_SOURCE, {
      type: "raster",
      tiles: [template],
      tileSize: 256,
      minzoom: 0,
      maxzoom: product.max_zoom,
      attribution: product.attribution,
    });
    map.addLayer({
      id: SAT_LAYER,
      type: "raster",
      source: SAT_SOURCE,
      paint: { "raster-opacity": opacity, "raster-fade-duration": 0 },
    });
    satelliteTemplate = template;
    satelliteMaxZoom = product.max_zoom;
  } else {
    if (satelliteTemplate !== template) {
      source.setTiles([template]);
      satelliteTemplate = template;
    }
    map.setPaintProperty(SAT_LAYER, "raster-opacity", opacity);
  }
}

function syncScalar(
  map: MapLibreMap,
  field: AtmosphereField | undefined,
  layers: AtmosphereLayer[],
  enabled: string[],
  opacity: Record<string, number>,
  timeIndex: number,
) {
  for (const layer of layers) {
    if (!scalarLayerIds.has(layer.id)) continue;
    const id = scalarLayerId(layer.id);
    if (!field || !enabled.includes(layer.id)) {
      removeLayerAndSource(map, id, id);
      continue;
    }
    const url = fieldImage(field, layer, timeIndex);
    if (!url) {
      removeLayerAndSource(map, id, id);
      continue;
    }
    const coordinates: [
      [number, number],
      [number, number],
      [number, number],
      [number, number],
    ] = [
      [field.bbox[0], field.bbox[3]],
      [field.bbox[2], field.bbox[3]],
      [field.bbox[2], field.bbox[1]],
      [field.bbox[0], field.bbox[1]],
    ];
    const value = opacity[layer.id] ?? layer.default_opacity;
    const source = map.getSource(id) as ImageSource | undefined;
    if (!source) {
      map.addSource(id, { type: "image", url, coordinates });
      map.addLayer({
        id,
        type: "raster",
        source: id,
        paint: { "raster-opacity": value, "raster-fade-duration": 0 },
      });
    } else {
      source.updateImage({ url, coordinates });
      map.setPaintProperty(id, "raster-opacity", value);
    }
  }
}

function windColorExpression() {
  return [
    "interpolate",
    ["linear"],
    ["get", "speed"],
    0,
    "#6f8ca8",
    3,
    "#4fb6c9",
    7,
    "#6dd47e",
    12,
    "#f2cf5b",
    18,
    "#ef8b48",
    25,
    "#d94b56",
  ];
}

function syncWind(
  map: MapLibreMap,
  field: AtmosphereField | undefined,
  active: boolean,
  opacity: number,
  timeIndex: number,
) {
  if (!field || !active) {
    removeLayerAndSource(map, WIND_LAYER, WIND_SOURCE);
    removeLayerAndSource(map, WIND_TIP_LAYER, WIND_TIP_SOURCE);
    return;
  }
  const vectors = windVectors(field, timeIndex);
  const data = { type: "FeatureCollection" as const, features: vectors };
  const tips = {
    type: "FeatureCollection" as const,
    features: vectors.map((vector) => ({
      type: "Feature" as const,
      geometry: {
        type: "Point" as const,
        coordinates: vector.geometry.coordinates[1],
      },
      properties: { speed: vector.properties.speed },
    })),
  };
  const source = map.getSource(WIND_SOURCE) as GeoJSONSource | undefined;
  if (!source) {
    map.addSource(WIND_SOURCE, { type: "geojson", data });
    map.addLayer({
      id: WIND_LAYER,
      type: "line",
      source: WIND_SOURCE,
      layout: { "line-cap": "round" },
      paint: {
        "line-color": windColorExpression() as never,
        "line-width": 1.5,
        "line-opacity": opacity,
      },
    });
  } else {
    source.setData(data);
    map.setPaintProperty(WIND_LAYER, "line-opacity", opacity);
  }
  const tipSource = map.getSource(WIND_TIP_SOURCE) as GeoJSONSource | undefined;
  if (!tipSource) {
    map.addSource(WIND_TIP_SOURCE, { type: "geojson", data: tips });
    map.addLayer({
      id: WIND_TIP_LAYER,
      type: "circle",
      source: WIND_TIP_SOURCE,
      paint: {
        "circle-radius": 2.2,
        "circle-color": windColorExpression() as never,
        "circle-opacity": opacity,
      },
    });
  } else {
    tipSource.setData(tips);
    map.setPaintProperty(WIND_TIP_LAYER, "circle-opacity", opacity);
  }
}

function syncContours(
  map: MapLibreMap,
  field: AtmosphereField | undefined,
  enabled: string[],
  timeIndex: number,
) {
  // Surface pressure follows terrain, so isobars on it would be dominated by
  // elevation rather than weather. Only MSL pressure gets contours.
  const surfaceContours = contourLayerId("surface_pressure");
  removeLayerAndSource(map, `${surfaceContours}-labels`, surfaceContours);
  removeLayerAndSource(map, surfaceContours, surfaceContours);
  for (const variable of ["pressure_msl"] as const) {
    const id = contourLayerId(variable);
    if (!field || !enabled.includes(variable)) {
      removeLayerAndSource(map, `${id}-labels`, id);
      removeLayerAndSource(map, id, id);
      continue;
    }
    const data = {
      type: "FeatureCollection" as const,
      features: pressureContours(field, timeIndex, variable),
    };
    const source = map.getSource(id) as GeoJSONSource | undefined;
    if (!source) {
      map.addSource(id, { type: "geojson", data });
      map.addLayer({
        id,
        type: "line",
        source: id,
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": "#e6edf0",
          "line-width": 1.15,
          "line-opacity": 0.72,
        },
      });
      map.addLayer({
        id: `${id}-labels`,
        type: "symbol",
        source: id,
        layout: {
          "symbol-placement": "line",
          "text-field": ["to-string", ["get", "value"]],
          "text-size": 10,
          "text-offset": [0, -0.6],
          "text-allow-overlap": false,
        },
        paint: {
          "text-color": "#e6edf0",
          "text-halo-color": "rgba(3, 9, 14, 0.8)",
          "text-halo-width": 1.2,
        },
      });
    } else {
      source.setData(data);
    }
  }
}

export function installStormAtmosphere(map: MapLibreMap) {
  imageCache.clear();
  satelliteTemplate = null;
  satelliteMaxZoom = null;
  map.getContainer().dataset.atmosphereLayers = "";
  for (const id of [...scalarLayerIds]) {
    removeLayerAndSource(map, scalarLayerId(id), scalarLayerId(id));
  }
  for (const variable of ["pressure_msl", "surface_pressure"]) {
    removeLayerAndSource(
      map,
      contourLayerId(variable),
      contourLayerId(variable),
    );
    removeLayerAndSource(
      map,
      `${contourLayerId(variable)}-labels`,
      contourLayerId(variable),
    );
  }
  removeLayerAndSource(map, WIND_LAYER, WIND_SOURCE);
  removeLayerAndSource(map, WIND_TIP_LAYER, WIND_TIP_SOURCE);
  removeLayerAndSource(map, SAT_LAYER, SAT_SOURCE);
}

export interface AtmosphereMapData {
  layers: AtmosphereLayersResponse | undefined;
  field: AtmosphereField | undefined;
  satellite: SatelliteResponse | undefined;
  enabled: string[];
  opacity: Record<string, number>;
  selectedTime: string | null;
  satelliteTime: string | null;
  active: boolean;
}

export function syncStormAtmosphere(map: MapLibreMap, data: AtmosphereMapData) {
  if (!map.getStyle()) return;
  if (!data.active) {
    installStormAtmosphere(map);
    return;
  }
  const registry = data.layers?.items ?? [];
  const timeIndex = data.field
    ? nearestTimeIndex(data.field.valid_times, data.selectedTime)
    : 0;
  const activeSatellite = registry.find(
    (layer) => layer.kind === "raster" && data.enabled.includes(layer.id),
  );
  syncSatellite(
    map,
    data.satellite,
    satelliteProductId(activeSatellite?.id),
    data.satelliteTime,
    data.opacity[activeSatellite?.id ?? ""] ?? 0.8,
  );
  syncScalar(map, data.field, registry, data.enabled, data.opacity, timeIndex);
  syncContours(map, data.field, data.enabled, timeIndex);
  syncWind(
    map,
    data.field,
    data.enabled.includes("wind"),
    data.opacity.wind ?? 0.9,
    timeIndex,
  );
  orderAtmosphere(map);
  map.getContainer().dataset.atmosphereLayers = [
    SAT_LAYER,
    ...[...scalarLayerIds].map(scalarLayerId),
    contourLayerId("pressure_msl"),
    contourLayerId("surface_pressure"),
    WIND_LAYER,
    WIND_TIP_LAYER,
  ]
    .filter((id) => map.getLayer(id))
    .join(" ");
}

export function isStormAtmosphereSource(sourceId: string | undefined) {
  return Boolean(sourceId?.startsWith("storm-atmo-"));
}
