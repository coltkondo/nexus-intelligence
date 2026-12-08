import {
  Point,
  type GeoJSONSource,
  type Map as MapLibreMap,
} from "maplibre-gl";
import type { StormStation } from "./api";

const SOURCE = "storm-stations";
const CLUSTERS = "storm-station-clusters";
const COUNTS = "storm-station-cluster-count";
const POINTS = "storm-stations-layer";
const SELECTED = "storm-station-selected";

export type StationHit =
  { kind: "station"; identifier: string } | { kind: "cluster" } | null;

export function installStormStations(map: MapLibreMap) {
  if (map.getSource(SOURCE)) return;
  map.addSource(SOURCE, {
    type: "geojson",
    data: { type: "FeatureCollection", features: [] },
    cluster: true,
    clusterRadius: 42,
    clusterMaxZoom: 8,
  });
  map.addLayer({
    id: CLUSTERS,
    type: "circle",
    source: SOURCE,
    filter: ["has", "point_count"],
    paint: {
      "circle-radius": ["step", ["get", "point_count"], 12, 5, 16, 15, 20],
      "circle-color": "#12303f",
      "circle-stroke-color": "#7fe0c3",
      "circle-stroke-width": 1.4,
      "circle-opacity": 0.9,
    },
  });
  map.addLayer({
    id: COUNTS,
    type: "symbol",
    source: SOURCE,
    filter: ["has", "point_count"],
    layout: {
      "text-field": ["get", "point_count_abbreviated"],
      "text-size": 10,
      "text-font": ["Noto Sans Regular"],
    },
    paint: { "text-color": "#cbeef0" },
  });
  map.addLayer({
    id: POINTS,
    type: "circle",
    source: SOURCE,
    filter: ["!", ["has", "point_count"]],
    paint: {
      "circle-radius": [
        "case",
        ["get", "selected"],
        6.5,
        ["get", "incomplete"],
        4,
        5,
      ],
      "circle-color": [
        "case",
        ["get", "stale"],
        "#f5b942",
        ["get", "incomplete"],
        "#8798a6",
        "#7fe0c3",
      ],
      "circle-stroke-color": "#06131c",
      "circle-stroke-width": 1.4,
      "circle-opacity": 0.95,
    },
  });
  map.addLayer({
    id: SELECTED,
    type: "circle",
    source: SOURCE,
    filter: [
      "all",
      ["!", ["has", "point_count"]],
      ["==", ["get", "selected"], true],
    ],
    paint: {
      "circle-radius": 10,
      "circle-color": "rgba(0,0,0,0)",
      "circle-stroke-color": "#f6c177",
      "circle-stroke-width": 2,
    },
  });
}

export function syncStormStations(
  map: MapLibreMap,
  stations: StormStation[],
  selected: string | null,
) {
  if (!map.getSource(SOURCE)) {
    if (!map.isStyleLoaded()) return;
    installStormStations(map);
  }
  const source = map.getSource(SOURCE) as GeoJSONSource | undefined;
  if (!source) return;
  source.setData({
    type: "FeatureCollection",
    features: stations.map((station) => ({
      type: "Feature" as const,
      properties: {
        identifier: station.station_identifier,
        name: station.name,
        selected: station.station_identifier === selected,
        stale: Boolean(station.stale),
        incomplete: Boolean(station.incomplete),
        temperature:
          typeof station.latest_observation?.temperature_c === "number"
            ? station.latest_observation.temperature_c
            : null,
      },
      geometry: {
        type: "Point" as const,
        coordinates: [station.longitude, station.latitude],
      },
    })),
  });
}

export function stormStationHit(
  map: MapLibreMap,
  point: { x: number; y: number },
  expand = true,
): StationHit {
  if (!map.getLayer(POINTS)) return null;
  const feature = map.queryRenderedFeatures(new Point(point.x, point.y), {
    layers: [CLUSTERS, POINTS, SELECTED],
  })[0];
  if (!feature) return null;
  if (feature.properties?.cluster_id !== undefined) {
    const source = map.getSource(SOURCE) as GeoJSONSource | undefined;
    const coordinates =
      feature.geometry.type === "Point"
        ? (feature.geometry.coordinates as [number, number])
        : map.getCenter();
    if (source && expand) {
      void source
        .getClusterExpansionZoom(feature.properties.cluster_id)
        .then((zoom) =>
          map.easeTo({ center: coordinates, zoom, duration: 450 }),
        )
        .catch(() => {});
    }
    return { kind: "cluster" };
  }
  const identifier = feature.properties?.identifier;
  return typeof identifier === "string"
    ? { kind: "station", identifier }
    : null;
}

export function isStormStationSource(sourceId: string | undefined): boolean {
  return sourceId === SOURCE;
}
