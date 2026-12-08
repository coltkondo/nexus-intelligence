import { useQuery } from "@tanstack/react-query";
import { create } from "zustand";
import { persist } from "zustand/middleware";
import { useSynchronization } from "./api";

/** Airport intelligence reads. The browser only ever reads the local API. */
export interface CloudLayer {
  cover: string;
  base_ft_agl: number | null;
  base_m_agl: number | null;
  type: string | null;
}
export interface AirportWeather {
  icao: string;
  provider: string;
  report_type: string;
  observation_time: string;
  report_time: string | null;
  collected_at: string;
  raw_text: string;
  is_correction: boolean;
  wind_direction_deg: number | null;
  wind_speed_kt: number | null;
  wind_speed_mps: number | null;
  wind_gust_kt: number | null;
  wind_gust_mps: number | null;
  wind_variable_from_deg: number | null;
  wind_variable_to_deg: number | null;
  visibility_sm: number | null;
  visibility_m: number | null;
  visibility_qualifier: string | null;
  temperature_c: number | null;
  temperature_f: number | null;
  dewpoint_c: number | null;
  dewpoint_f: number | null;
  altimeter_hpa: number | null;
  altimeter_inhg: number | null;
  sea_level_pressure_hpa: number | null;
  cloud_layers: CloudLayer[];
  ceiling_ft_agl: number | null;
  ceiling_m_agl: number | null;
  ceiling_basis:
    "cloud_layer" | "vertical_visibility" | "none_reported" | "unavailable";
  vertical_visibility_ft: number | null;
  weather_phenomena: string | null;
  flight_category: FlightCategory | null;
  flight_category_source: "provider" | "derived" | "insufficient" | null;
  flight_category_limitation: string | null;
  age_seconds: number;
  freshness: Freshness;
  source_metadata: Record<string, unknown>;
}
export type FlightCategory = "VFR" | "MVFR" | "IFR" | "LIFR";
export type Freshness = "recent" | "aging" | "stale" | "unknown";
export interface ProviderStatus {
  product: "metar" | "taf";
  provider: string;
  enabled: boolean;
  state: "paused" | "waiting" | "fresh" | "degraded" | "stale" | "cooldown";
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_valid_at: string | null;
  last_error: string | null;
  consecutive_failures: number;
  last_station_count: number | null;
  missing_stations: string[];
  cooldown_until: string | null;
  interval_seconds: number;
  retention_days: number;
}
export interface AirportCondition {
  icao: string;
  iata: string | null;
  name: string;
  municipality: string | null;
  country: string;
  latitude: number;
  longitude: number;
  elevation_m: number | null;
  timezone: string | null;
  airport_type: string;
  weather: AirportWeather | null;
  freshness: Freshness;
  age_seconds: number | null;
  nearby_aircraft: number | null;
  nearby_radius_nm: number;
  forecast: {
    issued_at: string;
    valid_to: string;
    status: "upcoming" | "valid" | "expired";
  } | null;
  weather_provider: ProviderStatus;
}
export interface AirportDetail extends AirportCondition {
  iso_region: string | null;
  scheduled_service: boolean;
  home_link: string | null;
  wikipedia_link: string | null;
  source: string;
  source_url: string;
  dataset_version: string;
  retrieved_at: string;
  runway_count: number;
  runways_with_geometry: number;
  traffic: Record<string, number | string | null>;
  updated_at: string;
}
export interface AirportList {
  items: AirportCondition[];
  radius_nm: number;
  generated_at: string;
  recent_minutes: number;
  stale_minutes: number;
  attribution: string;
  reference_attribution: string;
}
export interface ForecastPeriod {
  kind: "prevailing" | "tempo" | "becmg" | "prob";
  change: string | null;
  probability: number | null;
  from: string;
  to: string;
  status: "upcoming" | "active" | "ended";
  wind_direction_deg: number | null;
  wind_speed_kt: number | null;
  wind_gust_kt: number | null;
  visibility_sm: number | null;
  visibility_qualifier: string | null;
  clouds: CloudLayer[];
  ceiling_ft_agl: number | null;
  vertical_visibility_ft: number | null;
  weather: string | null;
  flight_category: FlightCategory | null;
  flight_category_source: "derived" | "insufficient" | null;
}
export interface Forecast {
  icao: string;
  provider: string;
  issued_at: string;
  valid_from: string;
  valid_to: string;
  collected_at: string;
  raw_text: string;
  is_amendment: boolean;
  is_correction: boolean;
  is_cancelled: boolean;
  status: "upcoming" | "valid" | "expired";
  periods: ForecastPeriod[];
  source_metadata: Record<string, unknown>;
  age_seconds: number;
}
export interface RunwayEnd {
  ident: string | null;
  latitude: number | null;
  longitude: number | null;
  elevation_m: number | null;
  heading_true_deg: number | null;
  displaced_threshold_m: number | null;
}
export interface RunwayWind {
  runway_id: number;
  designation: string;
  runway_end: string;
  heading_true_deg: number;
  headwind_kt: number | null;
  tailwind_kt: number | null;
  crosswind_kt: number | null;
  crosswind_side: "left" | "right" | null;
  gust_headwind_kt: number | null;
  gust_crosswind_kt: number | null;
  available: boolean;
  calm: boolean;
  variable: boolean;
  reason: string | null;
}
export interface Runway {
  id: number;
  designation: string;
  length_m: number | null;
  width_m: number | null;
  surface: string | null;
  lighted: boolean;
  closed: boolean;
  geometry_available: boolean;
  le: RunwayEnd;
  he: RunwayEnd;
  wind: RunwayWind[];
}
export interface Runways {
  icao: string;
  observation_time: string | null;
  observation_age_seconds: number | null;
  wind_reference: "true";
  wind_direction_deg: number | null;
  wind_speed_kt: number | null;
  wind_gust_kt: number | null;
  calm: boolean;
  variable: boolean;
  runways: Runway[];
  notes: string[];
}
export interface NearbyAircraft {
  identifier: string;
  callsign: string | null;
  aircraft_type: string | null;
  latitude: number;
  longitude: number;
  distance_nm: number;
  bearing_deg: number;
  barometric_altitude_m: number | null;
  geometric_altitude_m: number | null;
  ground_speed_mps: number | null;
  ground_track_deg: number | null;
  vertical_rate_mps: number | null;
  on_ground: boolean | null;
  observed_at: string;
  collected_at: string;
  age_seconds: number;
  stale: boolean;
  region: string | null;
}
export interface AirportTraffic {
  icao: string;
  radius_nm: number;
  generated_at: string;
  summary: {
    total: number;
    airborne: number;
    on_ground: number;
    ground_status_unknown: number;
    fresh: number;
    stale: number;
    radius_nm: number;
    observation_count: number;
    first_observed_at: string | null;
    last_observed_at: string | null;
  };
  aircraft: NearbyAircraft[];
  truncated: boolean;
  limit: number;
  offset: number;
  coverage: {
    last_attempt_at: string | null;
    last_success_at: string | null;
    latest_observation_at: string | null;
    monitored_regions: number;
    poll_interval_seconds: number;
    observation_count: number;
    distinct_aircraft: number;
    first_observed_at: string | null;
    last_observed_at: string | null;
  };
  attribution: string;
}
export interface TrafficBucket {
  bucket: string;
  unique_aircraft: number;
  observations: number;
  airborne_observations: number;
  airborne_aircraft: number;
  ground_aircraft: number;
  ground_unknown_aircraft: number;
}
export interface AirportTrafficHistory {
  icao: string;
  radius_nm: number;
  hours: number;
  bucket_seconds: number;
  points: TrafficBucket[];
  truncated: boolean;
  expected_buckets: number;
  empty_buckets: number;
  methodology: string;
  attribution: string;
}
export interface WeatherHistory {
  icao: string;
  hours: number;
  observation_count: number;
  points: {
    observation_time: string;
    report_type: string;
    temperature_c: number | null;
    dewpoint_c: number | null;
    wind_direction_deg: number | null;
    wind_speed_kt: number | null;
    wind_gust_kt: number | null;
    visibility_sm: number | null;
    ceiling_ft_agl: number | null;
    altimeter_hpa: number | null;
    flight_category: FlightCategory | null;
    flight_category_source: string | null;
  }[];
  truncated: boolean;
  attribution: string;
}
export interface InferenceCandidate {
  runway_id: number;
  designation: string;
  runway_end: string;
  heading_true_deg: number | null;
  supporting_observations: number;
  distinct_aircraft: number;
  points: number;
  first_observation_at: string;
  last_observation_at: string;
  temporal_coverage_seconds: number;
  max_gap_seconds: number;
  median_alignment_deg: number;
  median_cross_track_m: number;
  altitude_references: string[];
  evidence_quality: "insufficient" | "low" | "moderate" | "strong";
  explanation: string;
}
export interface RunwayInference {
  icao: string;
  methodology_version: string;
  generated_at: string;
  window: { hours: number; from: string; to: string };
  radius_nm: number;
  evidence_quality: "insufficient" | "low" | "moderate" | "strong";
  insufficient_reason: string | null;
  directional_inference: { supported: boolean; reason: string | null };
  observation_cadence: {
    median_gap_seconds: number | null;
    gap_count: number;
    supported: boolean;
    reason: string | null;
  };
  candidates: InferenceCandidate[];
  ambiguity: {
    ambiguous: boolean;
    note: string | null;
    candidate_runways: string[];
  };
  conflicts: Record<string, number>;
  closed_runways: string[];
  excluded_ground_observations: number;
  explanation: string;
  observations_considered: number;
  truncated: boolean;
}

async function readAirport<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch("/api/skyline" + path, {
    cache: "no-store",
    signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]),
  });
  if (!response.ok)
    throw new Error(
      "Airport intelligence unavailable (" + response.status + ")",
    );
  return response.json();
}

function useAirportQuery<T>(
  key: (string | number | null)[],
  path: string,
  synchronization: ReturnType<typeof useSynchronization>,
  enabled = true,
) {
  return useQuery({
    ...synchronization,
    queryKey: key,
    enabled,
    retry: false,
    queryFn: ({ signal }) => readAirport<T>(path, signal),
  });
}

export function useAirports(radiusNm = 10, enabled = true) {
  const synchronization = useSynchronization(12);
  return useAirportQuery<AirportList>(
    ["airports", radiusNm],
    "/airports?radius_nm=" + radiusNm,
    synchronization,
    enabled,
  );
}
export function useAirportDetail(icao: string | null) {
  const synchronization = useSynchronization(12);
  const radiusNm = useAirportPreferences((state) => state.radiusNm);
  return useAirportQuery<AirportDetail>(
    ["airport", icao, radiusNm],
    "/airports/" + encodeURIComponent(icao ?? "") + "?radius_nm=" + radiusNm,
    synchronization,
    !!icao,
  );
}
export function useAirportRunways(icao: string | null) {
  const synchronization = useSynchronization(12);
  return useAirportQuery<Runways>(
    ["airport-runways", icao],
    "/airports/" + encodeURIComponent(icao ?? "") + "/runways",
    synchronization,
    !!icao,
  );
}
export function useAirportForecast(icao: string | null) {
  const synchronization = useSynchronization(18);
  return useAirportQuery<Forecast>(
    ["airport-forecast", icao],
    "/airports/" + encodeURIComponent(icao ?? "") + "/forecast",
    synchronization,
    !!icao,
  );
}
export function useAirportWeatherHistory(icao: string | null, hours = 24) {
  const synchronization = useSynchronization(12);
  return useAirportQuery<WeatherHistory>(
    ["airport-weather-history", icao, hours],
    "/airports/" +
      encodeURIComponent(icao ?? "") +
      "/weather/history?hours=" +
      hours,
    synchronization,
    !!icao,
  );
}
export function useAirportTraffic(icao: string | null, radiusNm: number) {
  const synchronization = useSynchronization(2);
  return useAirportQuery<AirportTraffic>(
    ["airport-traffic", icao, radiusNm],
    "/airports/" +
      encodeURIComponent(icao ?? "") +
      "/traffic?radius_nm=" +
      radiusNm +
      "&limit=500",
    synchronization,
    !!icao,
  );
}
export function useAirportTrafficHistory(
  icao: string | null,
  radiusNm: number,
) {
  const synchronization = useSynchronization(12);
  return useAirportQuery<AirportTrafficHistory>(
    ["airport-traffic-history", icao, radiusNm],
    "/airports/" +
      encodeURIComponent(icao ?? "") +
      "/traffic/history?radius_nm=" +
      radiusNm +
      "&hours=24&bucket_seconds=3600",
    synchronization,
    !!icao,
  );
}
export function useRunwayInference(icao: string | null) {
  const synchronization = useSynchronization(12);
  return useAirportQuery<RunwayInference>(
    ["airport-inference", icao],
    "/airports/" + encodeURIComponent(icao ?? "") + "/runway-inference?hours=6",
    synchronization,
    !!icao,
  );
}
export function useAviationSources(enabled = true) {
  const synchronization = useSynchronization(12);
  return useAirportQuery<{
    reference: {
      source: string;
      source_url: string;
      dictionary_url: string | null;
      license: string;
      version: string;
      retrieved_at: string;
      airport_count: number;
      runway_count: number;
      updated_at: string;
    } | null;
    metar: ProviderStatus;
    taf: ProviderStatus;
    aircraft: {
      last_attempt_at: string | null;
      last_success_at: string | null;
      latest_observation_at: string | null;
      monitored_regions: number;
      poll_interval_seconds: number;
      provider: string;
      quota_used: number;
      quota_limit: number;
    };
    recent_minutes: number;
    stale_minutes: number;
    notes: string[];
  }>(["aviation-sources"], "/airports/sources", synchronization, enabled);
}

/** Client preferences only; account infrastructure is intentionally absent. */
interface AirportPreferences {
  favorites: string[];
  lastAirport: string | null;
  selectedAirport: string | null;
  selectedRunway: number | null;
  radiusNm: number;
  weatherMarkers: boolean;
  runwayGeometry: boolean;
  runwayLabels: boolean;
  nearbyCoverage: boolean;
  toggleFavorite: (icao: string) => void;
  set: (
    value: Partial<Omit<AirportPreferences, "set" | "toggleFavorite">>,
  ) => void;
}
export const useAirportPreferences = create<AirportPreferences>()(
  persist(
    (set) => ({
      favorites: [],
      lastAirport: null,
      selectedAirport: null,
      selectedRunway: null,
      radiusNm: 10,
      weatherMarkers: true,
      runwayGeometry: true,
      runwayLabels: true,
      nearbyCoverage: true,
      toggleFavorite: (icao) =>
        set((state) => ({
          favorites: state.favorites.includes(icao)
            ? state.favorites.filter((code) => code !== icao)
            : [...state.favorites, icao],
        })),
      set,
    }),
    {
      name: "nexus-airports-v1",
      partialize: ({
        favorites,
        lastAirport,
        radiusNm,
        weatherMarkers,
        runwayGeometry,
        runwayLabels,
        nearbyCoverage,
      }) => ({
        favorites,
        lastAirport,
        radiusNm,
        weatherMarkers,
        runwayGeometry,
        runwayLabels,
        nearbyCoverage,
      }),
      merge: (saved, current) => {
        const preferences = saved as Partial<AirportPreferences> | null;
        if (!preferences) return current;
        return {
          ...current,
          favorites: Array.isArray(preferences.favorites)
            ? preferences.favorites.filter(
                (code): code is string => typeof code === "string",
              )
            : [],
          lastAirport:
            typeof preferences.lastAirport === "string"
              ? preferences.lastAirport
              : null,
          selectedAirport:
            typeof preferences.lastAirport === "string"
              ? preferences.lastAirport
              : null,
          selectedRunway: null,
          radiusNm: [5, 10, 25, 50].includes(Number(preferences.radiusNm))
            ? Number(preferences.radiusNm)
            : 10,
          weatherMarkers: preferences.weatherMarkers !== false,
          runwayGeometry: preferences.runwayGeometry !== false,
          runwayLabels: preferences.runwayLabels !== false,
          nearbyCoverage: preferences.nearbyCoverage !== false,
        };
      },
    },
  ),
);

export const categoryColors: Record<FlightCategory, string> = {
  VFR: "#59c98b",
  MVFR: "#5fa8ff",
  IFR: "#f06b6b",
  LIFR: "#d47ad8",
};
export const categoryOrder: FlightCategory[] = ["VFR", "MVFR", "IFR", "LIFR"];
export function categoryColor(category: string | null | undefined) {
  return category && category in categoryColors
    ? categoryColors[category as FlightCategory]
    : "#8d9aa8";
}
export function categoryLabel(category: string | null | undefined) {
  return category || "Unknown";
}
export function freshnessLabel(freshness: Freshness) {
  return freshness === "recent"
    ? "Recent"
    : freshness === "aging"
      ? "Aging"
      : freshness === "stale"
        ? "Stale"
        : "Unknown";
}
export function formatAge(seconds: number | null | undefined) {
  if (seconds == null || !Number.isFinite(seconds)) return "Age unavailable";
  const value = Math.max(0, Math.floor(seconds));
  if (value < 90) return value + " s old";
  if (value < 5400) return Math.floor(value / 60) + " min old";
  if (value < 172800) return (value / 3600).toFixed(1) + " h old";
  return Math.floor(value / 86400) + " d old";
}
export function utcTime(value: string | null | undefined) {
  if (!value) return "Unavailable";
  const date = new Date(value);
  return Number.isFinite(date.valueOf())
    ? date.toISOString().slice(11, 16) + "Z"
    : "Unavailable";
}
export function utcDateTime(value: string | null | undefined) {
  if (!value) return "Unavailable";
  const date = new Date(value);
  if (!Number.isFinite(date.valueOf())) return "Unavailable";
  return date.toISOString().replace("T", " ").slice(0, 16) + "Z";
}
export function localDateTime(
  value: string | null | undefined,
  timezone: string | null,
) {
  if (!value || !timezone) return null;
  try {
    return new Intl.DateTimeFormat("en-GB", {
      timeZone: timezone,
      weekday: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(new Date(value));
  } catch {
    return null;
  }
}
export function windText(
  direction: number | null,
  speed: number | null,
  gust: number | null,
  calm = false,
  variable = false,
  unit = "kt",
) {
  if (calm || (speed !== null && speed === 0)) return "Calm";
  if (speed == null) return "Unavailable";
  const suffix = gust !== null && gust > speed ? " G " + round(gust) : "";
  if (variable || direction === null)
    return "VRB " + round(speed) + suffix + " " + unit;
  return (
    String(Math.round(direction)).padStart(3, "0") +
    "° " +
    round(speed) +
    suffix +
    " " +
    unit
  );
}
export function visibilityText(miles: number | null, qualifier: string | null) {
  if (miles == null) return "Unavailable";
  const prefix =
    qualifier === "greater_than" ? ">" : qualifier === "less_than" ? "<" : "";
  return prefix + round(miles, 2) + " SM";
}
export function temperatureText(
  celsius: number | null,
  fahrenheit: number | null,
) {
  if (celsius == null && fahrenheit == null) return "Unavailable";
  const c = celsius == null ? "?" : round(celsius, 1);
  const f = fahrenheit == null ? "?" : round(fahrenheit, 1);
  return c + " °C / " + f + " °F";
}
export function altimeterText(inhg: number | null, hpa: number | null) {
  if (inhg == null && hpa == null) return "Unavailable";
  return (
    (inhg == null ? "—" : round(inhg, 2) + " inHg") +
    " · " +
    (hpa == null ? "—" : round(hpa, 1) + " hPa")
  );
}
export function ceilingText(
  feet: number | null,
  basis: string | null,
  verticalFeet: number | null = null,
) {
  if (basis === "vertical_visibility" && verticalFeet != null)
    return round(verticalFeet) + " ft AGL (vertical visibility)";
  if (feet != null) return round(feet) + " ft AGL";
  if (verticalFeet != null)
    return round(verticalFeet) + " ft AGL (vertical visibility)";
  if (basis === "none_reported") return "No ceiling reported";
  return "Ceiling unavailable";
}
export function cloudText(layer: CloudLayer) {
  return (
    layer.cover +
    (layer.type ? " (" + layer.type + ")" : "") +
    (layer.base_ft_agl == null
      ? ""
      : " " + round(layer.base_ft_agl) + " ft AGL")
  );
}
export function statusTone(state: string) {
  return state === "fresh"
    ? "good"
    : state === "degraded" || state === "cooldown" || state === "stale"
      ? "warning"
      : "muted";
}
export function round(value: number, digits = 0) {
  return Number(value.toFixed(digits)).toString();
}

export interface SortableAirport {
  icao: string;
  name: string;
  category: FlightCategory | null;
  ageSeconds: number | null;
  freshness: Freshness;
  windSpeed: number | null;
  gust: number | null;
  visibility: number | null;
  ceiling: number | null;
  temperature: number | null;
  nearby: number | null;
  forecast: boolean;
  providerState: string;
}
export function comparisonRow(airport: AirportCondition): SortableAirport {
  return {
    icao: airport.icao,
    name: airport.name,
    category: airport.weather?.flight_category ?? null,
    ageSeconds: airport.age_seconds,
    freshness: airport.freshness,
    windSpeed: airport.weather?.wind_speed_kt ?? null,
    gust: airport.weather?.wind_gust_kt ?? null,
    visibility: airport.weather?.visibility_sm ?? null,
    ceiling: airport.weather?.ceiling_ft_agl ?? null,
    temperature: airport.weather?.temperature_c ?? null,
    nearby: airport.nearby_aircraft,
    forecast: !!airport.forecast && airport.forecast.status !== "expired",
    providerState: airport.weather_provider.state,
  };
}
export type ComparisonKey =
  | "icao"
  | "category"
  | "ageSeconds"
  | "windSpeed"
  | "gust"
  | "visibility"
  | "ceiling"
  | "temperature"
  | "nearby"
  | "forecast";
export function sortComparison(
  rows: SortableAirport[],
  key: ComparisonKey,
  direction: "asc" | "desc",
) {
  const rank: Record<string, number> = { LIFR: 0, IFR: 1, MVFR: 2, VFR: 3 };
  const value = (row: SortableAirport) =>
    key === "category"
      ? row.category
        ? rank[row.category]
        : -1
      : key === "icao"
        ? row.icao
        : (row[key] as number | boolean | null);
  return [...rows].sort((a, b) => {
    const left = value(a);
    const right = value(b);
    // Missing measurements sort last regardless of direction.
    if (left == null || left === false) return 1;
    if (right == null || right === false) return -1;
    const result =
      typeof left === "string" && typeof right === "string"
        ? left.localeCompare(right)
        : Number(left) - Number(right);
    return direction === "asc" ? result : -result;
  });
}

/** Closed geodesic ring for the selected airport's nearby-coverage radius. */
export function coverageCircle(
  latitude: number,
  longitude: number,
  radiusNm: number,
) {
  const coordinates: [number, number][] = [];
  for (let step = 0; step <= 64; step += 1)
    coordinates.push(
      destination(latitude, longitude, (step / 64) * 360, radiusNm * 1852),
    );
  return {
    type: "FeatureCollection" as const,
    features: [
      {
        type: "Feature" as const,
        properties: { radius_nm: radiusNm },
        geometry: { type: "Polygon" as const, coordinates: [coordinates] },
      },
    ],
  };
}

export function destination(
  latitude: number,
  longitude: number,
  bearingDeg: number,
  distanceM: number,
) {
  const radius = 6371008.8;
  const angular = distanceM / radius;
  const bearing = (bearingDeg * Math.PI) / 180;
  const lat1 = (latitude * Math.PI) / 180;
  const lon1 = (longitude * Math.PI) / 180;
  const lat2 = Math.asin(
    Math.sin(lat1) * Math.cos(angular) +
      Math.cos(lat1) * Math.sin(angular) * Math.cos(bearing),
  );
  const lon2 =
    lon1 +
    Math.atan2(
      Math.sin(bearing) * Math.sin(angular) * Math.cos(lat1),
      Math.cos(angular) - Math.sin(lat1) * Math.sin(lat2),
    );
  return [(lon2 * 180) / Math.PI, (lat2 * 180) / Math.PI] as [number, number];
}

export interface RunwayFeature {
  type: "Feature";
  id: string;
  properties: {
    runway_id: number;
    designation: string;
    closed: boolean;
    width_m: number | null;
    length_m: number | null;
    centerline: boolean;
  };
  geometry: { type: "LineString"; coordinates: [number, number][] };
}
export interface RunwayThresholdFeature {
  type: "Feature";
  properties: {
    runway_id: number;
    designation: string;
    end: string;
    displaced: boolean;
    closed: boolean;
  };
  geometry: { type: "Point"; coordinates: [number, number] };
}
export interface RunwayLabelFeature {
  type: "Feature";
  properties: {
    runway_id: number;
    designation: string;
    length_m: number | null;
    closed: boolean;
  };
  geometry: { type: "Point"; coordinates: [number, number] };
}
export function runwayFeatures(runways: Runway[]) {
  const lines: RunwayFeature[] = [];
  const thresholds: RunwayThresholdFeature[] = [];
  const labels: RunwayLabelFeature[] = [];
  for (const runway of runways) {
    const { le, he } = runway;
    if (
      le.latitude == null ||
      le.longitude == null ||
      he.latitude == null ||
      he.longitude == null
    )
      continue;
    const coordinates: [number, number][] = [
      [le.longitude, le.latitude],
      [he.longitude, he.latitude],
    ];
    lines.push({
      type: "Feature",
      id: "runway-" + runway.id,
      properties: {
        runway_id: runway.id,
        designation: runway.designation,
        closed: runway.closed,
        width_m: runway.width_m,
        length_m: runway.length_m,
        // A width is only drawn when the reference publishes one.
        centerline: runway.width_m == null,
      },
      geometry: { type: "LineString", coordinates },
    });
    for (const [end, ident] of [
      [le, le.ident],
      [he, he.ident],
    ] as const) {
      if (ident == null || end.latitude == null || end.longitude == null)
        continue;
      const displaced =
        end.displaced_threshold_m != null &&
        end.displaced_threshold_m > 0 &&
        end.heading_true_deg != null;
      const point = displaced
        ? destination(
            end.latitude,
            end.longitude,
            end.heading_true_deg!,
            end.displaced_threshold_m!,
          )
        : ([end.longitude, end.latitude] as [number, number]);
      thresholds.push({
        type: "Feature",
        properties: {
          runway_id: runway.id,
          designation: runway.designation,
          end: ident,
          displaced: !!displaced,
          closed: runway.closed,
        },
        geometry: { type: "Point", coordinates: point },
      });
    }
    labels.push({
      type: "Feature",
      properties: {
        runway_id: runway.id,
        designation: runway.designation,
        length_m: runway.length_m,
        closed: runway.closed,
      },
      geometry: {
        type: "Point",
        coordinates: [
          (le.longitude + he.longitude) / 2,
          (le.latitude + he.latitude) / 2,
        ],
      },
    });
  }
  return { lines, thresholds, labels };
}
export function airportFeatures(airports: AirportCondition[]) {
  return {
    type: "FeatureCollection" as const,
    features: airports.map((airport) => ({
      type: "Feature" as const,
      id: airport.icao,
      properties: {
        icao: airport.icao,
        name: airport.name,
        category: airport.weather?.flight_category ?? null,
        color: categoryColor(airport.weather?.flight_category),
        freshness: airport.freshness,
        nearby: airport.nearby_aircraft,
      },
      geometry: {
        type: "Point" as const,
        coordinates: [airport.longitude, airport.latitude],
      },
    })),
  };
}
export function externalLinks(detail: {
  icao: string;
  home_link: string | null;
}) {
  const links = [
    {
      label: "NOAA AWC observations",
      href:
        "https://aviationweather.gov/data/metar/?ids=" +
        encodeURIComponent(detail.icao),
      note: "Official provider source",
    },
    {
      label: "OurAirports reference",
      href:
        "https://ourairports.com/airports/" +
        encodeURIComponent(detail.icao) +
        "/",
      note: "Reference dataset provenance",
    },
    {
      label: "Search LiveATC",
      href:
        "https://www.liveatc.net/search?icao=" +
        encodeURIComponent(detail.icao),
      note: "External audio; feed availability is not verified by NEXUS",
    },
  ];
  if (detail.home_link && /^https?:\/\//i.test(detail.home_link))
    links.unshift({
      label: "Official airport website",
      href: detail.home_link,
      note: "Published by the airport operator",
    });
  return links;
}
