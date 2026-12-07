import { useQuery } from "@tanstack/react-query";
import { create } from "zustand";

export interface EarthquakeItem {
  kind: "earthquake";
  id: string;
  eventId: number;
  title: string;
  coordinates: [number, number];
  magnitude: number | null;
  occurredAt: string;
}

interface EventRecord {
  id: number;
  source_event_id: string;
  source_url: string;
  title: string;
  place: string | null;
  magnitude: number | null;
  depth_km: number | null;
  longitude: number;
  latitude: number;
  occurred_at: string;
  source_updated_at: string | null;
  first_observed_at: string;
  last_observed_at: string;
}

interface EventWindow {
  start: string;
  end: string;
}
interface EventPage {
  items: EventRecord[];
  total: number;
  limit: number;
  offset: number;
  window: EventWindow;
}
interface MapCollection {
  features: {
    id: number;
    geometry: { coordinates: [number, number] };
    properties: {
      title: string;
      magnitude: number | null;
      occurred_at: string;
    };
  }[];
  total: number;
  truncated: boolean;
}

export interface EventSummary {
  window: EventWindow;
  total: number;
  magnitude_bins: Record<
    "below_2" | "2_to_4" | "4_to_6" | "6_and_above" | "unknown",
    number
  >;
  first_matching_at: string | null;
  last_matching_at: string | null;
  depth_count: number;
  depth_mean_km: number | null;
  depth_min_km: number | null;
  depth_max_km: number | null;
}

export interface SourceStatus {
  state: "waiting" | "fresh" | "stale" | "paused";
  last_success_at: string | null;
  feed_generated_at: string | null;
  consecutive_failures: number;
  retained_count: number;
  first_retained_at: string | null;
  last_retained_at: string | null;
}

export const pageSize = 30;
export const ranges = {
  "24": "Past 24 hours",
  "168": "Past 7 days",
  "720": "Past 30 days",
} as const;
export type AtlasFilters = {
  range: keyof typeof ranges;
  q: string;
  min_magnitude: string;
  max_magnitude: string;
  min_depth: string;
  max_depth: string;
};

interface AtlasState {
  filters: AtlasFilters;
  page: number;
  apply: (filters: AtlasFilters) => void;
  setPage: (page: number) => void;
}

export const defaultFilters: AtlasFilters = {
  range: "24",
  q: "",
  min_magnitude: "",
  max_magnitude: "",
  min_depth: "",
  max_depth: "",
};
export const useAtlas = create<AtlasState>((set) => ({
  filters: defaultFilters,
  page: 0,
  apply: (filters) => set({ filters, page: 0 }),
  setPage: (page) => set({ page }),
}));

export function filterParams(filters: AtlasFilters, now: Date) {
  const { range, ...fields } = filters;
  const query = new URLSearchParams({
    start: new Date(now.getTime() - Number(range) * 3_600_000).toISOString(),
    end: now.toISOString(),
  });
  for (const [name, value] of Object.entries(fields))
    if (value.trim()) query.set(name, value.trim());
  return query;
}

async function read<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`/api/earthquakes${path}`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(8_000)]),
    cache: "no-store",
  });
  if (!response.ok)
    throw new Error(`ATLAS request failed (${response.status})`);
  return response.json() as Promise<T>;
}

function item(
  id: number,
  title: string,
  coordinates: [number, number],
  magnitude: number | null,
  occurredAt: string,
): EarthquakeItem {
  return {
    kind: "earthquake",
    id: `quake-${id}`,
    eventId: id,
    title,
    coordinates,
    magnitude,
    occurredAt,
  };
}

export function eventItem(event: EventRecord): EarthquakeItem {
  return item(
    event.id,
    event.title,
    [event.longitude, event.latitude],
    event.magnitude,
    event.occurred_at,
  );
}

export function useEarthquakes(enabled = true) {
  const filters = useAtlas((state) => state.filters);
  const page = useAtlas((state) => state.page);
  return useQuery({
    enabled,
    queryKey: ["earthquakes", filters, page],
    refetchInterval: 30_000,
    staleTime: 15_000,
    retry: false,
    queryFn: async ({ signal }) => {
      const query = filterParams(filters, new Date());
      const listParams = new URLSearchParams(query);
      listParams.set("offset", String(page * pageSize));
      listParams.set("limit", String(pageSize));
      const [list, map, summary] = await Promise.all([
        read<EventPage>(`?${listParams}`, signal),
        read<MapCollection>(`/geojson?${query}`, signal),
        read<EventSummary>(`/summary?${query}`, signal),
      ]);
      const markers = map.features.map((feature) =>
        item(
          feature.id,
          feature.properties.title,
          feature.geometry.coordinates,
          feature.properties.magnitude,
          feature.properties.occurred_at,
        ),
      );
      return { list, markers, truncated: map.truncated, summary };
    },
  });
}

export function useEarthquakeSource(enabled = true) {
  return useQuery({
    queryKey: ["earthquake-source"],
    enabled,
    queryFn: ({ signal }) => read<SourceStatus>("/source", signal),
    refetchInterval: 15_000,
    staleTime: 10_000,
    retry: false,
  });
}

export function useEarthquakeDetails(id: number) {
  return useQuery({
    queryKey: ["earthquake", id],
    queryFn: ({ signal }) => read<EventRecord>(`/${id}`, signal),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: false,
  });
}

const utc = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});

export function observedTime(value: string | null) {
  return value ? `${utc.format(new Date(value))} UTC` : "—";
}

export function usgsEventLink(value: string) {
  try {
    const url = new URL(value);
    if (
      url.origin === "https://earthquake.usgs.gov" &&
      !url.username &&
      !url.password &&
      url.pathname.startsWith("/earthquakes/eventpage/")
    )
      return url.href;
  } catch {
    /* An invalid source URL has no link. */
  }
  return undefined;
}
