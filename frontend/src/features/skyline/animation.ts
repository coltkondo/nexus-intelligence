import type { Map as MapLibreMap } from "maplibre-gl";
import type { Position } from "./api";
import { useSkyline } from "./api";
import { MotionEngine, qualityFps } from "./motion";
import { updateRenderedAircraft } from "./map";

export function startAircraftAnimation(
  map: MapLibreMap,
  confirmed: () => Position[],
) {
  const engine = new MotionEngine();
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let frame = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;
  let processing = false;
  let previous: Position[] | undefined;
  let source: unknown;
  let lastCamera = 0;
  let signature = "";
  const schedule = () => {
    if (stopped || document.hidden || processing) return;
    frame = requestAnimationFrame(() => void tick());
  };
  const tick = async () => {
    if (stopped || document.hidden || processing) return;
    processing = true;
    let delay = 1000;
    try {
      const settings = useSkyline.getState();
      const now = Date.now();
      const positions = confirmed();
      const currentSource = map.getSource("skyline-aircraft");
      if (!currentSource || !map.getLayer("skyline-planes")) {
        delay = 100;
        return;
      }
      if (previous !== positions) {
        engine.ingest(
          positions,
          now,
          settings.estimatedMotion && !motion.matches,
        );
        previous = positions;
      }
      const bounds = map.getBounds();
      const rendered = engine.sample(
        now,
        settings,
        motion.matches,
        (p) =>
          p.identifier === settings.selected ||
          bounds.contains([p.longitude, p.latitude]),
      );
      const nextSignature = JSON.stringify([
        rendered.map((p) => [
          p.identifier,
          p.longitude,
          p.latitude,
          p.positionState,
          p.callsign,
          p.barometric_altitude_m,
          p.ground_track_deg,
          p.ground_speed_mps,
          p.observed_at,
          p.aircraft_type,
          p.on_ground,
        ]),
        settings.selected,
        settings.showConfirmed,
        settings.showIndicators,
      ]);
      if (nextSignature !== signature || source !== currentSource) {
        await updateRenderedAircraft(map, rendered, settings);
        signature = nextSignature;
        source = currentSource;
      }
      if (stopped || document.hidden) return;
      const selected = rendered.find((p) => p.identifier === settings.selected);
      if (
        settings.follow &&
        (!selected ||
          selected.positionState === "stale" ||
          selected.positionState === "unavailable")
      ) {
        useSkyline.getState().set({ follow: false });
      } else if (
        settings.follow &&
        selected &&
        performance.now() - lastCamera >= 150
      ) {
        const center = map.getCenter();
        const longitudeDelta =
          ((selected.longitude - center.lng + 540) % 360) - 180;
        if (
          Math.abs(longitudeDelta) > 0.000001 ||
          Math.abs(center.lat - selected.latitude) > 0.000001
        ) {
          // Snap large corrections, including a follow target far from the current view.
          const correctionM = Math.hypot(
            longitudeDelta *
              111195 *
              Math.cos((selected.latitude * Math.PI) / 180),
            (selected.latitude - center.lat) * 111195,
          );
          map.easeTo({
            center: [selected.longitude, selected.latitude],
            duration: motion.matches || correctionM > 5000 ? 0 : 180,
            essential: false,
          });
        }
        lastCamera = performance.now();
      }
      delay = rendered.some((p) => p.positionState === "estimated")
        ? 1000 / (qualityFps[settings.quality] ?? 15)
        : 1000;
    } catch {
      // Source replacement and map teardown may invalidate pending worker work.
      signature = "";
    } finally {
      processing = false;
      if (!stopped && !document.hidden) timer = setTimeout(schedule, delay);
    }
  };
  const visibility = () => {
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    if (!document.hidden) schedule();
  };
  const unsubscribe = useSkyline.subscribe(() => {
    if (!processing) visibility();
  });
  motion.addEventListener("change", visibility);
  document.addEventListener("visibilitychange", visibility);
  schedule();
  return () => {
    stopped = true;
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    unsubscribe();
    motion.removeEventListener("change", visibility);
    document.removeEventListener("visibilitychange", visibility);
    engine.clear();
  };
}
