import type {
  ExpressionSpecification,
  GeoJSONSource,
  GeoJSONSourceSpecification,
  Map as MapLibreMap,
} from "maplibre-gl";
import type { EarthquakeItem } from "./api";

const sourceId = "nexus-earthquakes";
const markerId = "nexus-earthquake-marker";
const clusterId = "nexus-earthquake-cluster";
const countId = "nexus-earthquake-count";
export const earthquakeColors = {
  below_2: "#f4db9c",
  "2_to_4": "#efb769",
  "4_to_6": "#ed9b53",
  "6_and_above": "#f16d3b",
  unknown: "#a8a2af",
};
const magnitude: ExpressionSpecification = [
  "number",
  ["get", "magnitude"],
  -20,
];

function geometry(items: EarthquakeItem[]): GeoJSONSourceSpecification["data"] {
  return {
    type: "FeatureCollection",
    features: items.map((item) => ({
      type: "Feature",
      id: item.eventId,
      geometry: { type: "Point", coordinates: item.coordinates },
      properties: {
        eventId: item.eventId,
        ...(item.magnitude === null ? {} : { magnitude: item.magnitude }),
      },
    })),
  };
}

export function installEarthquakes(map: MapLibreMap) {
  if (map.getSource(sourceId)) return;
  map.addSource(sourceId, {
    type: "geojson",
    data: geometry([]),
    cluster: true,
    clusterMaxZoom: 5,
    clusterRadius: 36,
  });
  map.addLayer({
    id: clusterId,
    source: sourceId,
    type: "circle",
    filter: ["has", "point_count"],
    paint: {
      "circle-radius": ["step", ["get", "point_count"], 12, 10, 16, 50, 22],
      "circle-color": "#8a562b",
      "circle-stroke-color": "#f4bd72",
      "circle-stroke-width": 1.5,
    },
  });
  if (map.getGlyphs())
    map.addLayer({
      id: countId,
      source: sourceId,
      type: "symbol",
      filter: ["has", "point_count"],
      layout: {
        "text-field": ["get", "point_count_abbreviated"],
        "text-size": 11,
        "text-font": ["Noto Sans Regular"],
      },
      paint: { "text-color": "#fff2d9" },
    });
  map.addLayer({
    id: markerId,
    source: sourceId,
    type: "circle",
    filter: ["!", ["has", "point_count"]],
    paint: {
      "circle-radius": [
        "case",
        ["has", "magnitude"],
        ["max", 4, ["min", 17, ["+", 5, ["*", 1.8, magnitude]]]],
        4,
      ],
      "circle-color": [
        "case",
        ["has", "magnitude"],
        [
          "step",
          magnitude,
          earthquakeColors.below_2,
          2,
          earthquakeColors["2_to_4"],
          4,
          earthquakeColors["4_to_6"],
          6,
          earthquakeColors["6_and_above"],
        ],
        earthquakeColors.unknown,
      ],
      "circle-stroke-color": "#382823",
      "circle-stroke-width": 1.2,
      "circle-opacity": 0.91,
    },
  });
}

export function setEarthquakeMarkers(
  map: MapLibreMap,
  items: EarthquakeItem[],
) {
  map.getSource<GeoJSONSource>(sourceId)?.setData(geometry(items));
}

export function setEarthquakeVisibility(map: MapLibreMap, visible: boolean) {
  for (const id of [markerId, clusterId, countId]) {
    if (map.getLayer(id))
      map.setLayoutProperty(id, "visibility", visible ? "visible" : "none");
  }
}

export function earthquakeHit(map: MapLibreMap, x: number, y: number) {
  if (!map.getLayer(markerId)) return undefined;
  return map.queryRenderedFeatures(
    [
      [x - 7, y - 7],
      [x + 7, y + 7],
    ],
    { layers: [markerId, clusterId] },
  )[0];
}

export async function expandEarthquakeCluster(
  map: MapLibreMap,
  cluster: number,
  point: [number, number],
  duration: number,
) {
  const source = map.getSource<GeoJSONSource>(sourceId);
  if (!source) return;
  try {
    const zoom = await source.getClusterExpansionZoom(cluster);
    if (map.getSource(sourceId) === source)
      map.easeTo({ center: point, zoom, duration });
  } catch {
    // A refresh can replace a cluster between selection and expansion.
  }
}
