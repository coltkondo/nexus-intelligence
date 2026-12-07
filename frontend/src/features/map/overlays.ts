import type {
  GeoJSONSource,
  GeoJSONSourceSpecification,
  LayerSpecification,
  Map as MapLibreMap,
} from "maplibre-gl";
import { demoEvents, places, type MapItem } from "./geography";
import { itemLayer, type EventFilter, type Layer, useWorkspace } from "./store";
import { installEarthquakes, setEarthquakeVisibility } from "../atlas/map";

type Data = GeoJSONSourceSpecification["data"];

function range(start: number, end: number, step: number) {
  return Array.from(
    { length: (end - start) / step + 1 },
    (_, index) => start + index * step,
  );
}

const grid: Data = {
  type: "MultiLineString",
  coordinates: [
    ...range(-165, 165, 15).map((x) => range(-80, 80, 10).map((y) => [x, y])),
    ...range(-75, 75, 15).map((y) => range(-180, 180, 10).map((x) => [x, y])),
  ],
};

function points(items: MapItem[]): Data {
  return {
    type: "FeatureCollection",
    features: items.map((item) => ({
      type: "Feature",
      id: item.id,
      properties: { id: item.id },
      geometry: { type: "Point", coordinates: item.coordinates },
    })),
  };
}

export function visibleEvents(demo: boolean, filter: EventFilter) {
  return demo
    ? demoEvents.filter((item) => filter === "All" || item.category === filter)
    : [];
}

const overlays: Record<
  Exclude<Layer, "earthquakes">,
  { id: string; data: Data; layer: Omit<LayerSpecification, "id" | "source"> }
> = {
  grid: {
    id: "nexus-grid",
    data: grid,
    layer: {
      type: "line",
      paint: {
        "line-color": "#506f84",
        "line-opacity": 0.34,
        "line-width": 1,
        "line-dasharray": [3, 4],
      },
    },
  },
  places: {
    id: "nexus-places",
    data: points(places),
    layer: {
      type: "circle",
      paint: {
        "circle-color": "#79d5e3",
        "circle-radius": 3.5,
        "circle-stroke-color": "#122831",
        "circle-stroke-width": 1.5,
      },
    },
  },
  events: {
    id: "nexus-events",
    data: points([]),
    layer: {
      type: "circle",
      paint: {
        "circle-color": "#f4bd72",
        "circle-radius": 6,
        "circle-stroke-color": "#422d20",
        "circle-stroke-width": 2,
      },
    },
  },
};

export function installOverlays(map: MapLibreMap) {
  for (const { id, data, layer } of Object.values(overlays)) {
    if (!map.getSource(id)) map.addSource(id, { type: "geojson", data });
    if (!map.getLayer(id))
      map.addLayer({ ...layer, id, source: id } as LayerSpecification);
  }
  installEarthquakes(map);
  if (!map.getSource("nexus-selection"))
    map.addSource("nexus-selection", { type: "geojson", data: points([]) });
  if (!map.getLayer("nexus-selection"))
    map.addLayer({
      id: "nexus-selection",
      source: "nexus-selection",
      type: "circle",
      paint: {
        "circle-color": "transparent",
        "circle-radius": 10,
        "circle-stroke-color": "#e6faff",
        "circle-stroke-width": 2,
      },
    });
}

export function syncOverlays(
  map: MapLibreMap,
  state: ReturnType<typeof useWorkspace.getState>,
  previous?: ReturnType<typeof useWorkspace.getState>,
) {
  if (state.layers !== previous?.layers) {
    for (const key of Object.keys(overlays) as (keyof typeof overlays)[]) {
      const id = overlays[key].id;
      if (map.getLayer(id))
        map.setLayoutProperty(
          id,
          "visibility",
          state.layers[key] ? "visible" : "none",
        );
    }
  }
  if (state.layers !== previous?.layers || state.demo !== previous?.demo) {
    setEarthquakeVisibility(map, state.layers.earthquakes && !state.demo);
  }
  if (state.demo !== previous?.demo || state.filter !== previous?.filter) {
    map
      .getSource<GeoJSONSource>(overlays.events.id)
      ?.setData(points(visibleEvents(state.demo, state.filter)));
  }
  if (
    state.selection !== previous?.selection ||
    state.layers !== previous?.layers ||
    state.demo !== previous?.demo
  ) {
    const selected = state.selection;
    const visible =
      selected &&
      state.layers[itemLayer(selected)] &&
      (selected.kind !== "earthquake" || !state.demo);
    map
      .getSource<GeoJSONSource>("nexus-selection")
      ?.setData(points(visible ? [selected] : []));
  }
}

export function hitFeature(map: MapLibreMap, x: number, y: number) {
  const layers = [overlays.events.id, overlays.places.id].filter((id) =>
    map.getLayer(id),
  );
  if (!layers.length) return undefined;
  const feature = map.queryRenderedFeatures(
    [
      [x - 9, y - 9],
      [x + 9, y + 9],
    ],
    { layers },
  )[0];
  const id = feature?.properties.id;
  const state = useWorkspace.getState();
  return [...visibleEvents(state.demo, state.filter), ...places].find(
    (item) => item.id === id,
  );
}
