import { describe, expect, it } from "vitest";
import {
  airportFeatures,
  altimeterText,
  categoryColor,
  categoryLabel,
  ceilingText,
  cloudText,
  comparisonRow,
  coverageCircle,
  destination,
  externalLinks,
  formatAge,
  freshnessLabel,
  localDateTime,
  runwayFeatures,
  sortComparison,
  temperatureText,
  visibilityText,
  windText,
  type AirportCondition,
  type AirportWeather,
  type Runway,
} from "./airportData";

function runway(overrides: Partial<Runway> = {}): Runway {
  return {
    id: 1,
    designation: "01/19",
    length_m: 2185,
    width_m: 45.7,
    surface: "ASP",
    lighted: true,
    closed: false,
    geometry_available: true,
    le: {
      ident: "01",
      latitude: 38.84,
      longitude: -77.04,
      elevation_m: 5,
      heading_true_deg: 356,
      displaced_threshold_m: null,
    },
    he: {
      ident: "19",
      latitude: 38.86,
      longitude: -77.04,
      elevation_m: 5,
      heading_true_deg: 176,
      displaced_threshold_m: null,
    },
    wind: [],
    ...overrides,
  };
}

function weather(overrides: Partial<AirportWeather> = {}): AirportWeather {
  return {
    icao: "KDCA",
    provider: "aviationweather.gov",
    report_type: "METAR",
    observation_time: "2026-12-07T17:52:00Z",
    report_time: "2026-12-07T18:00:00Z",
    collected_at: "2026-12-07T18:01:00Z",
    raw_text: "METAR KDCA 071752Z 32015G28KT 10SM FEW050 16/01 A2985",
    is_correction: false,
    wind_direction_deg: 320,
    wind_speed_kt: 15,
    wind_speed_mps: 7.7,
    wind_gust_kt: 28,
    wind_gust_mps: 14.4,
    wind_variable_from_deg: null,
    wind_variable_to_deg: null,
    visibility_sm: 10,
    visibility_m: 16093,
    visibility_qualifier: "greater_than",
    temperature_c: 16.1,
    temperature_f: 61,
    dewpoint_c: 0.6,
    dewpoint_f: 33.1,
    altimeter_hpa: 1010.9,
    altimeter_inhg: 29.85,
    sea_level_pressure_hpa: 1012,
    cloud_layers: [
      { cover: "FEW", base_ft_agl: 5000, base_m_agl: 1524, type: null },
    ],
    ceiling_ft_agl: null,
    ceiling_m_agl: null,
    ceiling_basis: "none_reported",
    vertical_visibility_ft: null,
    weather_phenomena: null,
    flight_category: "VFR",
    flight_category_source: "provider",
    flight_category_limitation: null,
    age_seconds: 540,
    freshness: "recent",
    source_metadata: {},
    ...overrides,
  };
}

function airport(overrides: Partial<AirportCondition> = {}): AirportCondition {
  return {
    icao: "KDCA",
    iata: "DCA",
    name: "Ronald Reagan Washington National Airport",
    municipality: "Washington",
    country: "US",
    latitude: 38.8521,
    longitude: -77.0377,
    elevation_m: 4.6,
    timezone: "America/New_York",
    airport_type: "large_airport",
    weather: weather(),
    freshness: "recent",
    age_seconds: 540,
    nearby_aircraft: 38,
    nearby_radius_nm: 10,
    forecast: null,
    weather_provider: {
      product: "metar",
      provider: "aviationweather.gov",
      enabled: true,
      state: "fresh",
      last_attempt_at: "2026-12-07T18:00:00Z",
      last_success_at: "2026-12-07T18:00:00Z",
      last_valid_at: "2026-12-07T17:52:00Z",
      last_error: null,
      consecutive_failures: 0,
      last_station_count: 4,
      missing_stations: [],
      cooldown_until: null,
      interval_seconds: 600,
      retention_days: 30,
    },
    ...overrides,
  };
}

describe("aviation weather formatting", () => {
  it("never converts missing measurements into zero", () => {
    expect(windText(null, null, null)).toBe("Unavailable");
    expect(windText(310, null, null)).toBe("Unavailable");
    expect(visibilityText(null, null)).toBe("Unavailable");
    expect(temperatureText(null, null)).toBe("Unavailable");
    expect(altimeterText(null, null)).toBe("Unavailable");
    expect(ceilingText(null, "unavailable")).toBe("Ceiling unavailable");
    expect(ceilingText(null, "none_reported")).toBe("No ceiling reported");
  });
  it("preserves calm, variable, gust and qualifier semantics", () => {
    expect(windText(null, 0, null, true)).toBe("Calm");
    expect(windText(310, 0, null)).toBe("Calm");
    expect(windText(null, 12, null, false, true)).toBe("VRB 12 kt");
    expect(windText(310, 12, null, false, true)).toBe("VRB 12 kt");
    expect(windText(320, 15, 28)).toBe("320° 15 G 28 kt");
    expect(windText(0, 5, null)).toBe("000° 5 kt");
    expect(visibilityText(10, "greater_than")).toBe(">10 SM");
    expect(visibilityText(0.25, "less_than")).toBe("<0.25 SM");
    expect(visibilityText(1.5, null)).toBe("1.5 SM");
    expect(altimeterText(29.85, 1010.9)).toBe("29.85 inHg · 1010.9 hPa");
    expect(temperatureText(-4.4, 24.1)).toBe("-4.4 °C / 24.1 °F");
  });
  it("describes ceilings and cloud layers with AGL units", () => {
    expect(ceilingText(3000, "cloud_layer")).toBe("3000 ft AGL");
    expect(ceilingText(300, "vertical_visibility", 300)).toBe(
      "300 ft AGL (vertical visibility)",
    );
    expect(ceilingText(300, "cloud_layer", 600)).toBe("300 ft AGL");
    expect(
      cloudText({
        cover: "BKN",
        base_ft_agl: 1200,
        base_m_agl: 365.8,
        type: null,
      }),
    ).toBe("BKN 1200 ft AGL");
  });
  it("keeps category color and text distinct for unknown values", () => {
    expect(categoryColor("VFR")).toBe("#59c98b");
    expect(categoryColor("MVFR")).toBe("#5fa8ff");
    expect(categoryColor("IFR")).toBe("#f06b6b");
    expect(categoryColor("LIFR")).toBe("#d47ad8");
    expect(categoryColor(null)).toBe("#8d9aa8");
    expect(categoryLabel(null)).toBe("Unknown");
    expect(freshnessLabel("aging")).toBe("Aging");
  });
  it("formats ages and local time without claiming precision", () => {
    expect(formatAge(30)).toBe("30 s old");
    expect(formatAge(600)).toBe("10 min old");
    expect(formatAge(7200)).toBe("2.0 h old");
    expect(localDateTime("2026-12-07T18:00:00Z", "America/New_York")).toContain(
      "13:00",
    );
    expect(localDateTime("2026-12-07T18:00:00Z", "Not/AZone")).toBeNull();
  });
});

describe("runway geometry", () => {
  it("builds a line from validated endpoint coordinates and a label", () => {
    const features = runwayFeatures([runway()]);
    expect(features.lines).toHaveLength(1);
    expect(features.lines[0].geometry.coordinates).toEqual([
      [-77.04, 38.84],
      [-77.04, 38.86],
    ]);
    expect(features.lines[0].properties.centerline).toBe(false);
    expect(features.thresholds).toHaveLength(2);
    expect(features.labels[0].properties.designation).toBe("01/19");
  });
  it("omits geometry when an endpoint is missing", () => {
    const features = runwayFeatures([
      runway({
        le: {
          ident: "01",
          latitude: null,
          longitude: null,
          elevation_m: null,
          heading_true_deg: 356,
          displaced_threshold_m: null,
        },
      }),
    ]);
    expect(features.lines).toEqual([]);
    expect(features.thresholds).toEqual([]);
    expect(features.labels).toEqual([]);
  });
  it("draws a centerline when width is unpublished and marks closed runways", () => {
    const features = runwayFeatures([runway({ width_m: null, closed: true })]);
    expect(features.lines[0].properties.centerline).toBe(true);
    expect(features.lines[0].properties.closed).toBe(true);
  });
  it("places displaced thresholds along the published true heading", () => {
    const displaced = runway({
      le: {
        ident: "01",
        latitude: 38.84,
        longitude: -77.04,
        elevation_m: 5,
        heading_true_deg: 0,
        displaced_threshold_m: 300,
      },
    });
    const features = runwayFeatures([displaced]);
    const point = features.thresholds.find(
      (item) => item.properties.end === "01",
    )!;
    expect(point.properties.displaced).toBe(true);
    expect(point.geometry.coordinates[1]).toBeGreaterThan(38.842);
    expect(point.geometry.coordinates[0]).toBeCloseTo(-77.04, 5);
  });
  it("builds a closed geodesic coverage ring for the selected radius", () => {
    const circle = coverageCircle(38.85, -77.04, 10);
    const ring = circle.features[0].geometry.coordinates[0];
    expect(ring).toHaveLength(65);
    expect(ring[0]).toEqual(ring.at(-1));
    const [longitude, latitude] = ring[0];
    expect(longitude).toBeCloseTo(-77.04, 4);
    expect(latitude).toBeGreaterThan(38.85);
    expect(circle.features[0].properties.radius_nm).toBe(10);
  });

  it("computes a geodesic destination with latitude scaling", () => {
    const [longitude, latitude] = destination(38.85, -77.04, 90, 1000);
    expect(latitude).toBeCloseTo(38.85, 4);
    expect(longitude).toBeGreaterThan(-77.04);
    expect(longitude).toBeLessThan(-77.02);
  });
});

describe("airport comparison", () => {
  it("maps missing values without substituting zero", () => {
    const row = comparisonRow(
      airport({
        weather: weather({ visibility_sm: null, wind_gust_kt: null }),
        age_seconds: null,
        freshness: "unknown",
      }),
    );
    expect(row.visibility).toBeNull();
    expect(row.gust).toBeNull();
    expect(row.ageSeconds).toBeNull();
    expect(row.nearby).toBe(38);
  });
  it("sorts measured values and leaves missing measurements last", () => {
    const rows = [
      comparisonRow(airport({ icao: "KDCA", nearby_aircraft: 38 })),
      comparisonRow(
        airport({
          icao: "KIAD",
          nearby_aircraft: null,
          weather: weather({ flight_category: "LIFR", visibility_sm: 0.5 }),
        }),
      ),
      comparisonRow(
        airport({
          icao: "KBWI",
          nearby_aircraft: 31,
          weather: weather({ flight_category: "IFR", visibility_sm: 2 }),
        }),
      ),
    ];
    const sorted = sortComparison(rows, "nearby", "desc");
    expect(sorted.map((row) => row.icao)).toEqual(["KDCA", "KBWI", "KIAD"]);
    const categories = sortComparison(rows, "category", "asc");
    expect(categories.map((row) => row.icao)).toEqual(["KIAD", "KBWI", "KDCA"]);
  });
  it("builds airport map features with restrained unknown colors", () => {
    const features = airportFeatures([
      airport(),
      airport({ icao: "KXXX", weather: null, freshness: "unknown" }),
    ]);
    expect(features.features).toHaveLength(2);
    expect(features.features[0].properties.color).toBe("#59c98b");
    expect(features.features[1].properties.color).toBe("#8d9aa8");
    expect(features.features[0].geometry.coordinates).toEqual([
      -77.0377, 38.8521,
    ]);
  });
  it("only exposes verified external links and never invents audio feeds", () => {
    const links = externalLinks({
      icao: "KDCA",
      home_link: "https://www.flyreagan.com/",
    });
    expect(links[0].label).toBe("Official airport website");
    expect(links.some((link) => link.href.includes("liveatc.net/search"))).toBe(
      true,
    );
    expect(links.every((link) => !link.href.includes("hlisten"))).toBe(true);
    const withoutSite = externalLinks({
      icao: "KDCA",
      home_link: "javascript:alert(1)",
    });
    expect(
      withoutSite.some((link) => link.label === "Official airport website"),
    ).toBe(false);
  });
});
