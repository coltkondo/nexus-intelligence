import { LocateFixed, Minus, Plus } from "lucide-react";
import {
  AttributionControl,
  LngLat,
  Map as MapLibreMap,
  setWorkerUrl,
} from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useEffectEvent, useRef } from "react";
import type { EarthquakeItem } from "../atlas/api";
import {
  earthquakeHit,
  expandEarthquakeCluster,
  setEarthquakeMarkers,
} from "../atlas/map";
import {
  formatCoordinate,
  presets,
  type MapItem,
  type Preset,
} from "./geography";
import { hitFeature, installOverlays, syncOverlays } from "./overlays";
import { useWorkspace } from "./store";
import { loadOpenFreeMap, localStyle } from "./style";
import "maplibre-gl/dist/maplibre-gl.css";

setWorkerUrl(workerUrl);

function setCamera(map: MapLibreMap, preset: Preset, duration: number) {
  const { camera } = presets[preset];
  if ("bounds" in camera) {
    map.fitBounds(camera.bounds, {
      padding: { top: 46, bottom: 48, left: 24, right: 24 },
      duration,
    });
  } else {
    map.easeTo({ ...camera, duration });
  }
}

export default function MapPanel({
  onSelect,
  earthquakes,
}: {
  onSelect: (item: MapItem) => void;
  earthquakes: EarthquakeItem[];
}) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const selectFeature = useEffectEvent(onSelect);
  const currentEarthquakes = useEffectEvent(() => earthquakes);
  const status = useWorkspace((state) => state.mapStatus);
  const position = useWorkspace((state) => state.position);
  const retryVersion = useWorkspace((state) => state.retryVersion);

  useEffect(() => {
    if (mapRef.current) setEarthquakeMarkers(mapRef.current, earthquakes);
  }, [earthquakes]);

  useEffect(() => {
    const host = container.current;
    if (!host) return;

    const { setMapStatus, setPosition } = useWorkspace.getState();
    let map: MapLibreMap | undefined;
    let dispose: (() => void) | undefined;
    const frame = requestAnimationFrame(() => {
      try {
        map = new MapLibreMap({
          container: host,
          attributionControl: false,
          minZoom: -1.5,
          maxZoom: 17,
          renderWorldCopies: false,
          trackResize: false,
          transformConstrain: ({ lng, lat }, zoom) => ({
            center: new LngLat(
              Math.max(-180, Math.min(180, lng)),
              Math.max(-85, Math.min(85, lat)),
            ),
            zoom: Math.max(-1.5, Math.min(17, zoom)),
          }),
          dragRotate: false,
          pitchWithRotate: false,
          touchPitch: false,
        });
      } catch {
        setMapStatus("error");
        return;
      }
      const instance = map;
      mapRef.current = instance;
      instance.touchZoomRotate.disableRotation();
      instance.addControl(
        new AttributionControl({ compact: false }),
        "bottom-right",
      );
      instance
        .getCanvas()
        .setAttribute("aria-label", "Interactive geographic map canvas");
      const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
      const duration = () => (motion.matches ? 0 : 450);
      const { preset, cameraRequest } = useWorkspace.getState();
      let fittedPreset: Preset | null =
        cameraRequest?.type === "focus" ? null : preset;
      const observer = new ResizeObserver(() => {
        instance.resize();
        if (fittedPreset) setCamera(instance, fittedPreset, 0);
      });
      observer.observe(host);

      let active = true;
      let request: AbortController | undefined;
      let timeout: ReturnType<typeof setTimeout> | undefined;
      let mode: "openfreemap" | "local" | "fallback" = "local";
      let canLoadStyle = false;

      const updatePosition = () => {
        const center = instance.getCenter().wrap();
        setPosition({
          longitude: center.lng,
          latitude: center.lat,
          zoom: instance.getZoom(),
        });
      };

      const loadLocal = (reason: "local" | "fallback") => {
        request?.abort();
        clearTimeout(timeout);
        mode = reason;
        canLoadStyle = true;
        instance.setStyle(localStyle, { diff: false });
        timeout = setTimeout(() => setMapStatus("error"), 8_000);
      };

      async function startBasemap() {
        request?.abort();
        clearTimeout(timeout);
        setMapStatus("loading");
        if (useWorkspace.getState().basemap === "local") {
          loadLocal("local");
          return;
        }
        mode = "openfreemap";
        canLoadStyle = false;
        const pending = new AbortController();
        request = pending;
        timeout = setTimeout(() => loadLocal("fallback"), 8_000);
        try {
          const style = await loadOpenFreeMap(pending.signal);
          if (pending.signal.aborted) return;
          canLoadStyle = true;
          instance.setStyle(style, { diff: false });
        } catch {
          if (!pending.signal.aborted) loadLocal("fallback");
        }
      }

      instance.on("style.load", () => {
        if (!canLoadStyle) return;
        installOverlays(instance);
        setEarthquakeMarkers(instance, currentEarthquakes());
        syncOverlays(instance, useWorkspace.getState());
      });
      instance.on("idle", () => {
        if (!canLoadStyle || !instance.getLayer("nexus-grid")) return;
        clearTimeout(timeout);
        setMapStatus(mode);
        updatePosition();
      });
      instance.on("error", ({ error }) => {
        if (
          !canLoadStyle ||
          (error instanceof Error && error.name === "AbortError")
        )
          return;
        const failedMode = mode;
        queueMicrotask(() => {
          if (!active || mode !== failedMode || !canLoadStyle) return;
          if (failedMode === "openfreemap") loadLocal("fallback");
          else {
            canLoadStyle = false;
            clearTimeout(timeout);
            setMapStatus("error");
          }
        });
      });
      instance.getCanvas().addEventListener("webglcontextlost", () => {
        if (!active) return;
        canLoadStyle = false;
        clearTimeout(timeout);
        setMapStatus("error");
      });
      instance.on("movestart", ({ originalEvent }) => {
        if (originalEvent) fittedPreset = null;
      });
      instance.on("moveend", updatePosition);
      instance.on("click", ({ point }) => {
        const quake = earthquakeHit(instance, point.x, point.y);
        if (
          quake?.geometry.type === "Point" &&
          typeof quake.properties.cluster_id === "number"
        ) {
          const [longitude, latitude] = quake.geometry.coordinates;
          fittedPreset = null;
          void expandEarthquakeCluster(
            instance,
            quake.properties.cluster_id,
            [longitude, latitude],
            duration(),
          );
          return;
        }
        if (quake) {
          const selected = currentEarthquakes().find(
            (event) => event.eventId === quake.properties.eventId,
          );
          if (selected) {
            selectFeature(selected);
            return;
          }
        }
        const item = hitFeature(instance, point.x, point.y);
        if (item) selectFeature(item);
      });
      instance.on("mousemove", ({ point }) => {
        instance.getCanvas().style.cursor =
          earthquakeHit(instance, point.x, point.y) ||
          hitFeature(instance, point.x, point.y)
            ? "pointer"
            : "";
      });

      const subscribe = useWorkspace.subscribe((state, previous) => {
        if (state.basemap !== previous.basemap) void startBasemap();
        syncOverlays(instance, state, previous);
        const camera = state.cameraRequest;
        if (!camera || camera === previous.cameraRequest) return;
        fittedPreset = camera.type === "preset" ? camera.preset : null;
        if (camera.type === "preset")
          setCamera(instance, camera.preset, duration());
        if (camera.type === "zoom")
          instance.zoomTo(instance.getZoom() + camera.direction, {
            duration: duration(),
          });
        if (camera.type === "focus")
          instance.easeTo({
            center: camera.item.coordinates,
            zoom: Math.max(
              instance.getZoom(),
              camera.item.kind === "earthquake" ? 6 : 5,
            ),
            duration: duration(),
          });
      });
      if (cameraRequest?.type === "focus")
        instance.jumpTo({
          center: cameraRequest.item.coordinates,
          zoom: cameraRequest.item.kind === "earthquake" ? 6 : 5,
        });
      else setCamera(instance, preset, 0);
      updatePosition();
      void startBasemap();
      dispose = () => {
        active = false;
        request?.abort();
        clearTimeout(timeout);
        subscribe();
        observer.disconnect();
      };
    });
    return () => {
      cancelAnimationFrame(frame);
      dispose?.();
      mapRef.current = null;
      map?.remove();
    };
  }, [retryVersion]);

  const mapUsable = status !== "loading" && status !== "error";
  return (
    <>
      <div
        ref={container}
        className="map-viewport"
        role="region"
        aria-label="Interactive world map"
        aria-busy={status === "loading"}
      />
      {status === "loading" && (
        <p className="map-notice" role="status">
          Loading basemap…
        </p>
      )}
      {status === "fallback" && (
        <div className="map-notice map-warning">
          <span role="status">
            OpenFreeMap unavailable. Using local geography.
          </span>
          <button
            type="button"
            onClick={() => useWorkspace.getState().retryMap()}
          >
            Retry
          </button>
        </div>
      )}
      {status === "error" && (
        <div className="map-notice map-warning">
          <span role="status">
            Could not render the basemap. Check WebGL support and retry.
          </span>
          <button
            type="button"
            onClick={() => useWorkspace.getState().retryMap()}
          >
            Retry
          </button>
        </div>
      )}
      <div className="map-tools" role="group" aria-label="Map controls">
        <button
          className="icon-button"
          type="button"
          aria-label="Zoom in"
          title="Zoom in"
          disabled={!mapUsable}
          onClick={() => useWorkspace.getState().zoom(1)}
        >
          <Plus size={17} />
        </button>
        <button
          className="icon-button"
          type="button"
          aria-label="Zoom out"
          title="Zoom out"
          disabled={!mapUsable}
          onClick={() => useWorkspace.getState().zoom(-1)}
        >
          <Minus size={17} />
        </button>
        <button
          className="icon-button"
          type="button"
          aria-label="Reset camera"
          title="Reset camera to preset"
          disabled={!mapUsable}
          onClick={() =>
            useWorkspace.getState().choosePreset(useWorkspace.getState().preset)
          }
        >
          <LocateFixed size={17} />
        </button>
      </div>
      {position && mapUsable && (
        <div className="coordinates" aria-label="Map position">
          <span>
            {formatCoordinate(position.latitude, "N", "S")} <i>/</i>{" "}
            {formatCoordinate(position.longitude, "E", "W")}
          </span>
          <span>Zoom {position.zoom.toFixed(1)}</span>
        </div>
      )}
    </>
  );
}
