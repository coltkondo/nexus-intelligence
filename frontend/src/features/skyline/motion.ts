import type { Position } from "./api";

export type PositionState =
  "confirmed" | "estimated" | "aging" | "stale" | "unavailable";
export interface MotionSettings {
  estimatedMotion: boolean;
  showConfirmed: boolean;
  showIndicators: boolean;
  quality: "low" | "balanced" | "high";
  maxAirborneSeconds: number;
  maxLowSeconds: number;
  lowAltitudeM: number;
}
export const motionDefaults: MotionSettings = {
  estimatedMotion: false,
  showConfirmed: true,
  showIndicators: true,
  quality: "balanced",
  maxAirborneSeconds: 60,
  maxLowSeconds: 20,
  lowAltitudeM: 1524,
};
export interface RenderPosition extends Position {
  confirmedLongitude: number;
  confirmedLatitude: number;
  positionState: PositionState;
  ageSeconds: number;
  estimationSeconds: number;
  reconciling?: boolean;
}
const earthRadiusM = 6371008.8;
const radians = Math.PI / 180;
export function project(
  longitude: number,
  latitude: number,
  track: number,
  distanceM: number,
): [number, number] {
  const lat = latitude * radians;
  const lon = longitude * radians;
  const bearing = track * radians;
  const distance = distanceM / earthRadiusM;
  const projectedLat = Math.asin(
    Math.max(
      -1,
      Math.min(
        1,
        Math.sin(lat) * Math.cos(distance) +
          Math.cos(lat) * Math.sin(distance) * Math.cos(bearing),
      ),
    ),
  );
  const projectedLon =
    lon +
    Math.atan2(
      Math.sin(bearing) * Math.sin(distance) * Math.cos(lat),
      Math.cos(distance) - Math.sin(lat) * Math.sin(projectedLat),
    );
  return [((projectedLon / radians + 540) % 360) - 180, projectedLat / radians];
}
export function distanceM(a: [number, number], b: [number, number]) {
  const lat = (b[1] - a[1]) * radians;
  const lon = (b[0] - a[0]) * radians;
  const hav =
    Math.sin(lat / 2) ** 2 +
    Math.cos(a[1] * radians) *
      Math.cos(b[1] * radians) *
      Math.sin(lon / 2) ** 2;
  return earthRadiusM * 2 * Math.asin(Math.sqrt(Math.min(1, hav)));
}
export function positionAt(
  p: Position,
  now: number,
  settings: MotionSettings,
  reducedMotion = false,
): RenderPosition {
  const timestamp = Date.parse(p.observed_at);
  const age = (now - timestamp) / 1000;
  const valid =
    Number.isFinite(timestamp) &&
    Number.isFinite(age) &&
    Number.isFinite(p.latitude) &&
    Number.isFinite(p.longitude) &&
    Math.abs(p.latitude) <= 90 &&
    Math.abs(p.longitude) <= 180 &&
    age >= 0;
  const base: RenderPosition = {
    ...p,
    confirmedLongitude: p.longitude,
    confirmedLatitude: p.latitude,
    ageSeconds: Math.max(0, age),
    estimationSeconds: 0,
    positionState: "unavailable",
  };
  if (!valid) return base;
  if (p.stale || age > 1200) return { ...base, positionState: "stale" };
  const altitude = p.barometric_altitude_m ?? p.geometric_altitude_m;
  const low =
    altitude === null ||
    !Number.isFinite(altitude) ||
    altitude < settings.lowAltitudeM;
  const window = Math.min(
    120,
    Math.max(1, settings.maxAirborneSeconds),
    low ? Math.min(60, Math.max(1, settings.maxLowSeconds)) : 120,
  );
  const eligible =
    settings.estimatedMotion &&
    !reducedMotion &&
    p.on_ground === false &&
    p.ground_speed_mps !== null &&
    Number.isFinite(p.ground_speed_mps) &&
    p.ground_speed_mps > 0 &&
    p.ground_speed_mps <= 800 &&
    p.ground_track_deg !== null &&
    Number.isFinite(p.ground_track_deg) &&
    p.ground_track_deg >= 0 &&
    p.ground_track_deg <= 360 &&
    age > 0 &&
    age <= window;
  if (!eligible)
    return { ...base, positionState: age <= 2 ? "confirmed" : "aging" };
  const [longitude, latitude] = project(
    p.longitude,
    p.latitude,
    p.ground_track_deg!,
    p.ground_speed_mps! * age,
  );
  return {
    ...base,
    longitude,
    latitude,
    positionState: "estimated",
    estimationSeconds: age,
  };
}
interface Transition {
  from: [number, number];
  startedAt: number;
}
export class MotionEngine {
  private confirmed = new Map<string, Position>();
  private displayed = new Map<string, RenderPosition>();
  private transitions = new Map<string, Transition>();
  private lastNow = 0;

  ingest(positions: Position[], now: number, animate: boolean) {
    const incoming = new Map(positions.map((p) => [p.identifier, p]));
    for (const id of this.confirmed.keys())
      if (!incoming.has(id)) {
        this.confirmed.delete(id);
        this.displayed.delete(id);
        this.transitions.delete(id);
      }
    for (const p of incoming.values()) {
      const prior = this.confirmed.get(p.identifier);
      // An older cache revision cannot roll back the displayed aircraft.
      if (prior && Date.parse(prior.observed_at) > Date.parse(p.observed_at))
        continue;
      const displayed = this.displayed.get(p.identifier);
      if (prior && prior.observed_at !== p.observed_at) {
        const correction = displayed
          ? distanceM(
              [displayed.longitude, displayed.latitude],
              [p.longitude, p.latitude],
            )
          : Infinity;
        if (
          animate &&
          displayed?.positionState === "estimated" &&
          correction <= 500
        )
          this.transitions.set(p.identifier, {
            from: [displayed.longitude, displayed.latitude],
            startedAt: now,
          });
        else this.transitions.delete(p.identifier);
      }
      this.confirmed.set(p.identifier, p);
    }
  }
  sample(
    now: number,
    settings: MotionSettings,
    reducedMotion = false,
    visible: (p: Position) => boolean = () => true,
  ): RenderPosition[] {
    // A large local clock jump invalidates visual reconciliation.
    if (now < this.lastNow || now - this.lastNow > 10000)
      this.transitions.clear();
    this.lastNow = now;
    const result: RenderPosition[] = [];
    for (const p of this.confirmed.values()) {
      const isVisible = visible(p);
      const render = positionAt(p, now, settings, reducedMotion || !isVisible);
      const transition = this.transitions.get(p.identifier);
      if (
        transition &&
        render.positionState === "estimated" &&
        !reducedMotion &&
        isVisible
      ) {
        const progress = Math.max(
          0,
          Math.min(1, (now - transition.startedAt) / 500),
        );
        if (
          progress < 1 &&
          distanceM(transition.from, [render.longitude, render.latitude]) <=
            1000
        ) {
          const delta =
            ((render.longitude - transition.from[0] + 540) % 360) - 180;
          render.longitude =
            ((transition.from[0] + delta * progress + 540) % 360) - 180;
          render.latitude =
            transition.from[1] +
            (render.latitude - transition.from[1]) * progress;
          render.reconciling = true;
        } else this.transitions.delete(p.identifier);
      } else if (transition) this.transitions.delete(p.identifier);
      // Offscreen aircraft retain their confirmed position until they become visible.
      const displayed = isVisible
        ? render
        : {
            ...render,
            longitude: p.longitude,
            latitude: p.latitude,
            positionState:
              render.positionState === "estimated"
                ? ("aging" as const)
                : render.positionState,
            estimationSeconds: 0,
          };
      this.displayed.set(p.identifier, displayed);
      result.push(displayed);
    }
    return result;
  }
  clear() {
    this.confirmed.clear();
    this.displayed.clear();
    this.transitions.clear();
  }
}
export const qualityFps = { low: 5, balanced: 15, high: 30 } as const;
