import {
  Point as MapLibrePoint,
  type GeoJSONSource,
  type Map as MapLibreMap,
  type MapSourceDataEvent,
  type RasterTileSource,
} from "maplibre-gl";
import { useStorm, type StormState } from "./store";
import { tileTemplate, type StormFrame } from "./timeline";

const SOURCES = ["storm-radar-a", "storm-radar-b"] as const;
const LAYERS = ["storm-radar-layer-a", "storm-radar-layer-b"] as const;
const LOCATIONS = "storm-locations";
const GRID = "nexus-grid";
const LOAD_TIMEOUT_MS = 6_000;

let activeSlot = 0;
let activeFrame: string | null = null;
let sourceKey: string | null = null;
let request = 0;

type RadarStatus = Partial<
  Pick<StormState, "renderedFrame" | "pendingFrame" | "tilesFailed">
>;

function publish(patch: RadarStatus) {
  const state = useStorm.getState();
  const next: RadarStatus = {};
  if ("renderedFrame" in patch && patch.renderedFrame !== state.renderedFrame)
    next.renderedFrame = patch.renderedFrame;
  if ("pendingFrame" in patch && patch.pendingFrame !== state.pendingFrame)
    next.pendingFrame = patch.pendingFrame;
  if ("tilesFailed" in patch && patch.tilesFailed !== state.tilesFailed)
    next.tilesFailed = patch.tilesFailed;
  if (Object.keys(next).length) useStorm.setState(next);
}

function createSources(map: MapLibreMap, frame: StormFrame, opacity: number) {
  const template = tileTemplate(
    frame.provider,
    frame.product,
    frame.frame_time,
  );
  const spec = () => ({
    type: "raster" as const,
    tiles: [template],
    tileSize: 256,
    minzoom: 0,
    maxzoom: 10,
    attribution: frame.attribution,
  });
  map.addSource(SOURCES[0], spec());
  map.addSource(SOURCES[1], spec());
  map.addLayer({
    id: LAYERS[0],
    type: "raster",
    source: SOURCES[0],
    paint: { "raster-opacity": opacity, "raster-fade-duration": 0 },
  });
  map.addLayer({
    id: LAYERS[1],
    type: "raster",
    source: SOURCES[1],
    layout: { visibility: "none" },
    paint: { "raster-opacity": 0, "raster-fade-duration": 0 },
  });
  // Radar imagery belongs above the basemap but beneath reference overlays.
  for (const layer of LAYERS) {
    if (map.getLayer(GRID)) map.moveLayer(layer, GRID);
  }
}

function teardown(map: MapLibreMap) {
  for (const layer of LAYERS) {
    if (map.getLayer(layer)) map.removeLayer(layer);
  }
  for (const source of SOURCES) {
    if (!map.getSource(source)) continue;
    try {
      map.removeSource(source);
    } catch {
      // A source still referenced by a pending render is removed on the retry.
    }
  }
}

function setVisible(map: MapLibreMap, visible: boolean) {
  for (const layer of LAYERS) {
    if (map.getLayer(layer))
      map.setLayoutProperty(layer, "visibility", visible ? "visible" : "none");
  }
}

function waitForTiles(
  map: MapLibreMap,
  sourceId: string,
  ticket: number,
  done: (loaded: boolean) => void,
) {
  let settled = false;
  const finish = (loaded: boolean) => {
    if (settled) return;
    settled = true;
    map.off("sourcedata", onData);
    map.off("idle", onIdle);
    clearTimeout(timer);
    if (ticket === request) done(loaded);
  };
  const check = () => {
    if (map.getSource(sourceId) && map.isSourceLoaded(sourceId)) finish(true);
  };
  const onData = (event: MapSourceDataEvent) => {
    if (event.sourceId === sourceId) check();
  };
  const onIdle = () => check();
  map.on("sourcedata", onData);
  map.on("idle", onIdle);
  const timer = setTimeout(() => finish(false), LOAD_TIMEOUT_MS);
}

/**
 * Reconcile MapLibre with the playback store.
 *
 * Two raster sources provide controlled double buffering: the visible frame
 * stays on screen at full opacity while the hidden source loads the next one.
 * If loading fails or times out, the old frame remains and the UI reports the
 * delay rather than flashing an empty source.
 */
export function syncStormRadar(map: MapLibreMap) {
  const state = useStorm.getState();
  const frame = state.frames[state.frameIndex];
  if (!frame) {
    setVisible(map, false);
    return;
  }
  const key = `${state.provider}/${state.product}`;
  if (!map.getSource(SOURCES[0]) || sourceKey !== key) {
    teardown(map);
    createSources(map, frame, state.opacity);
    sourceKey = key;
    activeSlot = 0;
    activeFrame = frame.frame_time;
    publish({
      renderedFrame: frame.frame_time,
      pendingFrame: null,
      tilesFailed: false,
    });
  }
  if (!state.visible) {
    setVisible(map, false);
    return;
  }
  setVisible(map, true);
  map.setPaintProperty(LAYERS[activeSlot], "raster-opacity", state.opacity);
  if (activeFrame === frame.frame_time) return;

  const target = 1 - activeSlot;
  const source = map.getSource(SOURCES[target]) as RasterTileSource | undefined;
  if (!source) return;
  source.setTiles([
    tileTemplate(state.provider, state.product, frame.frame_time),
  ]);
  map.setLayoutProperty(LAYERS[target], "visibility", "visible");
  map.setPaintProperty(LAYERS[target], "raster-opacity", 0);
  const ticket = ++request;
  publish({ pendingFrame: frame.frame_time });
  waitForTiles(map, SOURCES[target], ticket, (loaded) => {
    if (ticket !== request) return;
    if (!loaded) {
      publish({ pendingFrame: null, tilesFailed: true });
      return;
    }
    map.setPaintProperty(
      LAYERS[target],
      "raster-opacity",
      useStorm.getState().opacity,
    );
    map.setPaintProperty(LAYERS[activeSlot], "raster-opacity", 0);
    activeSlot = target;
    activeFrame = frame.frame_time;
    publish({
      renderedFrame: frame.frame_time,
      pendingFrame: null,
      tilesFailed: false,
    });
  });
}

/** Called after every style load; sources do not survive a setStyle. */
export function installStormRadar(map: MapLibreMap) {
  activeSlot = 0;
  activeFrame = null;
  sourceKey = null;
  request += 1;
  publish({ renderedFrame: null, pendingFrame: null });
  syncStormRadar(map);
}

export function syncStormLocations(
  map: MapLibreMap,
  items: { slug: string; name: string; longitude: number; latitude: number }[],
  selected: string | null,
) {
  const data = {
    type: "FeatureCollection" as const,
    features: items.map((item) => ({
      type: "Feature" as const,
      properties: {
        slug: item.slug,
        name: item.name,
        selected: item.slug === selected,
      },
      geometry: {
        type: "Point" as const,
        coordinates: [item.longitude, item.latitude],
      },
    })),
  };
  const source = map.getSource(LOCATIONS) as GeoJSONSource | undefined;
  if (source) {
    source.setData(data);
    return;
  }
  if (!map.isStyleLoaded()) return;
  map.addSource(LOCATIONS, { type: "geojson", data });
  map.addLayer({
    id: LOCATIONS,
    type: "circle",
    source: LOCATIONS,
    paint: {
      "circle-radius": ["case", ["get", "selected"], 8, 5],
      "circle-color": ["case", ["get", "selected"], "#83d7e4", "#0b1620"],
      "circle-opacity": 0.95,
      "circle-stroke-color": "#83d7e4",
      "circle-stroke-width": 1.5,
    },
  });
}

export function stormLocationHit(
  map: MapLibreMap,
  point: { x: number; y: number },
): string | null {
  if (!map.getLayer(LOCATIONS)) return null;
  const feature = map.queryRenderedFeatures(
    new MapLibrePoint(point.x, point.y),
    { layers: [LOCATIONS] },
  )[0];
  const slug = feature?.properties?.slug;
  return typeof slug === "string" ? slug : null;
}

export function isStormRadarSource(sourceId: string | undefined): boolean {
  return Boolean(sourceId?.startsWith("storm-radar"));
}
