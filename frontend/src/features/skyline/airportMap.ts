import { Point as MapPoint } from "maplibre-gl";
import type {
  FilterSpecification,
  GeoJSONSource,
  Map as MapLibreMap,
} from "maplibre-gl";
import {
  airportFeatures,
  coverageCircle,
  runwayFeatures,
  type AirportCondition,
  type Runway,
} from "./airportData";

/** Airport intelligence overlays, kept separate from the aircraft layers. */
interface AirportLayers {
  airports: AirportCondition[];
  runways: Runway[];
  selected: string | null;
  selectedRunway: number | null;
  weatherMarkers: boolean;
  runwayGeometry: boolean;
  runwayLabels: boolean;
  nearbyCoverage: boolean;
  radiusNm: number;
}
const snapshots = new WeakMap<MapLibreMap, AirportLayers>();
const empty = { type: "FeatureCollection" as const, features: [] };

export function installAirportLayers(map: MapLibreMap) {
  if (!map.getLayer("nexus-grid")) return;
  for (const id of [
    "airport-intel-points",
    "airport-intel-runways",
    "airport-intel-thresholds",
    "airport-intel-labels",
    "airport-intel-selection",
    "airport-intel-coverage",
  ])
    if (!map.getSource(id)) map.addSource(id, { type: "geojson", data: empty });
  if (map.getLayer("airport-intel-points")) return;
  // A style reload removes the layers and sources. Drop the memoized state so
  // the next sync repopulates the recreated sources instead of seeing no diff.
  snapshots.delete(map);
  map.addLayer({
    id: "airport-intel-runways",
    source: "airport-intel-runways",
    type: "line",
    minzoom: 8,
    layout: { "line-cap": "butt" },
    paint: {
      "line-color": ["case", ["get", "closed"], "#5d6b7a", "#c9d6e2"],
      "line-opacity": ["case", ["get", "closed"], 0.6, 0.95],
      "line-width": [
        "case",
        ["get", "centerline"],
        1.6,
        ["min", 12, ["max", 2.5, ["/", ["get", "width_m"], 8]]],
      ],
    },
  });
  map.addLayer({
    id: "airport-intel-coverage",
    source: "airport-intel-coverage",
    type: "line",
    paint: {
      "line-color": "#83d7e4",
      "line-width": 1.2,
      "line-dasharray": [3, 3],
      "line-opacity": 0.55,
    },
  });
  map.addLayer({
    id: "airport-intel-thresholds",
    source: "airport-intel-thresholds",
    type: "circle",
    minzoom: 11,
    paint: {
      "circle-radius": 2.4,
      "circle-color": ["case", ["get", "displaced"], "#f4bd72", "#c9d6e2"],
      "circle-stroke-color": "#090f17",
      "circle-stroke-width": 1,
    },
  });
  map.addLayer({
    id: "airport-intel-selection",
    source: "airport-intel-selection",
    type: "circle",
    paint: {
      "circle-radius": 18,
      "circle-color": "transparent",
      "circle-stroke-color": "#83d7e4",
      "circle-stroke-width": 2,
    },
  });
  map.addLayer({
    id: "airport-intel-points",
    source: "airport-intel-points",
    type: "circle",
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 3, 5, 8, 7, 12, 9],
      "circle-color": ["get", "color"],
      "circle-stroke-color": "#090f17",
      "circle-stroke-width": 2,
      "circle-opacity": [
        "case",
        ["==", ["get", "freshness"], "unknown"],
        0.6,
        ["==", ["get", "freshness"], "stale"],
        0.55,
        1,
      ],
    },
  });
  map.addLayer({
    id: "airport-intel-labels",
    source: "airport-intel-points",
    type: "symbol",
    minzoom: 5,
    layout: {
      "text-field": [
        "concat",
        ["get", "icao"],
        " ",
        ["coalesce", ["get", "category"], "—"],
        [
          "case",
          ["has", "nearby"],
          ["concat", " · ", ["to-string", ["get", "nearby"]], " ac"],
          "",
        ],
      ],
      "text-font": ["Noto Sans Regular"],
      "text-size": 10,
      "text-offset": [0, 1.4],
      "text-allow-overlap": false,
    },
    paint: {
      "text-color": "#e9f1f7",
      "text-halo-color": "#090f17",
      "text-halo-width": 2,
    },
  });
  map.addLayer({
    id: "airport-intel-runway-labels",
    source: "airport-intel-labels",
    type: "symbol",
    minzoom: 11,
    layout: {
      "text-field": ["get", "designation"],
      "text-font": ["Noto Sans Regular"],
      "text-size": 10,
      "text-rotate": 0,
    },
    paint: {
      "text-color": ["case", ["get", "closed"], "#8d9aa8", "#f4bd72"],
      "text-halo-color": "#090f17",
      "text-halo-width": 2,
    },
  });
}

export function syncAirportLayers(
  map: MapLibreMap,
  next: Partial<AirportLayers>,
) {
  if (!map.getLayer("nexus-grid")) return;
  installAirportLayers(map);
  const previous = snapshots.get(map) ?? {
    airports: [],
    runways: [],
    selected: null,
    selectedRunway: null,
    weatherMarkers: true,
    runwayGeometry: true,
    runwayLabels: true,
    nearbyCoverage: true,
    radiusNm: 10,
  };
  const state: AirportLayers = { ...previous, ...next };
  const changed = (key: keyof AirportLayers) => previous[key] !== state[key];
  if (
    changed("airports") ||
    changed("selected") ||
    changed("weatherMarkers") ||
    changed("nearbyCoverage") ||
    changed("radiusNm") ||
    !snapshots.has(map)
  ) {
    const features = airportFeatures(state.airports);
    map
      .getSource<GeoJSONSource>("airport-intel-points")
      ?.setData(state.weatherMarkers ? features : empty);
    const selected = state.airports.find(
      (airport) => airport.icao === state.selected,
    );
    map.getSource<GeoJSONSource>("airport-intel-selection")?.setData({
      type: "FeatureCollection",
      features: selected
        ? [
            {
              type: "Feature",
              properties: {},
              geometry: {
                type: "Point",
                coordinates: [selected.longitude, selected.latitude],
              },
            },
          ]
        : [],
    });
    map
      .getSource<GeoJSONSource>("airport-intel-coverage")
      ?.setData(
        selected && state.nearbyCoverage
          ? coverageCircle(
              selected.latitude,
              selected.longitude,
              state.radiusNm,
            )
          : empty,
      );
  }
  if (changed("runways") || changed("runwayGeometry") || !snapshots.has(map)) {
    const { lines, thresholds, labels } = runwayFeatures(state.runways);
    const visible = state.runwayGeometry && !!state.selected;
    map
      .getSource<GeoJSONSource>("airport-intel-runways")
      ?.setData({ type: "FeatureCollection", features: visible ? lines : [] });
    map.getSource<GeoJSONSource>("airport-intel-thresholds")?.setData({
      type: "FeatureCollection",
      features: visible ? thresholds : [],
    });
    map
      .getSource<GeoJSONSource>("airport-intel-labels")
      ?.setData({ type: "FeatureCollection", features: visible ? labels : [] });
  }
  const runwayFilter: FilterSpecification | null = state.selectedRunway
    ? ["==", ["get", "runway_id"], state.selectedRunway]
    : null;
  for (const id of [
    "airport-intel-runways",
    "airport-intel-thresholds",
    "airport-intel-runway-labels",
  ])
    if (map.getLayer(id)) map.setFilter(id, runwayFilter);
  snapshots.set(map, state);
  for (const id of ["airport-intel-points", "airport-intel-labels"])
    if (map.getLayer(id))
      map.setLayoutProperty(
        id,
        "visibility",
        state.weatherMarkers ? "visible" : "none",
      );
  if (map.getLayer("airport-intel-selection"))
    map.setLayoutProperty(
      "airport-intel-selection",
      "visibility",
      state.selected ? "visible" : "none",
    );
  if (map.getLayer("airport-intel-thresholds"))
    map.setLayoutProperty(
      "airport-intel-thresholds",
      "visibility",
      state.runwayGeometry && state.selected ? "visible" : "none",
    );
  if (map.getLayer("airport-intel-runway-labels"))
    map.setLayoutProperty(
      "airport-intel-runway-labels",
      "visibility",
      state.runwayLabels && state.runwayGeometry && state.selected
        ? "visible"
        : "none",
    );
  if (map.getLayer("airport-intel-runways"))
    map.setLayoutProperty(
      "airport-intel-runways",
      "visibility",
      state.runwayGeometry ? "visible" : "none",
    );
  if (map.getLayer("airport-intel-coverage"))
    map.setLayoutProperty(
      "airport-intel-coverage",
      "visibility",
      state.nearbyCoverage && state.selected ? "visible" : "none",
    );
}

export function airportHit(
  map: MapLibreMap,
  point: { x: number; y: number },
): { icao: string } | null {
  if (!map.getLayer("airport-intel-points")) return null;
  const hit = map.queryRenderedFeatures(new MapPoint(point.x, point.y), {
    layers: ["airport-intel-points"],
  })[0];
  const icao = hit?.properties?.icao;
  return typeof icao === "string" ? { icao } : null;
}
