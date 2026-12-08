import type { GeoJSONSource, Map as MapLibreMap } from "maplibre-gl";
import {
  altitudeColor,
  airports,
  trailSegments,
  type Position,
  type Region,
} from "./api";
interface Snapshot {
  source: GeoJSONSource | undefined;
  positions: Position[];
  regions: Region[];
  trail: Position[];
  airports: boolean;
  colored: boolean;
  trails: boolean;
}
const snapshots = new WeakMap<MapLibreMap, Snapshot>();
const empty = { type: "FeatureCollection" as const, features: [] };
export function syncAircraft(
  map: MapLibreMap,
  positions: Position[],
  regions: Region[],
  trail: Position[],
  preferences: {
    selected: string | null;
    labels: boolean;
    airports: boolean;
    colored: boolean;
    trails: boolean;
    motionManaged?: boolean;
  },
) {
  if (!map.getLayer("nexus-grid")) return;
  for (const color of ["#f4bd72", "#a0b0c1", "#83d7e4", "#80b8f2", "#c6a2ec"]) {
    if (map.hasImage("skyline-plane-" + color)) continue;
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 40;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = color;
    ctx.beginPath();
    for (const [i, [x, y]] of [
      [20, 2],
      [23, 16],
      [36, 25],
      [36, 29],
      [23, 25],
      [23, 33],
      [28, 36],
      [28, 38],
      [20, 36],
      [12, 38],
      [12, 36],
      [17, 33],
      [17, 25],
      [4, 29],
      [4, 25],
      [17, 16],
    ].entries()) {
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.closePath();
    ctx.fill();
    map.addImage("skyline-plane-" + color, ctx.getImageData(0, 0, 40, 40));
  }
  for (const id of [
    "skyline-aircraft",
    "skyline-trail",
    "skyline-airports",
    "skyline-regions",
    "skyline-selection",
    "skyline-confirmed",
    "skyline-estimate-segments",
  ])
    if (!map.getSource(id))
      map.addSource(id, {
        type: "geojson",
        data: empty,
        ...(id === "skyline-aircraft"
          ? {
              attribution:
                'Aircraft data from <a href="https://www.adsb.lol/">adsb.lol</a> · <a href="https://opendatacommons.org/licenses/odbl/1-0/">ODbL 1.0</a>',
            }
          : {}),
        ...(id === "skyline-aircraft"
          ? { cluster: true, clusterMaxZoom: 6, clusterRadius: 35 }
          : {}),
      });
  if (!map.getLayer("skyline-clusters")) {
    map.addLayer({
      id: "skyline-estimate-segments",
      source: "skyline-estimate-segments",
      type: "line",
      paint: {
        "line-color": "#f4bd72",
        "line-width": 1.5,
        "line-dasharray": [2, 3],
      },
    });
    map.addLayer({
      id: "skyline-confirmed",
      source: "skyline-confirmed",
      type: "circle",
      paint: {
        "circle-color": "transparent",
        "circle-radius": 4,
        "circle-stroke-color": "#f4bd72",
        "circle-stroke-width": 1.5,
      },
    });
    map.addLayer({
      id: "skyline-estimated-halo",
      source: "skyline-aircraft",
      type: "circle",
      filter: ["==", ["get", "positionState"], "estimated"],
      paint: {
        "circle-color": "transparent",
        "circle-radius": 15,
        "circle-stroke-color": "#f4bd72",
        "circle-stroke-width": 1,
        "circle-opacity": 0.7,
      },
    });
    map.addLayer({
      id: "skyline-regions",
      source: "skyline-regions",
      type: "line",
      paint: {
        "line-color": "#83d7e4",
        "line-opacity": 0.4,
        "line-dasharray": [3, 3],
      },
    });
    map.addLayer({
      id: "skyline-trail",
      source: "skyline-trail",
      type: "line",
      paint: {
        "line-color": ["get", "color"],
        "line-width": 2,
        "line-dasharray": [2, 2],
      },
    });
    map.addLayer({
      id: "skyline-clusters",
      source: "skyline-aircraft",
      type: "circle",
      filter: ["has", "point_count"],
      paint: {
        "circle-color": "#173b50",
        "circle-radius": ["step", ["get", "point_count"], 13, 10, 18, 100, 24],
        "circle-stroke-color": "#83d7e4",
        "circle-stroke-width": 1,
      },
    });
    map.addLayer({
      id: "skyline-selected",
      source: "skyline-selection",
      type: "circle",
      paint: {
        "circle-radius": 17,
        "circle-color": "transparent",
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": 2,
      },
    });
    map.addLayer({
      id: "skyline-planes",
      source: "skyline-aircraft",
      type: "symbol",
      filter: [
        "all",
        ["!", ["has", "point_count"]],
        ["!=", ["get", "ground_track_deg"], null],
      ],
      layout: {
        "icon-image": ["concat", "skyline-plane-", ["get", "color"]],
        "icon-size": 0.7,
        "icon-rotate": ["coalesce", ["get", "ground_track_deg"], 0],
        "icon-rotation-alignment": "map",
        "icon-allow-overlap": true,
      },
      paint: {
        "icon-opacity": [
          "match",
          ["get", "positionState"],
          "estimated",
          0.8,
          "aging",
          0.65,
          "stale",
          0.4,
          "unavailable",
          0.2,
          ["case", ["get", "stale"], 0.5, 1],
        ],
      },
    });
    map.addLayer({
      id: "skyline-unknown-track",
      source: "skyline-aircraft",
      type: "circle",
      filter: [
        "all",
        ["!", ["has", "point_count"]],
        ["==", ["get", "ground_track_deg"], null],
      ],
      paint: {
        "circle-radius": 5,
        "circle-color": ["get", "color"],
        "circle-stroke-color": "#e9f1f7",
        "circle-stroke-width": 1,
        "circle-opacity": [
          "match",
          ["get", "positionState"],
          "estimated",
          0.8,
          "aging",
          0.65,
          "stale",
          0.4,
          "unavailable",
          0.2,
          ["case", ["get", "stale"], 0.5, 1],
        ],
      },
    });
    map.addLayer({
      id: "skyline-airport-labels",
      source: "skyline-airports",
      type: "symbol",
      minzoom: 6,
      layout: {
        "text-field": ["get", "name"],
        "text-font": ["Noto Sans Regular"],
        "text-size": 11,
        "text-offset": [0, 1.3],
      },
      paint: {
        "text-color": "#f4bd72",
        "text-halo-color": "#090f17",
        "text-halo-width": 2,
      },
    });
    map.addLayer({
      id: "skyline-cluster-count",
      source: "skyline-aircraft",
      type: "symbol",
      filter: ["has", "point_count"],
      layout: {
        "text-field": ["get", "point_count_abbreviated"],
        "text-font": ["Noto Sans Regular"],
        "text-size": 11,
      },
      paint: { "text-color": "#e9f1f7" },
    });
    map.addLayer({
      id: "skyline-airports",
      source: "skyline-airports",
      type: "circle",
      paint: {
        "circle-radius": 4,
        "circle-color": "#f4bd72",
        "circle-stroke-color": "#111a25",
        "circle-stroke-width": 2,
      },
    });
    // Radar airport presets are small; give them a forgiving click target.
    map.addLayer({
      id: "skyline-airport-hit",
      source: "skyline-airports",
      type: "circle",
      paint: {
        "circle-radius": 12,
        "circle-color": "#f4bd72",
        "circle-opacity": 0.01,
      },
    });
    map.addLayer({
      id: "skyline-labels",
      source: "skyline-aircraft",
      type: "symbol",
      minzoom: 7,
      filter: ["!", ["has", "point_count"]],
      layout: {
        "text-field": ["get", "label"],
        "text-font": ["Noto Sans Regular"],
        "text-size": 10,
        "text-offset": [0, 2],
      },
      paint: {
        "text-color": "#e9f1f7",
        "text-halo-color": "#090f17",
        "text-halo-width": 2,
      },
    });
  }
  const source = map.getSource<GeoJSONSource>("skyline-aircraft");
  const previous = snapshots.get(map);
  const reloaded = previous?.source !== source;
  if (
    !preferences.motionManaged &&
    (reloaded || previous?.positions !== positions)
  )
    map.getSource<GeoJSONSource>("skyline-aircraft")?.setData({
      type: "FeatureCollection",
      features: positions.map((p) => ({
        type: "Feature",
        id: p.identifier,
        properties: {
          ...p,
          color: p.on_ground
            ? "#f4bd72"
            : altitudeColor(p.barometric_altitude_m),
          label:
            (p.callsign || p.identifier) +
            ("positionState" in p && p.positionState === "estimated"
              ? " · EST"
              : ""),
        },
        geometry: { type: "Point", coordinates: [p.longitude, p.latitude] },
      })),
    });
  if (
    reloaded ||
    previous?.trail !== trail ||
    previous?.colored !== preferences.colored ||
    previous?.trails !== preferences.trails
  )
    map.getSource<GeoJSONSource>("skyline-trail")?.setData({
      type: "FeatureCollection",
      features: preferences.trails
        ? trailSegments(trail).map((f) => ({
            ...f,
            properties: {
              color: preferences.colored ? f.properties.color : "#83d7e4",
            },
          }))
        : [],
    });
  if (reloaded || previous?.airports !== preferences.airports)
    map.getSource<GeoJSONSource>("skyline-airports")?.setData({
      type: "FeatureCollection",
      features: preferences.airports
        ? airports.map((p) => ({
            type: "Feature",
            properties: { name: p.id, icao: p.icao },
            geometry: { type: "Point", coordinates: p.coordinates },
          }))
        : [],
    });
  if (reloaded || previous?.regions !== regions)
    map.getSource<GeoJSONSource>("skyline-regions")?.setData({
      type: "FeatureCollection",
      features: regions.map((r) => ({
        type: "Feature",
        properties: {},
        geometry: {
          type: "LineString",
          coordinates: regionBoundary(r),
        },
      })),
    });
  if (!preferences.motionManaged)
    map.getSource<GeoJSONSource>("skyline-selection")?.setData({
      type: "FeatureCollection",
      features: positions
        .filter((p) => p.identifier === preferences.selected)
        .map((p) => ({
          type: "Feature",
          properties: { identifier: p.identifier },
          geometry: { type: "Point", coordinates: [p.longitude, p.latitude] },
        })),
    });
  snapshots.set(map, {
    source,
    positions,
    regions,
    trail,
    airports: preferences.airports,
    colored: preferences.colored,
    trails: preferences.trails,
  });
  if (map.getLayer("skyline-labels"))
    map.setLayoutProperty(
      "skyline-labels",
      "visibility",
      preferences.labels ? "visible" : "none",
    );
}

export function regionBoundary(region: Region) {
  const radians = Math.PI / 180;
  const latitude = region.latitude * radians;
  const longitude = region.longitude * radians;
  const distance = (region.radius_nm * 1852) / 6371008.8;
  return Array.from({ length: 73 }, (_, index) => {
    const bearing = (index * Math.PI) / 36;
    const lat = Math.asin(
      Math.sin(latitude) * Math.cos(distance) +
        Math.cos(latitude) * Math.sin(distance) * Math.cos(bearing),
    );
    const lon =
      longitude +
      Math.atan2(
        Math.sin(bearing) * Math.sin(distance) * Math.cos(latitude),
        Math.cos(distance) - Math.sin(latitude) * Math.sin(lat),
      );
    return [lon / radians, lat / radians];
  });
}

export function updateRenderedAircraft(
  map: MapLibreMap,
  positions: import("./motion").RenderPosition[],
  settings: {
    selected: string | null;
    showConfirmed: boolean;
    showIndicators: boolean;
  },
) {
  const source = map.getSource<GeoJSONSource>("skyline-aircraft");
  if (!source) return Promise.resolve([]);
  const valid = positions.filter((p) => p.positionState !== "unavailable");
  const aircraftUpdate = source.setData({
    type: "FeatureCollection",
    features: valid.map((p) => ({
      type: "Feature",
      id: p.identifier,
      properties: {
        ...p,
        color: p.on_ground ? "#f4bd72" : altitudeColor(p.barometric_altitude_m),
        label:
          (p.callsign || p.identifier) +
          (p.positionState === "estimated" ? " · EST" : ""),
      },
      geometry: { type: "Point", coordinates: [p.longitude, p.latitude] },
    })),
  });
  const selectionUpdate = map
    .getSource<GeoJSONSource>("skyline-selection")
    ?.setData({
      type: "FeatureCollection",
      features: valid
        .filter((p) => p.identifier === settings.selected)
        .map((p) => ({
          type: "Feature",
          properties: { identifier: p.identifier },
          geometry: { type: "Point", coordinates: [p.longitude, p.latitude] },
        })),
    });
  const estimated = valid.filter((p) => p.positionState === "estimated");
  const confirmedUpdate = map
    .getSource<GeoJSONSource>("skyline-confirmed")
    ?.setData({
      type: "FeatureCollection",
      features: settings.showConfirmed
        ? estimated.map((p) => ({
            type: "Feature",
            properties: {},
            geometry: {
              type: "Point",
              coordinates: [p.confirmedLongitude, p.confirmedLatitude],
            },
          }))
        : [],
    });
  const segmentsUpdate = map
    .getSource<GeoJSONSource>("skyline-estimate-segments")
    ?.setData({
      type: "FeatureCollection",
      features: settings.showIndicators
        ? estimated
            .filter((p) => Math.abs(p.longitude - p.confirmedLongitude) <= 180)
            .map((p) => ({
              type: "Feature",
              properties: {},
              geometry: {
                type: "LineString",
                coordinates: [
                  [p.confirmedLongitude, p.confirmedLatitude],
                  [p.longitude, p.latitude],
                ],
              },
            }))
        : [],
    });
  return Promise.all([
    aircraftUpdate,
    selectionUpdate,
    confirmedUpdate,
    segmentsUpdate,
  ]);
}
