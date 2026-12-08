import { Map as MapLibreMap, setWorkerUrl } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import "maplibre-gl/dist/maplibre-gl.css";
import { MotionEngine, motionDefaults } from "../src/features/skyline/motion";
import {
  syncAircraft,
  updateRenderedAircraft,
} from "../src/features/skyline/map";
import type { Position } from "../src/features/skyline/api";
setWorkerUrl(workerUrl);
const map = new MapLibreMap({
  container: "map",
  center: [-77.04, 38.9],
  zoom: 8,
  attributionControl: false,
  fadeDuration: 0,
  style: {
    version: 8,
    sources: {},
    layers: [
      {
        id: "nexus-grid",
        type: "background",
        paint: { "background-color": "#111a25" },
      },
    ],
  },
});
await new Promise<void>((resolve) => map.once("load", () => resolve()));
const results = [];
for (const count of [100, 500, 1000]) {
  const now = Date.now();
  const positions: Position[] = Array.from({ length: count }, (_, index) => ({
    identifier: index.toString(16).padStart(6, "0"),
    callsign: "BENCH" + index,
    aircraft_type: "SIMULATED",
    longitude: -77.54 + (index % 32) / 32,
    latitude: 38.6 + (Math.floor(index / 32) / 32) * 0.6,
    observed_at: new Date(now - 10000).toISOString(),
    collected_at: new Date(now).toISOString(),
    barometric_altitude_m: 9000,
    geometric_altitude_m: 9100,
    ground_speed_mps: 150,
    ground_track_deg: index % 360,
    vertical_rate_mps: 0,
    on_ground: false,
    stale: false,
  }));
  const engine = new MotionEngine();
  engine.ingest(positions, now, false);
  const settings = {
    ...motionDefaults,
    estimatedMotion: true,
    selected: null,
    labels: false,
    airports: false,
    colored: false,
    trails: false,
  };
  syncAircraft(map, positions, [], [], settings);
  await new Promise<void>((resolve) => map.once("idle", () => resolve()));
  const compute: number[] = [];
  const complete: number[] = [];
  for (let frame = 0; frame < 30; frame++) {
    const start = performance.now();
    const rendered = engine.sample(now + frame * 66, settings);
    const updated = updateRenderedAircraft(map, rendered, settings);
    compute.push(performance.now() - start);
    await updated;
    await new Promise<void>((resolve, reject) => {
      const timeout = setTimeout(
        () => reject(new Error("Renderer idle timeout")),
        10000,
      );
      map.once("idle", () => {
        clearTimeout(timeout);
        resolve();
      });
    });
    complete.push(performance.now() - start);
  }
  const stats = (values: number[]) => {
    const sorted = [...values].sort((a, b) => a - b);
    return {
      meanMs: Number(
        (values.reduce((a, b) => a + b, 0) / values.length).toFixed(2),
      ),
      p95Ms: Number(sorted[Math.floor(values.length * 0.95)].toFixed(2)),
    };
  };
  results.push({
    aircraft: count,
    frames: 30,
    projectionAndSourceUpdate: stats(compute),
    throughRendererIdle: stats(complete),
  });
}
document.querySelector("#results")!.textContent = JSON.stringify(
  {
    environment: navigator.userAgent,
    viewport: [innerWidth, innerHeight],
    results,
  },
  null,
  2,
);
(window as unknown as { benchmarkResults: unknown }).benchmarkResults = results;
map.remove();
