import { useQuery } from "@tanstack/react-query";
import type { StormAlert, StormIssue, StormSourceNotice } from "./api";
import type { AirportWeather, Forecast } from "../skyline/airportData";
import type { StormStation } from "./api";

const BASE = "/api/storm";

export interface OverviewAlert {
  id: number;
  event: string;
  headline: string | null;
  severity: string | null;
  kind: string;
  sent_at: string | null;
  expires_at: string | null;
  geometry_quality: string | null;
  source_url: string | null;
}

export interface OverviewSavedLocation {
  slug: string;
  name: string;
  latitude: number;
  longitude: number;
  timezone: string;
  observed_temperature_c: number | null;
  observed_at: string | null;
  observed_stale: boolean;
  station_identifier: string | null;
  modeled_temperature_c: number | null;
  modeled_at: string | null;
  today_min_c: number | null;
  today_max_c: number | null;
  alerts_active: number;
  state: string;
}

export interface OverviewLayer {
  id: string;
  module: string;
  label: string;
  kind: string;
  provider: string;
  product: string;
  classification: string;
  observed_at: string | null;
  valid_at: string | null;
  issued_at: string | null;
  generated_at: string;
  units: string | null;
  state: string;
  attribution: string | null;
  limitations: string[];
}

export interface StormOverview {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  counts: Record<string, number>;
  providers: {
    provider: string;
    name: string;
    product: string;
    state: string;
    last_success_at: string | null;
    last_attempt_at: string | null;
    consecutive_failures: number;
    attribution: string;
  }[];
  latest_radar_at: string | null;
  latest_alert_sent_at: string | null;
  coverage: {
    west: number;
    south: number;
    east: number;
    north: number;
  } | null;
  coverage_label: string;
  significant_alerts: OverviewAlert[];
  saved_locations: OverviewSavedLocation[];
  layers: OverviewLayer[];
  issues: StormIssue[];
  storm_href: string;
  safety_notice: string;
}

export interface AircraftContext {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  aircraft: {
    identifier: string;
    callsign: string | null;
    aircraft_type: string | null;
    latitude: number;
    longitude: number;
    observed_at: string;
    collected_at: string;
    age_seconds: number;
    stale: boolean;
    on_ground: boolean | null;
    barometric_altitude_m: number | null;
    geometric_altitude_m: number | null;
    ground_speed_mps: number | null;
    ground_track_deg: number | null;
  };
  trail: {
    hours: number;
    count: number;
    truncated: boolean;
    points: {
      observed_at: string;
      longitude: number;
      latitude: number;
      barometric_altitude_m: number | null;
      ground_speed_mps: number | null;
      on_ground: boolean | null;
    }[];
  };
  alerts: {
    items: StormAlert[];
    radius_km: number;
    intersecting_count: number;
    nearby_count: number;
    geometry_unavailable_count: number;
    method: string;
  };
  airports: {
    items: {
      icao: string;
      name: string;
      municipality: string | null;
      latitude: number;
      longitude: number;
      elevation_m: number | null;
      distance_km: number;
      weather: AirportWeather | null;
      forecast: Forecast | null;
      weather_age_seconds: number | null;
      forecast_status: string | null;
    }[];
    radius_km: number;
    attribution: string;
  };
  surface_observation: {
    station: StormStation | null;
    radius_km: number;
    note: string;
  };
  surface_forecast: {
    location_slug: string | null;
    location_name: string | null;
    distance_km: number | null;
    timezone: string | null;
    provider: string | null;
    valid_at: string | null;
    temperature_c: number | null;
    apparent_temperature_c: number | null;
    wind_speed_kmh: number | null;
    wind_gust_kmh: number | null;
    precipitation_mm: number | null;
    precipitation_probability_pct: number | null;
    weather_code: number | null;
    note: string;
  };
  radar: RadarSection;
  altitude_note: string;
  caveats: string[];
  safety_notice: string;
  attribution: string;
}

export interface RadarSection {
  available: boolean;
  latest_frame_at: string | null;
  products: {
    provider: string;
    product: string;
    title: string;
    frame_time: string;
    attribution: string;
  }[];
  note: string;
}

export interface AirportContext {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  airport: {
    icao: string;
    name: string;
    municipality: string | null;
    latitude: number;
    longitude: number;
    elevation_m: number | null;
    distance_km: number;
    weather: AirportWeather | null;
    forecast: Forecast | null;
    weather_age_seconds: number | null;
    forecast_status: string | null;
  };
  official_aviation: {
    metar: AirportWeather | null;
    taf: Forecast | null;
    attribution: string;
    note: string;
  };
  alerts: AircraftContext["alerts"];
  station: AircraftContext["surface_observation"];
  forecast: AircraftContext["surface_forecast"];
  radar: RadarSection;
  storm_href: string;
  skyline_href: string;
  caveats: string[];
  safety_notice: string;
}

export interface Distribution {
  unit: string;
  sample_count: number;
  minimum: number | null;
  maximum: number | null;
  mean: number | null;
  p10: number | null;
  p50: number | null;
  p90: number | null;
  bins: { label: string; count: number }[];
}

export interface RegionAnalytics {
  generated_at: string;
  state: "ok" | "degraded" | "unavailable";
  region: { west: number; south: number; east: number; north: number };
  window: { start: string; end: string; hours: number; label: string };
  method: "station_based";
  alerts: {
    active_count: number;
    intersecting_region: number;
    by_event: { label: string; count: number }[];
    by_severity: { label: string; count: number }[];
    method: string;
  };
  stations: {
    stations_in_region: number;
    reporting_stations: number;
    latest_observation_at: string | null;
    temperature: Distribution | null;
    wind_speed: Distribution | null;
    pressure_trend: {
      hour: string;
      mean_hpa: number;
      sample_count: number;
    }[];
    method: string;
    note: string;
  };
  forecasts: {
    slug: string;
    name: string;
    latitude: number;
    longitude: number;
    timezone: string;
    station_identifier: string | null;
    station_distance_km: number | null;
    observed_temperature_c: number | null;
    observed_at: string | null;
    modeled_temperature_c: number | null;
    modeled_at: string | null;
    modeled_provider: string | null;
    today_min_c: number | null;
    today_max_c: number | null;
    today_precipitation_probability_pct: number | null;
    alerts_active: number;
    state: string;
  }[];
  saved_locations: unknown[];
  recent_alerts: {
    id: number;
    event: string;
    headline: string | null;
    severity: string | null;
    kind: string;
    sent_at: string | null;
    expires_at: string | null;
    state: string;
    geometry_quality: string | null;
    source_url: string | null;
  }[];
  alerts_without_geometry_in_scope: number;
  sources: StormSourceNotice[];
  issues: StormIssue[];
  caveats: string[];
}

async function read<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(12_000)]),
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // Keep the status-only message.
    }
    throw new Error(`STORM integration request failed: ${detail}`);
  }
  return (await response.json()) as T;
}

export function useStormOverview(enabled = true) {
  return useQuery({
    queryKey: ["storm-overview"],
    queryFn: ({ signal }) => read<StormOverview>("/overview", signal),
    enabled,
    staleTime: 60_000,
    refetchInterval: 120_000,
    retry: 1,
  });
}

export function useAircraftWeatherContext(
  identifier: string | null,
  enabled = true,
) {
  return useQuery({
    queryKey: ["storm-aircraft-context", identifier],
    queryFn: ({ signal }) =>
      read<AircraftContext>(
        `/aircraft/${encodeURIComponent(identifier!)}/context?radius_km=80`,
        signal,
      ),
    enabled: enabled && Boolean(identifier),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: 1,
  });
}

export function useAirportWeatherContext(icao: string | null, enabled = true) {
  return useQuery({
    queryKey: ["storm-airport-context", icao],
    queryFn: ({ signal }) =>
      read<AirportContext>(
        `/airports/${encodeURIComponent(icao!)}/context`,
        signal,
      ),
    enabled: enabled && Boolean(icao),
    staleTime: 60_000,
    refetchInterval: 120_000,
    retry: 1,
  });
}

export function useRegionAnalytics(
  bbox: [number, number, number, number] | null,
  hours: number,
  enabled = true,
) {
  return useQuery({
    queryKey: [
      "storm-region-analytics",
      bbox ? bbox.map((value) => value.toFixed(2)).join(",") : "none",
      hours,
    ],
    queryFn: ({ signal }) =>
      read<RegionAnalytics>(
        `/analytics/region?bbox=${encodeURIComponent(bbox!.join(","))}&hours=${hours}`,
        signal,
      ),
    enabled: enabled && bbox !== null,
    staleTime: 60_000,
    retry: 1,
  });
}
