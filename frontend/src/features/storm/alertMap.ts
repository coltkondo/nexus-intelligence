import {
  Point,
  type GeoJSONSource,
  type Map as MapLibreMap,
} from "maplibre-gl";
import { boundsFromGeometry } from "./alerts";
import type { StormAlertFeatureCollection } from "./api";

const SOURCE = "storm-alert-areas";
const FILL = "storm-alert-fill";
const OUTLINE = "storm-alert-outline";
const SELECTED_FILL = "storm-alert-selected-fill";
const SELECTED_OUTLINE = "storm-alert-selected-outline";
const LABELS = "storm-alert-labels";

const severityColor = [
  "match",
  ["get", "severity"],
  "Extreme",
  "#ff7188",
  "Severe",
  "#f6a164",
  "Moderate",
  "#f3cf6d",
  "Minor",
  "#8bd3dd",
  "#9aa8b5",
] as const;

export function installStormAlerts(map: MapLibreMap) {
  if (map.getSource(SOURCE)) return;
  map.addSource(SOURCE, {
    type: "geojson",
    data: { type: "FeatureCollection", features: [] },
  });
  map.addLayer({
    id: FILL,
    type: "fill",
    source: SOURCE,
    paint: {
      "fill-color": severityColor as never,
      "fill-opacity": [
        "case",
        ["get", "expiring_soon"],
        0.16,
        ["==", ["get", "kind"], "warning"],
        0.11,
        ["==", ["get", "kind"], "watch"],
        0.07,
        0.05,
      ],
    },
  });
  map.addLayer({
    id: OUTLINE,
    type: "line",
    source: SOURCE,
    paint: {
      "line-color": severityColor as never,
      "line-width": ["case", ["get", "expiring_soon"], 1.8, 1.1],
      "line-opacity": 0.8,
    },
  });
  map.addLayer({
    id: SELECTED_FILL,
    type: "fill",
    source: SOURCE,
    filter: ["==", ["get", "id"], -1],
    paint: {
      "fill-color": "#ffffff",
      "fill-opacity": 0.07,
    },
  });
  map.addLayer({
    id: SELECTED_OUTLINE,
    type: "line",
    source: SOURCE,
    filter: ["==", ["get", "id"], -1],
    paint: {
      "line-color": "#ffffff",
      "line-width": 2.4,
      "line-opacity": 0.95,
    },
  });
  map.addLayer({
    id: LABELS,
    type: "symbol",
    source: SOURCE,
    layout: {
      visibility: "none",
      "text-field": ["get", "event"],
      "text-size": 10,
      "text-font": ["Noto Sans Regular"],
      "text-max-width": 14,
      "text-allow-overlap": false,
      "text-ignore-placement": false,
    },
    paint: {
      "text-color": "#f5e4c7",
      "text-halo-color": "#06131c",
      "text-halo-width": 1.3,
    },
  });
}

export function syncStormAlerts(
  map: MapLibreMap,
  data: StormAlertFeatureCollection | undefined,
  selectedId: number | null,
  visible: boolean,
  labels: boolean,
) {
  if (!map.getSource(SOURCE)) {
    if (!map.isStyleLoaded()) return;
    installStormAlerts(map);
  }
  const source = map.getSource(SOURCE) as GeoJSONSource | undefined;
  if (!source) return;
  source.setData(
    (data ?? {
      type: "FeatureCollection",
      features: [],
    }) as never,
  );
  const visibility = visible ? "visible" : "none";
  for (const layer of [FILL, OUTLINE, SELECTED_FILL, SELECTED_OUTLINE]) {
    if (map.getLayer(layer))
      map.setLayoutProperty(layer, "visibility", visibility);
  }
  if (map.getLayer(LABELS)) {
    map.setLayoutProperty(
      LABELS,
      "visibility",
      visible && labels ? "visible" : "none",
    );
  }
  const selected = selectedId ?? -1;
  for (const layer of [SELECTED_FILL, SELECTED_OUTLINE]) {
    if (map.getLayer(layer)) {
      map.setFilter(layer, ["==", ["get", "id"], selected] as never);
    }
  }
}

export function stormAlertHit(
  map: MapLibreMap,
  point: { x: number; y: number },
): number | null {
  if (!map.getLayer(FILL)) return null;
  const feature = map.queryRenderedFeatures(new Point(point.x, point.y), {
    layers: [SELECTED_FILL, FILL],
  })[0];
  const id = feature?.properties?.id;
  return typeof id === "number" && Number.isFinite(id) ? id : null;
}

export function alertZoomBounds(
  geometry: StormAlertFeatureCollection["features"][number]["geometry"] | null,
): [number, number, number, number] | null {
  return boundsFromGeometry(geometry);
}
