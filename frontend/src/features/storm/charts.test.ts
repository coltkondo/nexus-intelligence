import { describe, expect, it } from "vitest";
import type { StormForecastValue, StormObservation } from "./api";
import {
  drawableRuns,
  formatAxisValue,
  medianStep,
  nearestPoint,
  seriesFromForecast,
  seriesFromObservations,
  valueDomain,
  type ChartPoint,
} from "./charts";

function forecast(
  validAt: string,
  values: Partial<StormForecastValue>,
): StormForecastValue {
  return {
    valid_at: validAt,
    valid_to: null,
    is_daytime: true,
    temperature_c: null,
    temperature_min_c: null,
    temperature_max_c: null,
    apparent_temperature_c: null,
    relative_humidity_pct: null,
    dewpoint_c: null,
    precipitation_mm: null,
    precipitation_probability_pct: null,
    wind_speed_kmh: null,
    wind_direction_deg: null,
    wind_gust_kmh: null,
    pressure_msl_hpa: null,
    surface_pressure_hpa: null,
    cloud_cover_pct: null,
    visibility_m: null,
    weather_code: null,
    short_forecast: null,
    sunrise_local: null,
    sunset_local: null,
    ...values,
  };
}

const hour = 3_600_000;
const base = Date.parse("2026-12-07T12:00:00Z");

describe("STORM chart series", () => {
  it("reads provider forecast values and converts units", () => {
    const items = [
      forecast("2026-12-07T12:00:00Z", {
        temperature_c: 10,
        apparent_temperature_c: 8,
        precipitation_probability_pct: 40,
      }),
      forecast("2026-12-07T13:00:00Z", {
        temperature_c: 12,
        apparent_temperature_c: 11,
      }),
    ];
    const series = seriesFromForecast(items, "temperature_c");
    expect(series.map((point) => point.v)).toEqual([10, 12]);
    expect(
      seriesFromForecast(
        items,
        "temperature_c",
        (value) => (value * 9) / 5 + 32,
      ).map((point) => point.v),
    ).toEqual([50, 53.6]);
    expect(
      seriesFromForecast(items, "precipitation_probability_pct")[0].v,
    ).toBe(40);
  });

  it("keeps missing provider values as null instead of inventing zeros", () => {
    const series = seriesFromForecast(
      [
        forecast("2026-12-07T12:00:00Z", { precipitation_mm: 0 }),
        forecast("2026-12-07T13:00:00Z", {}),
      ],
      "precipitation_mm",
    );
    expect(series.map((point) => point.v)).toEqual([0, null]);
  });

  it("reads measured history and never substitutes station pressure for MSL", () => {
    const observations = [
      {
        observed_at: "2026-12-07T11:00:00Z",
        temperature_c: 9,
        sea_level_pressure_hpa: 1015,
        barometric_pressure_hpa: 1001,
      },
      {
        observed_at: "2026-12-07T12:00:00Z",
        temperature_c: 10,
        sea_level_pressure_hpa: null,
        barometric_pressure_hpa: 1002,
      },
    ] as StormObservation[];
    expect(
      seriesFromObservations(observations, "temperature_c").map(
        (point) => point.v,
      ),
    ).toEqual([9, 10]);
    expect(
      seriesFromObservations(observations, "pressure").map((point) => point.v),
    ).toEqual([1015, null]);
  });
});

describe("STORM chart gaps and domains", () => {
  const points: ChartPoint[] = [
    { t: base, v: 10 },
    { t: base + hour, v: 11 },
    { t: base + 2 * hour, v: 12 },
    { t: base + 3 * hour, v: null },
    { t: base + 4 * hour, v: 14 },
    { t: base + 7 * hour, v: 15 },
    { t: base + 8 * hour, v: 16 },
  ];

  it("breaks lines at nulls and at missing time steps", () => {
    const runs = drawableRuns(points, hour * 1.5);
    expect(runs.map((run) => run.map((point) => point.v))).toEqual([
      [10, 11, 12],
      [15, 16],
    ]);
    expect(drawableRuns([], hour)).toEqual([]);
  });

  it("computes a median cadence from provider timestamps", () => {
    expect(medianStep(points.slice(0, 3))).toBe(hour);
    expect(medianStep([])).toBe(hour);
  });

  it("does not pad probability or amount charts below zero", () => {
    const domain = valueDomain(
      [
        [
          { t: base, v: 0 },
          { t: base + hour, v: 80 },
        ],
      ],
      { includeZero: true },
    );
    expect(domain).not.toBeNull();
    expect(domain![0]).toBe(0);
    expect(domain![1]).toBeGreaterThan(80);
  });

  it("returns null when every provider value is missing", () => {
    expect(valueDomain([[{ t: base, v: null }]], {})).toBeNull();
  });

  it("finds the nearest point for a synchronized cursor", () => {
    expect(nearestPoint(points, base + hour * 2.2)?.v).toBe(12);
    expect(nearestPoint(points, base - hour)?.v).toBe(10);
    expect(nearestPoint([], base)).toBeNull();
  });

  it("formats axis values without compressing pressure", () => {
    expect(formatAxisValue(1013)).toBe("1013");
    expect(formatAxisValue(2.54, 1)).toBe("2.5");
  });
});
