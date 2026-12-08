import { describe, expect, it } from "vitest";
import {
  bilinearSample,
  destination,
  fieldRange,
  inspectField,
  nearestSample,
  nearestTimeIndex,
  pressureContours,
  pressureDisplay,
  sampleDistanceKm,
  speedDisplay,
  temperatureDisplay,
  windTravelBearing,
  windVectors,
  type AtmosphereField,
} from "./atmosphere";
import { useAtmosphereStore } from "./atmosphereStore";

function field(): AtmosphereField {
  const samples = [];
  for (let row = 0; row < 3; row += 1) {
    for (let col = 0; col < 3; col += 1) {
      samples.push({
        latitude: 30 + row * 5,
        longitude: -100 + col * 5,
        elevation_m: 50,
        values: {
          temperature: [10 + row + col * 0.1, 11 + row, 12 + row],
          pressure_msl: [1012 + row + col, 1013 + row, 1014 + row],
          wind_speed: [5 + col, 6 + col, 7 + col],
          wind_direction: [270, 180, 0],
          relative_humidity: [50, 51, 52],
        },
      });
    }
  }
  return {
    generated_at: "2026-12-08T02:15:00Z",
    fetched_at: "2026-12-08T02:15:00Z",
    state: "ok",
    stale: false,
    cached: false,
    provider: "open_meteo",
    product: "ecmwf_ifs025",
    model: "ecmwf_ifs025",
    classification: "forecast",
    issued_at: null,
    time_basis: "forecast_valid_time",
    forecast_hours: 3,
    bbox: [-100, 30, -90, 40],
    nx: 3,
    ny: 3,
    sample_count: 9,
    source_resolution_deg: 0.25,
    spacing_lon_deg: 5,
    spacing_lat_deg: 5,
    valid_times: [
      "2026-12-08T02:00:00Z",
      "2026-12-08T03:00:00Z",
      "2026-12-08T04:00:00Z",
    ],
    samples,
    source: {
      provider: "open_meteo",
      name: "Open-Meteo",
      homepage: "https://open-meteo.com",
      attribution: "Open-Meteo / ECMWF",
      license_name: "CC BY 4.0",
      license_url: "https://creativecommons.org/licenses/by/4.0/",
      documentation_url: "https://open-meteo.com/en/docs",
    },
    issues: [],
    caveat: "Sampled field",
  };
}

describe("atmosphere wind convention", () => {
  it("converts meteorological direction-from into travel bearing", () => {
    expect(windTravelBearing(270)).toBe(90);
    expect(windTravelBearing(0)).toBe(180);
    expect(windTravelBearing(359)).toBe(179);
    expect(windTravelBearing(-90)).toBe(90);
  });

  it("wraps longitude at the antimeridian", () => {
    const east = destination(179.9, 0, 90, 0.5);
    expect(east.longitude).toBeLessThan(0);
    expect(east.longitude).toBeGreaterThanOrEqual(-180);
    const west = destination(-179.9, 0, 270, 0.5);
    expect(west.longitude).toBeGreaterThan(0);
  });

  it("draws genuine vectors in travel direction and skips a false world-spanning line", () => {
    const data = field();
    const vectors = windVectors(data, 0);
    expect(vectors).toHaveLength(9);
    const first = vectors[0];
    expect(first.properties.bearing).toBe(90);
    expect(first.geometry.coordinates[1][0]).toBeGreaterThan(
      first.geometry.coordinates[0][0],
    );
    expect(vectors[0].properties.speed).toBe(5);
  });
});

describe("atmosphere units and sampling", () => {
  it("converts temperature, pressure and wind only for display", () => {
    expect(temperatureDisplay(0, false)).toBe(0);
    expect(temperatureDisplay(0, true)).toBe(32);
    expect(temperatureDisplay(null, true)).toBeNull();
    expect(pressureDisplay(1013.25, false)).toBeCloseTo(1013.25);
    expect(pressureDisplay(1013.25, true)).toBeCloseTo(29.92, 2);
    expect(speedDisplay(10, false)).toBe(10);
    expect(speedDisplay(10, true)).toBeCloseTo(22.37, 2);
  });

  it("selects the nearest valid time without assuming array order", () => {
    const times = [
      "2026-12-08T04:00:00Z",
      "2026-12-08T02:00:00Z",
      "2026-12-08T03:00:00Z",
    ];
    expect(nearestTimeIndex(times, "2026-12-08T02:40:00Z")).toBe(2);
    expect(nearestTimeIndex(times, null)).toBe(0);
  });

  it("inspects the nearest sample and reports its distance and missing values", () => {
    const data = field();
    data.samples[0].values.temperature[0] = null;
    const sample = nearestSample(data, 31, -99);
    expect(sample?.latitude).toBe(30);
    expect(sample?.longitude).toBe(-100);
    expect(sampleDistanceKm(31, -99, sample!)).toBeLessThan(250);
    const inspection = inspectField(data, 0, 31, -99);
    expect(inspection?.values.temperature).toBeNull();
    expect(inspection?.values.wind_speed).toBe(5);
    expect(inspection?.time).toBe("2026-12-08T02:00:00Z");
  });

  it("interpolates a cell and refuses to invent values beside missing neighbors", () => {
    expect(bilinearSample([0, 10, 20, 30], 2, 2, 0.5, 0.5)).toBe(15);
    expect(bilinearSample([0, null, 20, 30], 2, 2, 0.5, 0.5)).toBeNull();
    expect(bilinearSample([0, 10], 2, 2, 0, 0)).toBeNull();
  });

  it("reports a range only when at least one finite sample exists", () => {
    const data = field();
    expect(fieldRange(data, 0, "temperature")).toEqual({ min: 10, max: 12.2 });
    data.samples.forEach((sample) => {
      sample.values.relative_humidity[0] = null;
    });
    expect(fieldRange(data, 0, "relative_humidity")).toBeNull();
  });
});

describe("pressure contours", () => {
  it("creates labeled marching-squares contour segments from the sampled pressure", () => {
    const contours = pressureContours(field(), 0, "pressure_msl", 2);
    expect(contours.length).toBeGreaterThan(0);
    expect(
      contours.every((feature) => feature.geometry.coordinates.length === 2),
    ).toBe(true);
    expect(contours.some((feature) => feature.properties.value === 1014)).toBe(
      true,
    );
  });

  it("returns no contours when pressure is missing", () => {
    const data = field();
    data.samples.forEach((sample) => {
      sample.values.pressure_msl = [null, null, null];
    });
    expect(pressureContours(data, 0, "pressure_msl")).toEqual([]);
  });
});

describe("atmosphere layer activation", () => {
  it("keeps satellites mutually exclusive while model fields stack", () => {
    useAtmosphereStore.setState({ enabled: [] });
    useAtmosphereStore.getState().toggleLayer("satellite_geocolor");
    useAtmosphereStore.getState().toggleLayer("satellite_clean_ir");
    expect(useAtmosphereStore.getState().enabled).toEqual([
      "satellite_clean_ir",
    ]);
    useAtmosphereStore.getState().toggleLayer("wind");
    useAtmosphereStore.getState().toggleLayer("temperature");
    expect(useAtmosphereStore.getState().enabled).toEqual([
      "satellite_clean_ir",
      "wind",
      "temperature",
    ]);
    useAtmosphereStore.getState().toggleLayer("satellite_clean_ir");
    expect(useAtmosphereStore.getState().enabled).toEqual([
      "wind",
      "temperature",
    ]);
  });

  it("clamps opacity and clears inspection and activation together", () => {
    useAtmosphereStore.setState({
      enabled: ["wind"],
      inspection: {
        latitude: 30,
        longitude: -100,
        sampleLatitude: 30,
        sampleLongitude: -100,
        distanceKm: 0,
        time: "2026-12-08T02:00:00Z",
        values: {},
      },
    });
    useAtmosphereStore.getState().setOpacity("wind", 2);
    expect(useAtmosphereStore.getState().opacity.wind).toBe(1);
    useAtmosphereStore.getState().clear();
    expect(useAtmosphereStore.getState().enabled).toEqual([]);
    expect(useAtmosphereStore.getState().inspection).toBeNull();
  });
});
