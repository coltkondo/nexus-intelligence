import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  AtmosphereField,
  AtmosphereLayersResponse,
  AtmosphereQuality,
  SatelliteResponse,
} from "./atmosphere";
import type { StormCoverage, StormFrame, StormProduct } from "./timeline";

const BASE = "/api/storm";
const REQUEST_TIMEOUT_MS = 15_000;

export class StormApiError extends Error {
  readonly status: number | null;
  readonly code: "http" | "network" | "timeout" | "invalid_response";
  readonly retryAfterSeconds: number | null;

  constructor(
    message: string,
    options: {
      status?: number | null;
      code?: "http" | "network" | "timeout" | "invalid_response";
      retryAfterSeconds?: number | null;
    } = {},
  ) {
    super(message);
    this.name = "StormApiError";
    this.status = options.status ?? null;
    this.code = options.code ?? "http";
    this.retryAfterSeconds = options.retryAfterSeconds ?? null;
  }
}

function retryAfterSeconds(response: Response): number | null {
  const header = response.headers.get("Retry-After")?.trim();
  if (!header) return null;
  if (/^\d+$/.test(header)) {
    const seconds = Number(header);
    return Number.isFinite(seconds) ? Math.max(1, Math.min(seconds, 60)) : null;
  }
  const at = Date.parse(header);
  if (!Number.isFinite(at)) return null;
  return Math.max(1, Math.min(60, Math.ceil((at - Date.now()) / 1000)));
}

export function isRetryableStormError(error: unknown): boolean {
  return (
    error instanceof StormApiError &&
    (error.code === "network" ||
      error.code === "timeout" ||
      // A 429 is deliberately surfaced immediately. Automatically retrying it
      // would spend another provider request while the provider is throttling.
      (error.status !== null && error.status >= 500))
  );
}

function stormRetry(failureCount: number, error: unknown): boolean {
  return failureCount < 1 && isRetryableStormError(error);
}

function stormRetryDelay(error: unknown): number {
  if (error instanceof StormApiError && error.retryAfterSeconds != null) {
    return error.retryAfterSeconds * 1000;
  }
  return 750;
}

export interface StormSourceNotice {
  provider: string;
  name: string;
  homepage: string;
  attribution: string;
  license_name: string;
  license_url: string;
  documentation_url: string | null;
}

export interface StormIssue {
  provider: string;
  product: string;
  code: string;
  message: string;
  last_attempt_at: string | null;
  consecutive_failures: number;
}

export interface RasterFramesResponse {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  products: StormProduct[];
  frames: StormFrame[];
  truncated: boolean;
  sources: StormSourceNotice[];
  issues: StormIssue[];
}

export interface StormStatusResponse {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  partial: boolean;
  counts: {
    stations: number;
    observations: number;
    locations: number;
    forecast_runs: number;
    forecast_values: number;
    alerts_total: number;
    alerts_active: number;
    raster_products: number;
    raster_frames: number;
  };
  providers: {
    provider: string;
    product: string;
    state: "fresh" | "stale" | "failing" | "cooldown" | "never";
    last_success_at: string | null;
    last_attempt_at: string | null;
    consecutive_failures: number;
  }[];
  latest: Record<string, string | null>;
  issues: StormIssue[];
  attribution: StormSourceNotice[];
}

export interface StormObservation {
  observed_at: string;
  collected_at: string;
  text_description: string | null;
  temperature_c: number | null;
  dewpoint_c: number | null;
  relative_humidity_pct: number | null;
  wind_direction_deg: number | null;
  wind_speed_kmh: number | null;
  wind_gust_kmh: number | null;
  barometric_pressure_hpa: number | null;
  sea_level_pressure_hpa: number | null;
  visibility_m: number | null;
  wind_chill_c?: number | null;
  heat_index_c?: number | null;
  cloud_layers?: { amount?: string | null; base_m?: number | null }[];
}

export interface StormStation {
  id: number;
  provider: string;
  station_identifier: string;
  name: string;
  latitude: number;
  longitude: number;
  elevation_m: number | null;
  timezone: string | null;
  state_code: string | null;
  county: string | null;
  station_type: string | null;
  aviation_weather_linked: boolean;
  latest_observation: StormObservation | null;
  observation_age_seconds: number | null;
  distance_km?: number | null;
  stale?: boolean;
  incomplete?: boolean;
}

export interface StormStationsResponse {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  total: number;
  truncated: boolean;
  items: StormStation[];
}

export interface StormStationObservations {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  station: StormStation;
  hours: number;
  count: number;
  truncated: boolean;
  items: StormObservation[];
}

export interface StormLocation {
  slug: string;
  name: string;
  latitude: number;
  longitude: number;
  timezone: string;
  priority: number;
  enabled: boolean;
  origin: "config" | "user" | string;
  forecasts: Record<string, string | null>;
}

export interface StormLocationsResponse {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  items: StormLocation[];
}

export interface StormForecastValue {
  valid_at: string;
  valid_to: string | null;
  is_daytime: boolean | null;
  temperature_c: number | null;
  temperature_min_c: number | null;
  temperature_max_c: number | null;
  apparent_temperature_c: number | null;
  relative_humidity_pct: number | null;
  dewpoint_c: number | null;
  precipitation_mm: number | null;
  precipitation_probability_pct: number | null;
  wind_speed_kmh: number | null;
  wind_direction_deg: number | null;
  wind_gust_kmh: number | null;
  pressure_msl_hpa: number | null;
  surface_pressure_hpa: number | null;
  cloud_cover_pct: number | null;
  visibility_m: number | null;
  weather_code: number | null;
  short_forecast: string | null;
  sunrise_local: string | null;
  sunset_local: string | null;
}

export interface StormIntelSeries {
  provider: string;
  product: "hourly" | "daily";
  model: string | null;
  issued_at: string | null;
  recorded_at: string | null;
  fetched_at: string | null;
  age_seconds: number | null;
  timezone: string | null;
  items: StormForecastValue[];
}

export interface StormAlert {
  id: number;
  provider: string;
  provider_alert_id: string;
  event: string;
  headline: string | null;
  area_desc: string | null;
  severity: string | null;
  certainty: string | null;
  urgency: string | null;
  status: string | null;
  message_type: string | null;
  category: string | null;
  issuing_office: string | null;
  kind: "warning" | "watch" | "advisory" | "statement" | "other";
  display_priority: number;
  source_url: string | null;
  state: string;
  sent_at: string | null;
  effective_at: string | null;
  onset_at: string | null;
  expires_at: string | null;
  ends_at: string | null;
  last_seen_at: string;
  zones: string[];
  geometry_quality: "direct" | "zone_derived" | "zone_partial" | "none" | null;
  geometry_available: boolean;
  saved_locations: StormAlertLocation[];
}

export interface StormAlertLocation {
  slug: string;
  name: string;
  timezone: string;
  origin: string;
  latitude: number;
  longitude: number;
  geometry_quality: string;
}

export interface StormAlertReference {
  id: string | null;
  identifier: string | null;
  sender: string | null;
  sent: string | null;
}

export interface StormAlertVersion {
  id: number;
  event: string;
  headline: string | null;
  severity: string | null;
  status: string | null;
  message_type: string | null;
  sent_at: string | null;
  received_at: string;
  source_url: string | null;
  geometry_quality: string;
}

export interface StormRadarContext {
  provider: string;
  product: string;
  title: string;
  frame_time: string;
  attribution: string;
  homepage: string | null;
}

export interface StormAlertDetail extends StormAlert {
  description: string | null;
  instruction: string | null;
  response: string | null;
  sender_name: string | null;
  parameters: Record<string, unknown>;
  source_metadata: Record<string, unknown>;
  references: StormAlertReference[];
  history: StormAlertVersion[];
  geometry: GeoJSONGeometry | null;
  geometry_source: string | null;
  radar: StormRadarContext[];
  safety_notice: string;
  attribution: string;
}

export type GeoJSONGeometry = {
  type: "Polygon" | "MultiPolygon";
  coordinates: number[][][] | number[][][][];
};

export interface StormAlertFeatureProperties {
  id: number;
  provider: string;
  provider_alert_id: string;
  event: string;
  kind: string;
  severity: string | null;
  urgency: string | null;
  certainty: string | null;
  office: string | null;
  state: string;
  headline: string | null;
  area_desc: string | null;
  sent_at: string | null;
  expires_at: string | null;
  ends_at: string | null;
  geometry_quality: string;
  display_priority: number;
  expiring_soon: boolean;
  source_url: string | null;
}

export interface StormAlertFeature {
  type: "Feature";
  id: number;
  geometry: GeoJSONGeometry;
  properties: StormAlertFeatureProperties;
}

export interface StormAlertFeatureCollection {
  type: "FeatureCollection";
  generated_at: string;
  feed_state: "ok" | "degraded" | "unavailable";
  issues: StormIssue[];
  features: StormAlertFeature[];
}

export interface StormIntel {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  place: {
    kind: "location" | "point";
    name: string;
    latitude: number;
    longitude: number;
    timezone: string;
    timezone_label: string | null;
    slug: string | null;
  };
  observed: {
    station: StormStation | null;
    latest: StormObservation | null;
    history: StormObservation[];
    distance_km: number | null;
    stale: boolean;
    incomplete: boolean;
    note: string | null;
  };
  modeled: {
    provider: string;
    valid_at: string;
    value: StormForecastValue;
  } | null;
  hourly: StormIntelSeries | null;
  daily: StormIntelSeries | null;
  alerts: StormAlert[];
  nearby: StormStation[];
  sources: StormSourceNotice[];
  issues: StormIssue[];
  caveats: string[];
}

export interface StormGeocodeItem {
  id: number | null;
  name: string;
  admin1: string | null;
  country: string | null;
  country_code: string | null;
  latitude: number;
  longitude: number;
  timezone: string | null;
  population: number | null;
}

export interface StormGeocodeResponse {
  query: string;
  generated_at: string;
  items: StormGeocodeItem[];
  cached: boolean;
  source: StormSourceNotice;
}

export interface StormComparison {
  slug: string;
  name: string;
  latitude: number;
  longitude: number;
  timezone: string;
  priority: number;
  origin: string;
  enabled: boolean;
  observed_temperature_c: number | null;
  observed_text: string | null;
  observed_at: string | null;
  observed_age_seconds: number | null;
  observed_stale: boolean;
  station_identifier: string | null;
  station_name: string | null;
  station_distance_km: number | null;
  modeled_temperature_c: number | null;
  modeled_apparent_temperature_c: number | null;
  modeled_weather_code: number | null;
  modeled_at: string | null;
  modeled_provider: string | null;
  today_min_c: number | null;
  today_max_c: number | null;
  today_precipitation_probability_pct: number | null;
  today_weather_code: number | null;
  today_provider: string | null;
  alerts_active: number;
  state: "ok" | "degraded" | "unavailable";
}

export interface StormComparisons {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  items: StormComparison[];
  sources: StormSourceNotice[];
  issues: StormIssue[];
}

export interface StormForecastResponse {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  location: string;
  provider: string;
  product: "hourly" | "daily";
  values: StormForecastValue[];
  source: StormSourceNotice;
}

export interface StormSelectionInput {
  latitude: number;
  longitude: number;
  name?: string | null;
  timezone?: string | null;
}

export async function read<T>(path: string, signal?: AbortSignal): Promise<T> {
  const controller = new AbortController();
  let timedOut = false;
  const timeout = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, REQUEST_TIMEOUT_MS);
  const abort = () => controller.abort();
  if (signal?.aborted) controller.abort();
  else signal?.addEventListener("abort", abort, { once: true });

  try {
    const response = await fetch(`${BASE}${path}`, {
      signal: controller.signal,
      headers: { Accept: "application/json" },
    });

    if (!response.ok) {
      let detail = `HTTP ${response.status}`;
      try {
        const body = (await response.json()) as { detail?: unknown };
        if (typeof body.detail === "string") detail = body.detail;
      } catch {
        // A non-JSON error body keeps the status-only message.
      }
      const retryAfter = retryAfterSeconds(response);
      const message =
        response.status === 429
          ? retryAfter
            ? `Too many weather requests. Try again in ${retryAfter}s.`
            : "Too many weather requests. Try again shortly."
          : response.status >= 500
            ? "Weather data is temporarily unavailable. Radar playback is unaffected."
            : `STORM request failed: ${detail}`;
      throw new StormApiError(message, {
        status: response.status,
        retryAfterSeconds: retryAfter,
      });
    }

    try {
      return (await response.json()) as T;
    } catch {
      if (timedOut) {
        throw new StormApiError(
          "STORM request timed out. Radar playback is unaffected.",
          { code: "timeout" },
        );
      }
      throw new StormApiError(
        "Weather data was returned in an unexpected format. Radar playback is unaffected.",
        { status: response.status, code: "invalid_response" },
      );
    }
  } catch (error) {
    if (error instanceof StormApiError) throw error;
    if (timedOut) {
      throw new StormApiError(
        "STORM request timed out. Radar playback is unaffected.",
        { code: "timeout" },
      );
    }
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new StormApiError(
      "STORM data could not be reached. Radar playback is unaffected.",
      { code: "network" },
    );
  } finally {
    clearTimeout(timeout);
    signal?.removeEventListener("abort", abort);
  }
}

async function send<T>(
  path: string,
  method: "POST" | "PATCH" | "PUT" | "DELETE",
  body?: unknown,
): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    method,
    headers: {
      Accept: "application/json",
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") detail = payload.detail;
    } catch {
      // Keep the status-only message.
    }
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/**
 * One request returns the provider catalog and every stored frame for it, so
 * changing product or scrubbing never triggers another upstream request.
 */
export function useStormFrames(
  provider: string,
  hours: number,
  enabled = true,
) {
  return useQuery({
    queryKey: ["storm-frames", provider, hours],
    queryFn: ({ signal }) =>
      read<RasterFramesResponse>(
        `/radar/frames?provider=${provider}&hours=${hours}&limit=500`,
        signal,
      ),
    enabled: enabled && Boolean(provider),
    refetchInterval: 60_000,
    staleTime: 30_000,
    retry: 1,
  });
}

export function useStormStatus() {
  return useQuery({
    queryKey: ["storm-status"],
    queryFn: ({ signal }) => read<StormStatusResponse>("/status", signal),
    refetchInterval: 60_000,
    staleTime: 30_000,
    retry: 1,
  });
}

export function useStormLocations() {
  return useQuery({
    queryKey: ["storm-locations"],
    queryFn: ({ signal }) => read<StormLocationsResponse>("/locations", signal),
    staleTime: 60_000,
    retry: 1,
  });
}

export function useStormStations() {
  return useQuery({
    queryKey: ["storm-stations"],
    queryFn: ({ signal }) =>
      read<StormStationsResponse>("/stations?limit=500", signal),
    staleTime: 120_000,
    retry: 1,
  });
}

export function useStormStationObservations(identifier: string | null) {
  return useQuery({
    queryKey: ["storm-station-observations", identifier],
    queryFn: ({ signal }) =>
      read<StormStationObservations>(
        `/stations/${encodeURIComponent(identifier!)}/observations?hours=24&limit=500`,
        signal,
      ),
    enabled: Boolean(identifier),
    staleTime: 60_000,
    retry: 1,
  });
}

export function useStormLocationIntel(slug: string | null) {
  return useQuery({
    queryKey: ["storm-intel", "location", slug],
    queryFn: ({ signal }) =>
      read<StormIntel>(
        `/locations/${encodeURIComponent(slug!)}/summary`,
        signal,
      ),
    enabled: Boolean(slug),
    staleTime: 60_000,
    refetchInterval: 120_000,
    retry: stormRetry,
    retryDelay: stormRetryDelay,
  });
}

export function useStormPointIntel(selection: StormSelectionInput | null) {
  const latitude =
    selection === null ? null : Number(selection.latitude.toFixed(3));
  const longitude =
    selection === null ? null : Number(selection.longitude.toFixed(3));
  return useQuery({
    queryKey: [
      "storm-intel",
      "point",
      latitude,
      longitude,
      selection?.name ?? null,
    ],
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({
        latitude: String(latitude),
        longitude: String(longitude),
      });
      if (selection?.name) params.set("name", selection.name);
      if (selection?.timezone) params.set("timezone", selection.timezone);
      return read<StormIntel>(`/point?${params.toString()}`, signal);
    },
    enabled: latitude !== null && longitude !== null,
    staleTime: 300_000,
    retry: stormRetry,
    retryDelay: stormRetryDelay,
  });
}

export function useStormGeocode(query: string) {
  const text = query.trim();
  return useQuery({
    queryKey: ["storm-geocode", text.toLowerCase()],
    queryFn: ({ signal }) =>
      read<StormGeocodeResponse>(
        `/geocode?q=${encodeURIComponent(text)}&limit=6`,
        signal,
      ),
    enabled: text.length >= 2,
    staleTime: 86_400_000,
    retry: stormRetry,
    retryDelay: stormRetryDelay,
  });
}

export function useStormComparisons() {
  return useQuery({
    queryKey: ["storm-comparisons"],
    queryFn: ({ signal }) =>
      read<StormComparisons>("/locations/summaries", signal),
    staleTime: 60_000,
    refetchInterval: 120_000,
    retry: 1,
  });
}

function useInvalidateLocations() {
  const client = useQueryClient();
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: ["storm-locations"] }),
      client.invalidateQueries({ queryKey: ["storm-comparisons"] }),
      client.invalidateQueries({ queryKey: ["storm-intel"] }),
    ]);
}

export function useCreateStormLocation() {
  const invalidate = useInvalidateLocations();
  return useMutation({
    mutationFn: (input: {
      name: string;
      latitude: number;
      longitude: number;
      timezone: string;
    }) => send<StormLocation>("/locations", "POST", input),
    onSuccess: invalidate,
  });
}

export function useUpdateStormLocation() {
  const invalidate = useInvalidateLocations();
  return useMutation({
    mutationFn: (input: {
      slug: string;
      name?: string;
      enabled?: boolean;
      priority?: number;
    }) => {
      const { slug, ...body } = input;
      return send<void>(
        `/locations/${encodeURIComponent(slug)}`,
        "PATCH",
        body,
      );
    },
    onSuccess: invalidate,
  });
}

export function useDeleteStormLocation() {
  const invalidate = useInvalidateLocations();
  return useMutation({
    mutationFn: (slug: string) =>
      send<void>(`/locations/${encodeURIComponent(slug)}`, "DELETE"),
    onSuccess: invalidate,
  });
}

export function useReorderStormLocations() {
  const invalidate = useInvalidateLocations();
  return useMutation({
    mutationFn: (slugs: string[]) =>
      send<void>("/locations/order", "PUT", { slugs }),
    onSuccess: invalidate,
  });
}

export function useStormAlerts() {
  return useQuery({
    queryKey: ["storm-alerts"],
    queryFn: ({ signal }) =>
      read<{
        generated_at: string;
        state: "ok" | "degraded" | "unavailable";
        total: number;
        truncated: boolean;
        items: StormAlert[];
        issues: StormIssue[];
        safety_notice: string;
      }>("/alerts?active=false&limit=500&sort=priority", signal),
    refetchInterval: 60_000,
    staleTime: 30_000,
    retry: 1,
  });
}

export function useStormAlertDetail(id: number | null) {
  return useQuery({
    queryKey: ["storm-alert-detail", id],
    queryFn: ({ signal }) =>
      read<StormAlertDetail>(
        `/alerts/${encodeURIComponent(String(id!))}`,
        signal,
      ),
    enabled: id !== null,
    refetchInterval: 60_000,
    staleTime: 30_000,
    retry: 1,
  });
}

export function useStormAlertGeojson(enabled = true) {
  return useQuery({
    queryKey: ["storm-alert-geojson"],
    queryFn: ({ signal }) =>
      read<StormAlertFeatureCollection>(
        "/alerts/geojson?active=true&limit=500&sort=priority",
        signal,
      ),
    enabled,
    refetchInterval: 60_000,
    staleTime: 30_000,
    retry: 1,
  });
}

export function useAtmosphereLayers(enabled = true) {
  return useQuery({
    queryKey: ["storm-atmosphere-layers"],
    queryFn: ({ signal }) =>
      read<AtmosphereLayersResponse>("/atmosphere/layers", signal),
    enabled,
    staleTime: 300_000,
    retry: 1,
  });
}

export function useAtmosphereField(
  bbox: [number, number, number, number] | null,
  quality: AtmosphereQuality,
  enabled = true,
) {
  return useQuery({
    queryKey: ["storm-atmosphere-field", bbox?.join(",") ?? "none", quality],
    queryFn: ({ signal }) =>
      read<AtmosphereField>(
        `/atmosphere/field?bbox=${encodeURIComponent(bbox!.join(","))}&quality=${quality}`,
        signal,
      ),
    enabled: bbox !== null && enabled,
    staleTime: 300_000,
    refetchInterval: 600_000,
    retry: 1,
  });
}

export function useAtmosphereSatellite(enabled = true) {
  return useQuery({
    queryKey: ["storm-atmosphere-satellite"],
    queryFn: ({ signal }) =>
      read<SatelliteResponse>("/atmosphere/satellite", signal),
    enabled,
    staleTime: 120_000,
    refetchInterval: 300_000,
    retry: 1,
  });
}

export type { StormCoverage };
