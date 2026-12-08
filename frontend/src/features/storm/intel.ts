import type { StormForecastValue, StormObservation } from "./api";

export type StormUnits = "metric" | "imperial";

const COMPASS = [
  "N",
  "NNE",
  "NE",
  "ENE",
  "E",
  "ESE",
  "SE",
  "SSE",
  "S",
  "SSW",
  "SW",
  "WSW",
  "W",
  "WNW",
  "NW",
  "NNW",
];

export function directionLabel(degrees: number | null | undefined): string {
  if (degrees == null || !Number.isFinite(degrees)) return "—";
  const index = Math.round((((degrees % 360) + 360) % 360) / 22.5) % 16;
  return COMPASS[index];
}

export function temperature(c: number | null | undefined, units: StormUnits) {
  if (c == null || !Number.isFinite(c)) return null;
  return units === "imperial" ? (c * 9) / 5 + 32 : c;
}

export function temperatureText(
  c: number | null | undefined,
  units: StormUnits,
  digits = 0,
) {
  const value = temperature(c, units);
  if (value == null) return "—";
  const rounded = Number(value.toFixed(digits));
  const display = Object.is(rounded, -0) ? "0" : rounded.toFixed(digits);
  return `${display}°${units === "imperial" ? "F" : "C"}`;
}

export function temperatureValue(
  c: number | null | undefined,
  units: StormUnits,
) {
  return temperature(c, units);
}

export function speed(kmh: number | null | undefined, units: StormUnits) {
  if (kmh == null || !Number.isFinite(kmh)) return null;
  return units === "imperial" ? kmh / 1.609344 : kmh;
}

export function speedText(
  kmh: number | null | undefined,
  units: StormUnits,
  digits = 0,
) {
  const value = speed(kmh, units);
  return value == null
    ? "—"
    : `${value.toFixed(digits)} ${units === "imperial" ? "mph" : "km/h"}`;
}

export function precipitation(
  mm: number | null | undefined,
  units: StormUnits,
) {
  if (mm == null || !Number.isFinite(mm)) return null;
  return units === "imperial" ? mm / 25.4 : mm;
}

export function precipitationText(
  mm: number | null | undefined,
  units: StormUnits,
) {
  const value = precipitation(mm, units);
  if (value == null) return "—";
  return units === "imperial"
    ? `${value.toFixed(2)} in`
    : `${value.toFixed(value >= 10 ? 0 : 1)} mm`;
}

export function pressure(hpa: number | null | undefined, units: StormUnits) {
  if (hpa == null || !Number.isFinite(hpa)) return null;
  return units === "imperial" ? hpa * 0.02953 : hpa;
}

export function pressureText(
  hpa: number | null | undefined,
  units: StormUnits,
  digits = 0,
) {
  const value = pressure(hpa, units);
  return value == null
    ? "—"
    : `${value.toFixed(digits)} ${units === "imperial" ? "inHg" : "hPa"}`;
}

export function visibility(
  meters: number | null | undefined,
  units: StormUnits,
) {
  if (meters == null || !Number.isFinite(meters)) return null;
  return units === "imperial" ? meters / 1609.344 : meters / 1000;
}

export function visibilityText(
  meters: number | null | undefined,
  units: StormUnits,
) {
  const value = visibility(meters, units);
  return value == null
    ? "—"
    : `${value.toFixed(value >= 10 ? 0 : 1)} ${units === "imperial" ? "mi" : "km"}`;
}

export function distanceText(km: number | null | undefined, units: StormUnits) {
  if (km == null || !Number.isFinite(km)) return "—";
  return units === "imperial"
    ? `${(km / 1.609344).toFixed(0)} mi`
    : `${km.toFixed(km < 10 ? 1 : 0)} km`;
}

export function coordinate(
  value: number,
  positive: string,
  negative: string,
): string {
  return `${Math.abs(value).toFixed(2)}° ${value >= 0 ? positive : negative}`;
}

export function localParts(
  iso: string,
  timezone: string,
  options: Intl.DateTimeFormatOptions,
): string {
  try {
    return new Intl.DateTimeFormat("en-US", {
      ...options,
      timeZone: timezone,
    }).format(new Date(iso));
  } catch {
    return new Intl.DateTimeFormat("en-US", {
      ...options,
      timeZone: "UTC",
    }).format(new Date(iso));
  }
}

export function localTime(iso: string, timezone: string, seconds = false) {
  return localParts(iso, timezone, {
    hour: "numeric",
    minute: "2-digit",
    ...(seconds ? { second: "2-digit" } : {}),
    hour12: true,
  });
}

export function localDay(iso: string, timezone: string) {
  return localParts(iso, timezone, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

export function localDateKey(iso: string, timezone: string) {
  return localParts(iso, timezone, {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
}

export function localStamp(iso: string, timezone: string) {
  return `${localDay(iso, timezone)} · ${localTime(iso, timezone)}`;
}

export function timezoneLabel(timezone: string, label?: string | null): string {
  if (label) return `${label} · ${timezone}`;
  return timezone;
}

export function ageText(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return "age unknown";
  if (seconds < 90) return "just now";
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 86_400) return `${(seconds / 3600).toFixed(1)} h ago`;
  return `${Math.round(seconds / 86_400)} d ago`;
}

export function wallClock(value: string | null | undefined): string {
  if (!value || !/^\d{2}:\d{2}$/.test(value)) return "—";
  const [hour, minute] = value.split(":").map(Number);
  const suffix = hour >= 12 ? "PM" : "AM";
  const display = hour % 12 === 0 ? 12 : hour % 12;
  return `${display}:${String(minute).padStart(2, "0")} ${suffix}`;
}

const WMO: Record<number, { label: string; kind: WeatherKind }> = {
  0: { label: "Clear sky", kind: "clear" },
  1: { label: "Mainly clear", kind: "mostly-clear" },
  2: { label: "Partly cloudy", kind: "partly" },
  3: { label: "Overcast", kind: "cloud" },
  45: { label: "Fog", kind: "fog" },
  48: { label: "Depositing rime fog", kind: "fog" },
  51: { label: "Light drizzle", kind: "drizzle" },
  53: { label: "Drizzle", kind: "drizzle" },
  55: { label: "Dense drizzle", kind: "drizzle" },
  56: { label: "Freezing drizzle", kind: "sleet" },
  57: { label: "Dense freezing drizzle", kind: "sleet" },
  61: { label: "Light rain", kind: "rain" },
  63: { label: "Rain", kind: "rain" },
  65: { label: "Heavy rain", kind: "rain" },
  66: { label: "Freezing rain", kind: "sleet" },
  67: { label: "Heavy freezing rain", kind: "sleet" },
  71: { label: "Light snow", kind: "snow" },
  73: { label: "Snow", kind: "snow" },
  75: { label: "Heavy snow", kind: "snow" },
  77: { label: "Snow grains", kind: "snow" },
  80: { label: "Light showers", kind: "rain" },
  81: { label: "Showers", kind: "rain" },
  82: { label: "Violent showers", kind: "rain" },
  85: { label: "Snow showers", kind: "snow" },
  86: { label: "Heavy snow showers", kind: "snow" },
  95: { label: "Thunderstorm", kind: "storm" },
  96: { label: "Thunderstorm with hail", kind: "storm" },
  99: { label: "Severe thunderstorm with hail", kind: "storm" },
};

export type WeatherKind =
  | "clear"
  | "mostly-clear"
  | "partly"
  | "cloud"
  | "fog"
  | "drizzle"
  | "rain"
  | "sleet"
  | "snow"
  | "storm";

export function weatherLabel(
  code: number | null | undefined,
  fallback?: string | null,
): string {
  if (fallback && fallback.trim()) return fallback;
  if (code == null) return "No condition reported";
  return WMO[code]?.label ?? `WMO code ${code}`;
}

export function weatherKind(
  code: number | null | undefined,
  text?: string | null,
): WeatherKind {
  if (code != null && WMO[code]) return WMO[code].kind;
  const phrase = (text ?? "").toLowerCase();
  if (/(thunder|t-storm)/.test(phrase)) return "storm";
  if (/(snow|flurr|blizzard|ice)/.test(phrase)) return "snow";
  if (/(sleet|freezing rain|hail)/.test(phrase)) return "sleet";
  if (/(rain|shower|drizzle)/.test(phrase)) return "rain";
  if (/(fog|mist|haze)/.test(phrase)) return "fog";
  if (/partly|mostly sunny|mostly clear/.test(phrase)) return "partly";
  if (/(cloud|overcast)/.test(phrase)) return "cloud";
  return "clear";
}

export function observedPressure(observation: StormObservation | null): {
  value: number | null;
  type: "MSL" | "station" | null;
} {
  if (!observation) return { value: null, type: null };
  if (observation.sea_level_pressure_hpa != null)
    return { value: observation.sea_level_pressure_hpa, type: "MSL" };
  if (observation.barometric_pressure_hpa != null)
    return { value: observation.barometric_pressure_hpa, type: "station" };
  return { value: null, type: null };
}

export function conditionText(
  value: StormForecastValue | null | undefined,
): string {
  if (!value) return "No forecast";
  return weatherLabel(value.weather_code, value.short_forecast);
}

export function isDayLabel(value: StormForecastValue): string {
  return value.is_daytime === false ? "Night" : "Day";
}

export function todayKey(timezone: string): string {
  return localDateKey(new Date().toISOString(), timezone);
}

export function dayHeading(
  iso: string,
  timezone: string,
): { label: string; weekday: string; today: boolean } {
  const key = localDateKey(iso, timezone);
  const nowKey = todayKey(timezone);
  const tomorrow = localDateKey(
    new Date(Date.now() + 86_400_000).toISOString(),
    timezone,
  );
  const weekday = localParts(iso, timezone, { weekday: "long" });
  return {
    label: localParts(iso, timezone, { month: "short", day: "numeric" }),
    weekday: key === nowKey ? "Today" : key === tomorrow ? "Tomorrow" : weekday,
    today: key === nowKey,
  };
}

export function unitCaption(units: StormUnits): string {
  return units === "imperial"
    ? "°F · mph · inHg · mi · in"
    : "°C · km/h · hPa · km · mm";
}

export function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}
