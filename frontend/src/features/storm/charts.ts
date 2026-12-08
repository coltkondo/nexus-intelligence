import type { StormForecastValue, StormObservation } from "./api";

export interface ChartPoint {
  t: number;
  v: number | null;
}

export type SeriesKey =
  | "temperature_c"
  | "apparent_temperature_c"
  | "precipitation_probability_pct"
  | "precipitation_mm"
  | "wind_speed_kmh"
  | "wind_gust_kmh"
  | "pressure_msl_hpa"
  | "relative_humidity_pct"
  | "cloud_cover_pct";

export function seriesFromForecast(
  items: StormForecastValue[],
  key: SeriesKey,
  convert: (value: number) => number | null = (value) => value,
): ChartPoint[] {
  return items.map((item) => {
    const raw = item[key];
    return {
      t: Date.parse(item.valid_at),
      v: typeof raw === "number" ? convert(raw) : null,
    };
  });
}

export function seriesFromObservations(
  items: StormObservation[],
  key:
    | "temperature_c"
    | "wind_speed_kmh"
    | "wind_gust_kmh"
    | "relative_humidity_pct"
    | "pressure",
  convert: (value: number) => number | null = (value) => value,
): ChartPoint[] {
  return items.map((item) => {
    const raw = key === "pressure" ? item.sea_level_pressure_hpa : item[key];
    return {
      t: Date.parse(item.observed_at),
      v: typeof raw === "number" ? convert(raw) : null,
    };
  });
}

export function medianStep(points: ChartPoint[]): number {
  const times = points.map((point) => point.t).sort((a, b) => a - b);
  const gaps = times
    .slice(1)
    .map((time, index) => time - times[index])
    .filter((gap) => gap > 0)
    .sort((a, b) => a - b);
  return gaps.length ? gaps[Math.floor(gaps.length / 2)] : 3_600_000;
}

/**
 * Split into drawable runs. A run breaks on a null value or on a time step
 * larger than the expected cadence, so missing provider values stay gaps.
 */
export function drawableRuns(
  points: ChartPoint[],
  gapMs: number,
): ChartPoint[][] {
  const runs: ChartPoint[][] = [];
  let current: ChartPoint[] = [];
  for (const point of points) {
    const previous = current.at(-1);
    if (point.v == null || (previous && point.t - previous.t > gapMs)) {
      if (current.length > 1) runs.push(current);
      current = [];
      if (point.v != null) current = [point];
      continue;
    }
    current.push(point);
  }
  if (current.length > 1) runs.push(current);
  return runs;
}

export function valueDomain(
  series: ChartPoint[][],
  options: { includeZero?: boolean; min?: number; max?: number } = {},
): [number, number] | null {
  const values = series
    .flat()
    .map((point) => point.v)
    .filter(
      (value): value is number => value != null && Number.isFinite(value),
    );
  if (!values.length) return null;
  let low = Math.min(...values);
  let high = Math.max(...values);
  if (options.includeZero) low = Math.min(0, low);
  if (low === high) high = low + 1;
  const padding = (high - low) * 0.12;
  let domainLow = low - padding;
  let domainHigh = high + padding;
  if (options.includeZero && low === 0) domainLow = 0;
  if (options.min != null) domainLow = Math.max(options.min, domainLow);
  if (options.max != null) domainHigh = Math.min(options.max, domainHigh);
  if (domainLow === domainHigh) domainHigh = domainLow + 1;
  return [domainLow, domainHigh];
}

export function nearestPoint(
  points: ChartPoint[],
  time: number,
): ChartPoint | null {
  if (!points.length) return null;
  return points.reduce((best, point) =>
    Math.abs(point.t - time) < Math.abs(best.t - time) ? point : best,
  );
}

export function formatAxisValue(value: number, digits = 0): string {
  const rounded = Number(value.toFixed(digits));
  return Object.is(rounded, -0) ? "0" : rounded.toFixed(digits);
}
