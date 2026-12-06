import { Grid2X2, LocateFixed, Minus, Plus } from "lucide-react";
import { Map as MapLibreMap, setWorkerUrl } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useRef, useState } from "react";
import { useMapStore } from "./store";
import { mapStyle } from "./style";
import "maplibre-gl/dist/maplibre-gl.css";

setWorkerUrl(workerUrl);

function resetCamera(map: MapLibreMap | null) {
  map?.fitBounds(
    [
      [-175, -58],
      [175, 75],
    ],
    { padding: 24, maxZoom: 1.5, duration: 0 },
  );
}

function coordinate(value: number, positive: string, negative: string): string {
  return `${Math.abs(value).toFixed(2)}° ${value < 0 ? negative : positive}`;
}

export default function MapPanel() {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibreMap | null>(null);
  const [mapState, setMapState] = useState<"loading" | "ready" | "unavailable">(
    "loading",
  );
  const showGrid = useMapStore((state) => state.showGrid);
  const toggleGrid = useMapStore((state) => state.toggleGrid);
  const view = useMapStore((state) => state.view);

  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      if (!container.current) return;
      let instance: MapLibreMap;
      try {
        instance = new MapLibreMap({
          container: container.current,
          style: mapStyle,
          attributionControl: false,
          maxZoom: 6,
          renderWorldCopies: false,
          dragRotate: false,
          pitchWithRotate: false,
          touchPitch: false,
        });
      } catch {
        setMapState("unavailable");
        return;
      }
      map.current = instance;
      instance.touchZoomRotate.disableRotation();

      const updateView = () => {
        const center = instance.getCenter().wrap();
        useMapStore.getState().setView({
          longitude: center.lng,
          latitude: center.lat,
          zoom: instance.getZoom(),
        });
      };
      let failed = false;
      instance.on("moveend", updateView);
      instance.on("load", () => {
        instance.setLayoutProperty(
          "grid",
          "visibility",
          useMapStore.getState().showGrid ? "visible" : "none",
        );
        instance.once("idle", () => {
          if (!failed) setMapState("ready");
        });
        resetCamera(instance);
        updateView();
      });
      instance.on("error", () => {
        failed = true;
        setMapState("unavailable");
      });
    });
    return () => {
      cancelAnimationFrame(frame);
      map.current?.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    const instance = map.current;
    if (instance?.getLayer("grid")) {
      instance.setLayoutProperty(
        "grid",
        "visibility",
        showGrid ? "visible" : "none",
      );
    }
  }, [showGrid]);

  const ready = mapState === "ready";

  return (
    <section className="map-panel" aria-labelledby="map-title">
      <header className="panel-header">
        <h2 id="map-title">World map</h2>
        <button
          type="button"
          className="grid-button"
          aria-pressed={showGrid}
          disabled={!ready}
          onClick={toggleGrid}
        >
          <Grid2X2 size={15} aria-hidden="true" /> Grid
        </button>
      </header>
      <div className="map-stage">
        <div
          ref={container}
          className="world-map"
          aria-label="Interactive world map"
          aria-busy={mapState === "loading"}
        />
        {!ready && (
          <p className="map-message" role="status">
            {mapState === "loading"
              ? "Loading map…"
              : "Map unavailable. Reload the page or try a browser with WebGL support."}
          </p>
        )}
        <div className="map-controls" aria-label="Map controls">
          <button
            type="button"
            className="icon-button"
            aria-label="Zoom in"
            disabled={!ready}
            onClick={() => map.current?.zoomIn({ duration: 0 })}
          >
            <Plus size={18} />
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label="Zoom out"
            disabled={!ready}
            onClick={() => map.current?.zoomOut({ duration: 0 })}
          >
            <Minus size={18} />
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label="Reset map view"
            disabled={!ready}
            onClick={() => resetCamera(map.current)}
          >
            <LocateFixed size={17} />
          </button>
        </div>
      </div>
      <footer className="map-footer">
        {ready && (
          <output aria-label="Map position">
            {coordinate(view.latitude, "N", "S")} <span> / </span>{" "}
            {coordinate(view.longitude, "E", "W")} <span>•</span> Zoom{" "}
            {view.zoom.toFixed(1)}
          </output>
        )}
        <span className="attribution">Natural Earth</span>
      </footer>
    </section>
  );
}
