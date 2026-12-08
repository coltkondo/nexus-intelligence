/**
 * Module-neutral contracts for future NEXUS consumers (WATCHTOWER, ARCHIVE).
 * These are types only; ingestion stays with the owning module.
 */
export type NexusModule = "storm" | "skyline" | "atlas" | "overview";
export type ContractState = "ok" | "degraded" | "unavailable";
export type GeometryQuality =
  "direct" | "zone_derived" | "zone_partial" | "none";

export interface NormalizedGeoEvent {
  event_id: string;
  module: NexusModule;
  kind: string;
  title: string;
  latitude: number | null;
  longitude: number | null;
  geometry: { type: string; coordinates?: unknown } | null;
  geometry_quality: GeometryQuality | null;
  severity: string | null;
  started_at: string | null;
  ended_at: string | null;
  observed_at: string | null;
  source: string;
  source_url: string | null;
  attribution: string | null;
  attributes: Record<string, unknown>;
}

export interface WeatherAlertLifecycleEvent {
  alert_id: number;
  provider: string;
  provider_alert_id: string;
  event: string;
  lifecycle:
    "issued" | "updated" | "cancelled" | "withdrawn" | "expired" | "scheduled";
  occurred_at: string;
  severity: string | null;
  headline: string | null;
  source_url: string | null;
  geometry_quality: GeometryQuality | null;
}

export interface DataSourceHealth {
  module: NexusModule;
  provider: string;
  product: string;
  state: "fresh" | "stale" | "failing" | "cooldown" | "never" | "paused";
  last_success_at: string | null;
  last_attempt_at: string | null;
  stale_after_seconds: number | null;
  consecutive_failures: number;
  message: string | null;
  attribution: string | null;
}

export interface SavedLocationIntersection {
  slug: string;
  name: string;
  relation: "inside" | "nearby";
  distance_km: number | null;
  geometry_quality: GeometryQuality | null;
  alert_id: number | null;
}

export interface HistoricalWeatherQuery {
  bbox: [number, number, number, number];
  start: string;
  end: string;
  variables: string[];
  provider: string | null;
  product: string | null;
  resolution: string | null;
  max_samples: number;
}

export interface TimestampedMapLayer {
  id: string;
  module: NexusModule;
  label: string;
  kind: "raster" | "vector" | "alert" | "satellite" | "station";
  provider: string;
  product: string;
  classification: "observation" | "forecast" | "official_alert" | "derived";
  observed_at: string | null;
  valid_at: string | null;
  issued_at: string | null;
  generated_at: string;
  units: string | null;
  coverage: {
    west: number;
    south: number;
    east: number;
    north: number;
  } | null;
  display_resolution: string | null;
  state: ContractState;
  attribution: string | null;
  limitations: string[];
}

/** Shared layer identities used by STORM and SKYLINE. */
export const weatherLayerRegistry = [
  {
    id: "radar",
    label: "Radar reflectivity",
    module: "storm",
    kind: "raster",
    timestamp: "observed_at",
    source: "NOAA nowCOAST / IEM",
  },
  {
    id: "alerts",
    label: "Official alerts",
    module: "storm",
    kind: "alert",
    timestamp: "issued_at",
    source: "NOAA NWS",
  },
  {
    id: "satellite",
    label: "GOES-East satellite",
    module: "storm",
    kind: "satellite",
    timestamp: "observed_at",
    source: "NASA GIBS / NOAA GOES-East",
  },
  {
    id: "temperature",
    label: "Surface temperature",
    module: "storm",
    kind: "raster",
    timestamp: "valid_at",
    source: "Open-Meteo ECMWF IFS",
  },
] as const;

export type WeatherLayerId = (typeof weatherLayerRegistry)[number]["id"];
