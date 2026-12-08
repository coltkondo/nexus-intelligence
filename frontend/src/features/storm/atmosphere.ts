export type AtmosphereState = "ok" | "degraded" | "unavailable";
export type AtmosphereQuality = "low" | "balanced" | "high";
export type AtmosphereLayerKind = "vector" | "scalar" | "raster";
export type SatelliteId = "geocolor" | "clean_ir" | "visible";

export interface AtmosphereSource {
  provider: string;
  name: string;
  homepage: string;
  attribution: string;
  license_name: string;
  license_url: string;
  documentation_url: string | null;
}

export interface AtmosphereIssue {
  provider: string;
  product: string;
  code: string;
  message: string;
}

export interface AtmosphereLegendStop {
  value: number;
  label: string;
  color: string;
}

export interface AtmosphereLegend {
  title: string;
  unit: string;
  stops: AtmosphereLegendStop[];
  note: string;
}

export interface AtmosphereLayer {
  id: string;
  name: string;
  kind: AtmosphereLayerKind;
  provider: string;
  product: string;
  variable: string | null;
  units: string;
  coverage: { west: number; south: number; east: number; north: number } | null;
  coverage_label: string;
  spatial_resolution: string;
  source_resolution_deg: number | null;
  night_usable: boolean | null;
  classification: "forecast" | "satellite_observation";
  time_control: "forecast_hour" | "satellite_frame";
  legend: AtmosphereLegend | null;
  default_opacity: number;
  available: boolean;
  caveat: string;
}

export interface AtmosphereLayersResponse {
  generated_at: string;
  state: AtmosphereState;
  items: AtmosphereLayer[];
  sources: AtmosphereSource[];
  issues: AtmosphereIssue[];
}

export type AtmosphereValues = Record<string, (number | null)[]>;

export interface AtmosphereSample {
  latitude: number;
  longitude: number;
  elevation_m: number | null;
  values: AtmosphereValues;
}

export interface AtmosphereField {
  generated_at: string;
  fetched_at: string;
  state: AtmosphereState;
  stale: boolean;
  cached: boolean;
  provider: string;
  product: string;
  model: string;
  classification: "forecast";
  issued_at: string | null;
  time_basis: string;
  forecast_hours: number;
  bbox: [number, number, number, number];
  nx: number;
  ny: number;
  sample_count: number;
  source_resolution_deg: number;
  spacing_lon_deg: number;
  spacing_lat_deg: number;
  valid_times: string[];
  samples: AtmosphereSample[];
  source: AtmosphereSource;
  issues: AtmosphereIssue[];
  caveat: string;
}

export interface SatelliteProduct {
  id: SatelliteId;
  name: string;
  provider: string;
  product: string;
  classification: "satellite_observation";
  coverage_label: string;
  spatial_resolution: string;
  max_zoom: number;
  temporal_support: string;
  night_usable: boolean;
  attribution: string;
  state: AtmosphereState;
  latest_time: string | null;
  frames: string[];
  issues: AtmosphereIssue[];
}

export interface SatelliteResponse {
  generated_at: string;
  fetched_at: string;
  state: AtmosphereState;
  cached: boolean;
  products: SatelliteProduct[];
  source: AtmosphereSource;
  issues: AtmosphereIssue[];
  caveat: string;
}

export interface AtmosphereInspection {
  latitude: number;
  longitude: number;
  sampleLatitude: number;
  sampleLongitude: number;
  distanceKm: number;
  time: string;
  values: Record<string, number | null>;
}

export const sampledLayerIds = [
  "wind",
  "temperature",
  "pressure_msl",
  "surface_pressure",
  "precipitation",
  "cloud_cover",
  "humidity",
  "wind_gusts",
] as const;

export const satelliteProductIds: SatelliteId[] = [
  "geocolor",
  "clean_ir",
  "visible",
];

export const satelliteLayerIds = [
  "satellite_geocolor",
  "satellite_clean_ir",
  "satellite_visible",
] as const;

export function satelliteProductId(layerId: string | null | undefined) {
  if (!layerId?.startsWith("satellite_")) return null;
  const product = layerId.slice("satellite_".length) as SatelliteId;
  return satelliteProductIds.includes(product) ? product : null;
}

export function layerIsSatellite(layer: AtmosphereLayer | undefined) {
  return layer?.kind === "raster";
}

export function nearestTimeIndex(times: string[], selected: string | null) {
  if (!times.length) return 0;
  if (!selected) return 0;
  const target = Date.parse(selected);
  if (!Number.isFinite(target)) return 0;
  let best = 0;
  let bestDelta = Number.POSITIVE_INFINITY;
  times.forEach((time, index) => {
    const delta = Math.abs(Date.parse(time) - target);
    if (delta < bestDelta) {
      best = index;
      bestDelta = delta;
    }
  });
  return best;
}

export function nearestSample(
  field: AtmosphereField,
  latitude: number,
  longitude: number,
): AtmosphereSample | null {
  let best: AtmosphereSample | null = null;
  let bestDistance = Number.POSITIVE_INFINITY;
  for (const sample of field.samples) {
    const dLat = sample.latitude - latitude;
    const dLon =
      ((((sample.longitude - longitude + 540) % 360) - 180) * Math.PI) / 180;
    const distance =
      dLat * dLat + (dLon * Math.cos((latitude * Math.PI) / 180)) ** 2;
    if (distance < bestDistance) {
      best = sample;
      bestDistance = distance;
    }
  }
  return best;
}

export function sampleDistanceKm(
  latitude: number,
  longitude: number,
  sample: AtmosphereSample,
) {
  const radius = 6371;
  const toRad = (value: number) => (value * Math.PI) / 180;
  const dLat = toRad(sample.latitude - latitude);
  const dLon = toRad(sample.longitude - longitude);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(latitude)) *
      Math.cos(toRad(sample.latitude)) *
      Math.sin(dLon / 2) ** 2;
  return 2 * radius * Math.asin(Math.min(1, Math.sqrt(a)));
}

export function inspectField(
  field: AtmosphereField,
  timeIndex: number,
  latitude: number,
  longitude: number,
): AtmosphereInspection | null {
  const sample = nearestSample(field, latitude, longitude);
  const time = field.valid_times[timeIndex];
  if (!sample || !time) return null;
  return {
    latitude,
    longitude,
    sampleLatitude: sample.latitude,
    sampleLongitude: sample.longitude,
    distanceKm: sampleDistanceKm(latitude, longitude, sample),
    time,
    values: Object.fromEntries(
      Object.keys(sample.values).map((key) => [
        key,
        sample.values[key][timeIndex] ?? null,
      ]),
    ),
  };
}

export function bilinearSample(
  values: (number | null)[],
  nx: number,
  ny: number,
  x: number,
  y: number,
) {
  if (nx < 2 || ny < 2 || values.length < nx * ny) return null;
  const col = Math.min(nx - 2, Math.max(0, Math.floor(x)));
  const row = Math.min(ny - 2, Math.max(0, Math.floor(y)));
  const fx = x - col;
  const fy = y - row;
  const sw = values[row * nx + col];
  const se = values[row * nx + col + 1];
  const nw = values[(row + 1) * nx + col];
  const ne = values[(row + 1) * nx + col + 1];
  if (sw === null || se === null || nw === null || ne === null) return null;
  const south = sw + (se - sw) * fx;
  const north = nw + (ne - nw) * fx;
  return south + (north - south) * fy;
}

export function sampleValue(
  field: AtmosphereField,
  timeIndex: number,
  variable: string,
  sampleIndex: number,
) {
  return field.samples[sampleIndex]?.values[variable]?.[timeIndex] ?? null;
}

export function fieldRange(
  field: AtmosphereField,
  timeIndex: number,
  variable: string,
) {
  let min = Number.POSITIVE_INFINITY;
  let max = Number.NEGATIVE_INFINITY;
  for (const sample of field.samples) {
    const value = sample.values[variable]?.[timeIndex];
    if (value === null || value === undefined) continue;
    min = Math.min(min, value);
    max = Math.max(max, value);
  }
  return Number.isFinite(min) && Number.isFinite(max) ? { min, max } : null;
}

export function temperatureDisplay(value: number | null, fahrenheit: boolean) {
  if (value === null) return null;
  return fahrenheit ? (value * 9) / 5 + 32 : value;
}

export function pressureDisplay(value: number | null, inHg: boolean) {
  if (value === null) return null;
  return inHg ? value * 0.0295299830714 : value;
}

export function speedDisplay(value: number | null, imperial: boolean) {
  if (value === null) return null;
  return imperial ? value * 2.2369362921 : value;
}

export function windTravelBearing(directionFromDegrees: number) {
  const normalized = ((directionFromDegrees % 360) + 360) % 360;
  return (normalized + 180) % 360;
}

export function destination(
  longitude: number,
  latitude: number,
  bearingDegrees: number,
  distanceDegrees: number,
) {
  const radians = (bearingDegrees * Math.PI) / 180;
  const lat = latitude + Math.cos(radians) * distanceDegrees;
  const lon =
    longitude +
    (Math.sin(radians) * distanceDegrees) /
      Math.max(0.2, Math.cos((latitude * Math.PI) / 180));
  return {
    longitude: ((((lon + 180) % 360) + 360) % 360) - 180,
    latitude: Math.max(-85, Math.min(85, lat)),
  };
}

export interface WindVector {
  type: "Feature";
  geometry: { type: "LineString"; coordinates: [number, number][] };
  properties: {
    speed: number;
    direction: number;
    bearing: number;
    sample: number;
  };
}

export function windVectors(
  field: AtmosphereField,
  timeIndex: number,
): WindVector[] {
  const result: WindVector[] = [];
  field.samples.forEach((sample, index) => {
    const speed = sample.values.wind_speed?.[timeIndex];
    const direction = sample.values.wind_direction?.[timeIndex];
    if (
      speed === null ||
      speed === undefined ||
      direction === null ||
      direction === undefined
    )
      return;
    const bearing = windTravelBearing(direction);
    const end = destination(
      sample.longitude,
      sample.latitude,
      bearing,
      0.22 + Math.min(1, speed / 35) * 0.55,
    );
    if (Math.abs(end.longitude - sample.longitude) > 180) return;
    result.push({
      type: "Feature",
      geometry: {
        type: "LineString",
        coordinates: [
          [sample.longitude, sample.latitude],
          [end.longitude, end.latitude],
        ],
      },
      properties: { speed, direction, bearing, sample: index },
    });
  });
  return result;
}

interface Intersection {
  longitude: number;
  latitude: number;
}

function contourIntersection(
  a: number | null,
  b: number | null,
  level: number,
  aLon: number,
  aLat: number,
  bLon: number,
  bLat: number,
): Intersection | null {
  if (a === null || b === null || a === b) return null;
  const low = Math.min(a, b);
  const high = Math.max(a, b);
  if (level < low || level > high) return null;
  const fraction = (level - a) / (b - a);
  if (!Number.isFinite(fraction)) return null;
  return {
    longitude: aLon + (bLon - aLon) * fraction,
    latitude: aLat + (bLat - aLat) * fraction,
  };
}

export interface PressureContour {
  type: "Feature";
  geometry: { type: "LineString"; coordinates: [number, number][] };
  properties: { value: number };
}

/** Marching-squares contours from the sampled field, never from a placeholder. */
export function pressureContours(
  field: AtmosphereField,
  timeIndex: number,
  variable: "pressure_msl" | "surface_pressure",
  step = 4,
): PressureContour[] {
  if (field.nx < 2 || field.ny < 2) return [];
  const values = field.samples.map(
    (sample) => sample.values[variable]?.[timeIndex] ?? null,
  );
  const range = fieldRange(field, timeIndex, variable);
  if (!range) return [];
  const start = Math.ceil(range.min / step) * step;
  const levels: number[] = [];
  for (let level = start; level <= range.max; level += step) levels.push(level);
  const result: PressureContour[] = [];
  for (const level of levels) {
    for (let row = 0; row < field.ny - 1; row += 1) {
      for (let col = 0; col < field.nx - 1; col += 1) {
        const sw = values[row * field.nx + col];
        const se = values[row * field.nx + col + 1];
        const nw = values[(row + 1) * field.nx + col];
        const ne = values[(row + 1) * field.nx + col + 1];
        const west =
          field.bbox[0] +
          (col * (field.bbox[2] - field.bbox[0])) / (field.nx - 1);
        const east =
          field.bbox[0] +
          ((col + 1) * (field.bbox[2] - field.bbox[0])) / (field.nx - 1);
        const south =
          field.bbox[1] +
          (row * (field.bbox[3] - field.bbox[1])) / (field.ny - 1);
        const north =
          field.bbox[1] +
          ((row + 1) * (field.bbox[3] - field.bbox[1])) / (field.ny - 1);
        const points = [
          contourIntersection(sw, se, level, west, south, east, south),
          contourIntersection(se, ne, level, east, south, east, north),
          contourIntersection(nw, ne, level, west, north, east, north),
          contourIntersection(sw, nw, level, west, south, west, north),
        ].filter((point): point is Intersection => point !== null);
        if (points.length === 2) {
          result.push({
            type: "Feature",
            geometry: {
              type: "LineString",
              coordinates: [
                [points[0].longitude, points[0].latitude],
                [points[1].longitude, points[1].latitude],
              ],
            },
            properties: { value: level },
          });
        } else if (points.length === 4) {
          for (const pair of [
            [points[0], points[1]],
            [points[2], points[3]],
          ]) {
            result.push({
              type: "Feature",
              geometry: {
                type: "LineString",
                coordinates: [
                  [pair[0].longitude, pair[0].latitude],
                  [pair[1].longitude, pair[1].latitude],
                ],
              },
              properties: { value: level },
            });
          }
        }
      }
    }
  }
  return result;
}

export function scalarRangeLabel(
  layer: AtmosphereLayer | undefined,
  range: { min: number; max: number } | null,
  fahrenheit: boolean,
  inHg: boolean,
) {
  if (!range || !layer) return "No retrieved range";
  if (layer.variable === "temperature") {
    const min = temperatureDisplay(range.min, fahrenheit);
    const max = temperatureDisplay(range.max, fahrenheit);
    return `${min!.toFixed(1)}–${max!.toFixed(1)} ${fahrenheit ? "°F" : "°C"}`;
  }
  if (
    layer.variable === "pressure_msl" ||
    layer.variable === "surface_pressure"
  ) {
    const min = pressureDisplay(range.min, inHg);
    const max = pressureDisplay(range.max, inHg);
    return `${min!.toFixed(inHg ? 2 : 0)}–${max!.toFixed(inHg ? 2 : 0)} ${
      inHg ? "inHg" : "hPa"
    }`;
  }
  return `${range.min.toFixed(0)}–${range.max.toFixed(0)} ${layer.units}`;
}
