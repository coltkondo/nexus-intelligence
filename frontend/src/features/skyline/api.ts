import { useCallback } from "react";
import { useQuery } from "@tanstack/react-query";
import { create } from "zustand";
import { motionDefaults, type MotionSettings } from "./motion";
import { persist } from "zustand/middleware";

export interface Position {
  identifier: string;
  callsign: string | null;
  aircraft_type: string | null;
  latitude: number;
  longitude: number;
  observed_at: string;
  collected_at: string;
  barometric_altitude_m: number | null;
  geometric_altitude_m: number | null;
  ground_speed_mps: number | null;
  ground_track_deg: number | null;
  vertical_rate_mps: number | null;
  on_ground: boolean | null;
  stale: boolean;
}
export interface Region {
  slug: string;
  name: string;
  latitude: number;
  longitude: number;
  radius_nm: number;
  freshness: string;
  last_success_at: string | null;
}
export interface Health {
  state: string;
  regions: Region[];
  last_success_at: string | null;
  quota_used: number;
  quota_limit: number;
  poll_interval_seconds: number;
  next_request_at?: string | null;
  cooldown_until?: string | null;
}
export interface AircraftMap {
  features: { properties: Position }[];
  total: number;
  truncated: boolean;
}
export interface HistoryPoint {
  collected_at: string;
  total: number;
  airborne: number;
  on_ground: number;
  ground_status_unknown: number;
  regions: number;
}
export interface TrafficHistory {
  region: string | null;
  hours: number;
  bucket_seconds: number | null;
  monitored_regions: number;
  points: HistoryPoint[];
  truncated: boolean;
}
export const defaults = {
  region: "",
  q: "",
  ground: "",
  freshness: "",
  type: "",
  min_altitude_m: "",
  max_altitude_m: "",
  min_speed_mps: "",
  max_speed_mps: "",
};
interface SkylineState extends MotionSettings {
  autoSync: boolean;
  refreshSeconds: number;
  filters: typeof defaults;
  selected: string | null;
  visible: boolean;
  labels: boolean;
  trails: boolean;
  airports: boolean;
  colored: boolean;
  follow: boolean;
  set: (value: Partial<Omit<SkylineState, "set">>) => void;
}
export const useSkyline = create<SkylineState>()(
  persist(
    (set) => ({
      ...motionDefaults,
      autoSync: true,
      refreshSeconds: 10,
      filters: defaults,
      selected: null,
      visible: true,
      labels: true,
      trails: true,
      airports: true,
      colored: false,
      follow: false,
      set,
    }),
    {
      name: "nexus-skyline-v1",
      partialize: ({
        visible,
        labels,
        trails,
        airports,
        colored,
        autoSync,
        refreshSeconds,
        estimatedMotion,
        showConfirmed,
        showIndicators,
        quality,
        maxAirborneSeconds,
        maxLowSeconds,
        lowAltitudeM,
      }) => ({
        visible,
        labels,
        trails,
        airports,
        colored,
        autoSync,
        refreshSeconds,
        estimatedMotion,
        showConfirmed,
        showIndicators,
        quality,
        maxAirborneSeconds,
        maxLowSeconds,
        lowAltitudeM,
      }),
    },
  ),
);
export async function read<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch("/api/skyline" + path, {
    cache: "no-store",
    signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
  });
  if (!response.ok)
    throw new Error("Aircraft cache unavailable (" + response.status + ")");
  return response.json();
}
// Type, ground status and freshness are applied to the cached snapshot in the
// browser, so they must not change the backend request or its cache key.
export function serverFilters(filters: typeof defaults) {
  return {
    region: filters.region,
    q: filters.q,
    min_altitude_m: filters.min_altitude_m,
    max_altitude_m: filters.max_altitude_m,
    min_speed_mps: filters.min_speed_mps,
    max_speed_mps: filters.max_speed_mps,
  };
}
export function useAircraft(enabled = true) {
  const filters = useSkyline((s) => s.filters);
  const select = useCallback(
    (data: AircraftMap) => ({
      ...data,
      positions: data.features
        .map((f) => f.properties)
        .filter(
          (p) =>
            (!filters.ground || String(p.on_ground) === filters.ground) &&
            (!filters.freshness || String(p.stale) === filters.freshness) &&
            (!filters.type || p.aircraft_type === filters.type),
        ),
    }),
    [filters],
  );
  const synchronization = useSynchronization();
  const request = serverFilters(filters);
  return useQuery({
    ...synchronization,
    queryKey: ["aircraft", request],
    enabled,
    retry: false,
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ limit: "1000" });
      for (const [key, value] of Object.entries(request))
        if (value) params.set(key, value);
      return read<AircraftMap>("/geojson?" + params, signal);
    },
    select,
  });
}
export function useHealth(enabled = true) {
  const synchronization = useSynchronization();
  return useQuery({
    ...synchronization,
    queryKey: ["aircraft-health"],
    enabled,
    queryFn: ({ signal }) => read<Health>("/source", signal),
    retry: false,
  });
}
export function useHistory(hours = 24) {
  const region = useSkyline((s) => s.filters.region);
  const synchronization = useSynchronization(6);
  return useQuery({
    ...synchronization,
    queryKey: ["aircraft-history", region, hours],
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({
        hours: String(hours),
        limit: "2000",
      });
      if (region) params.set("region", region);
      return read<TrafficHistory>("/history?" + params, signal);
    },
    retry: false,
  });
}
export function useTrail(identifier?: string | null) {
  const selected = useSkyline((s) => s.selected);
  const id = identifier === undefined ? selected : identifier;
  const synchronization = useSynchronization(3);
  return useQuery({
    ...synchronization,
    queryKey: ["aircraft-trail", id],
    enabled: !!id,
    queryFn: ({ signal }) =>
      read<{ points: Position[]; truncated: boolean }>(
        "/aircraft/" + encodeURIComponent(id!) + "/trail?hours=6&limit=1000",
        signal,
      ),
    select: normalizeTrail,
    retry: false,
  });
}
export function altitudeColor(value: number | null) {
  return value === null
    ? "#a0b0c1"
    : value < 3000
      ? "#83d7e4"
      : value < 9000
        ? "#80b8f2"
        : "#c6a2ec";
}
export function trailSegments(points: Position[]) {
  return points.slice(1).flatMap((p, i) =>
    Date.parse(p.observed_at) - Date.parse(points[i].observed_at) > 1200000 ||
    Math.abs(p.longitude - points[i].longitude) > 180
      ? []
      : [
          {
            type: "Feature" as const,
            properties: { color: altitudeColor(p.barometric_altitude_m) },
            geometry: {
              type: "LineString" as const,
              coordinates: [
                [points[i].longitude, points[i].latitude],
                [p.longitude, p.latitude],
              ],
            },
          },
        ],
  );
}
export const airports = [
  { id: "DCA", icao: "KDCA", coordinates: [-77.0377, 38.8521] },
  { id: "IAD", icao: "KIAD", coordinates: [-77.4558, 38.9445] },
  { id: "BWI", icao: "KBWI", coordinates: [-76.6683, 39.1754] },
  { id: "ATL", icao: "KATL", coordinates: [-84.4281, 33.6367] },
];

// Every refresh reads the local cache. Provider collection stays in the worker.
export function useSynchronization(multiplier = 1) {
  const autoSync = useSkyline((s) => s.autoSync);
  const seconds = useSkyline((s) => s.refreshSeconds);
  const interval =
    Math.max(5, Math.min(120, Number.isFinite(seconds) ? seconds : 10)) *
    1000 *
    multiplier;
  return {
    staleTime: interval / 2,
    refetchInterval: autoSync ? interval : (false as const),
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: autoSync ? ("always" as const) : false,
    refetchOnReconnect: autoSync ? ("always" as const) : false,
  };
}

export function normalizeTrail(data: {
  points: Position[];
  truncated: boolean;
}) {
  return {
    ...data,
    points: [
      ...new Map(
        data.points.map((point) => [point.observed_at, point]),
      ).values(),
    ]
      .filter((point) => Number.isFinite(Date.parse(point.observed_at)))
      .sort((a, b) => Date.parse(a.observed_at) - Date.parse(b.observed_at))
      .slice(-1000),
  };
}
