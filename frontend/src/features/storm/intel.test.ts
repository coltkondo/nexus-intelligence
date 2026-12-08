import { describe, expect, it } from "vitest";
import type { StormObservation } from "./api";
import {
  ageText,
  conditionText,
  coordinate,
  directionLabel,
  distanceText,
  localDateKey,
  localTime,
  observedPressure,
  precipitation,
  precipitationText,
  pressure,
  pressureText,
  speed,
  speedText,
  temperature,
  temperatureText,
  timezoneLabel,
  visibility,
  visibilityText,
  wallClock,
  weatherKind,
  weatherLabel,
} from "./intel";

describe("STORM unit conversions", () => {
  it("converts temperature and wind to imperial units", () => {
    expect(temperature(0, "imperial")).toBe(32);
    expect(temperature(20, "metric")).toBe(20);
    expect(temperatureText(20, "imperial")).toBe("68°F");
    expect(speed(16.09344, "imperial")).toBeCloseTo(10);
    expect(speedText(16.09344, "imperial")).toBe("10 mph");
  });

  it("converts precipitation, pressure, visibility and distance", () => {
    expect(precipitation(25.4, "imperial")).toBeCloseTo(1);
    expect(precipitationText(2.54, "metric")).toBe("2.5 mm");
    expect(pressure(1013.25, "imperial")).toBeCloseTo(29.92, 2);
    expect(pressureText(1013.25, "imperial", 2)).toBe("29.92 inHg");
    expect(visibility(1609.344, "imperial")).toBeCloseTo(1);
    expect(visibilityText(1609.344, "imperial")).toBe("1.0 mi");
    expect(distanceText(16.09344, "imperial")).toBe("10 mi");
    expect(distanceText(4.2, "metric")).toBe("4.2 km");
  });

  it("handles missing provider values without fabricating numbers", () => {
    expect(temperature(null, "metric")).toBeNull();
    expect(temperatureText(undefined, "metric")).toBe("—");
    expect(speed(Number.NaN, "imperial")).toBeNull();
    expect(pressureText(null, "metric")).toBe("—");
    expect(visibilityText(null, "imperial")).toBe("—");
    expect(distanceText(null, "metric")).toBe("—");
  });
});

describe("STORM location formatting", () => {
  it("formats local time in the location timezone, not the browser zone", () => {
    const iso = "2026-12-07T17:05:00Z";
    expect(localTime(iso, "America/New_York")).toContain("12:05");
    expect(localTime(iso, "Europe/Paris")).toContain("6:05");
    expect(localDateKey(iso, "America/New_York")).toContain("12/07/2026");
  });

  it("shows coordinates with hemispheres and timezone labels", () => {
    expect(coordinate(40.7128, "N", "S")).toBe("40.71° N");
    expect(coordinate(-74.006, "E", "W")).toBe("74.01° W");
    expect(timezoneLabel("America/New_York", "EST")).toBe(
      "EST · America/New_York",
    );
    expect(timezoneLabel("Europe/Paris")).toBe("Europe/Paris");
    expect(temperatureText(-0.2, "metric")).toBe("0°C");
    expect(temperatureText(-0.4, "metric", 1)).toBe("-0.4°C");
  });

  it("renders pressure type and wall clock values", () => {
    expect(observedPressure(null)).toEqual({ value: null, type: null });
    expect(
      observedPressure({
        sea_level_pressure_hpa: 1018,
        barometric_pressure_hpa: 1002,
      } as StormObservation),
    ).toEqual({ value: 1018, type: "MSL" });
    expect(
      observedPressure({
        sea_level_pressure_hpa: null,
        barometric_pressure_hpa: 1002,
      } as StormObservation),
    ).toEqual({ value: 1002, type: "station" });
    expect(wallClock("06:05")).toBe("6:05 AM");
    expect(wallClock("18:05")).toBe("6:05 PM");
    expect(wallClock("midnight")).toBe("—");
  });

  it("labels observed ages", () => {
    expect(ageText(20)).toBe("just now");
    expect(ageText(600)).toBe("10 min ago");
    expect(ageText(7200)).toBe("2.0 h ago");
    expect(ageText(null)).toBe("age unknown");
  });
});

describe("STORM condition labels", () => {
  it("maps WMO codes and provider phrases to icons", () => {
    expect(weatherLabel(0, null)).toBe("Clear sky");
    expect(weatherKind(95, null)).toBe("storm");
    expect(weatherKind(null, "Chance Rain Showers")).toBe("rain");
    expect(weatherKind(null, "Partly Sunny")).toBe("partly");
    expect(conditionText(null)).toBe("No forecast");
  });

  it("uses provider short forecasts for NWS values", () => {
    expect(
      conditionText({
        valid_at: "2026-12-07T17:00:00Z",
        valid_to: null,
        is_daytime: true,
        temperature_c: 10,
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
        short_forecast: "Slight Chance Snow",
        sunrise_local: null,
        sunset_local: null,
      }),
    ).toBe("Slight Chance Snow");
  });

  it("normalizes compass directions", () => {
    expect(directionLabel(0)).toBe("N");
    expect(directionLabel(90)).toBe("E");
    expect(directionLabel(225)).toBe("SW");
    expect(directionLabel(-45)).toBe("NW");
    expect(directionLabel(null)).toBe("—");
  });
});
