import { expect, test } from "@playwright/test";

const now = new Date();
const observed = new Date(now.valueOf() - 20 * 60_000).toISOString();
const issued = new Date(now.valueOf() - 40 * 60_000).toISOString();
const validFrom = new Date(now.valueOf() - 30 * 60_000).toISOString();
const validTo = new Date(now.valueOf() + 20 * 3_600_000).toISOString();

const weather = {
  icao: "KDCA",
  provider: "aviationweather.gov",
  report_type: "METAR",
  observation_time: observed,
  report_time: observed,
  collected_at: now.toISOString(),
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
  age_seconds: 1200,
  freshness: "recent",
  source_metadata: {},
};
const provider = {
  product: "metar",
  provider: "aviationweather.gov",
  enabled: true,
  state: "fresh",
  last_attempt_at: now.toISOString(),
  last_success_at: now.toISOString(),
  last_valid_at: observed,
  last_error: null,
  consecutive_failures: 0,
  last_station_count: 4,
  missing_stations: [],
  cooldown_until: null,
  interval_seconds: 600,
  retention_days: 30,
};
const airport = {
  icao: "KDCA",
  iata: "DCA",
  name: "Ronald Reagan Washington National Airport",
  municipality: "Washington",
  country: "US",
  latitude: 38.8521,
  longitude: -77.037697,
  elevation_m: 4.6,
  timezone: "America/New_York",
  airport_type: "large_airport",
  weather,
  freshness: "recent",
  age_seconds: 1200,
  nearby_aircraft: 7,
  nearby_radius_nm: 10,
  forecast: { issued_at: issued, valid_to: validTo, status: "valid" },
  weather_provider: provider,
};
const detail = {
  ...airport,
  iso_region: "US-DC",
  scheduled_service: true,
  home_link: "https://www.flyreagan.com/",
  wikipedia_link:
    "https://en.wikipedia.org/wiki/Ronald_Reagan_Washington_National_Airport",
  source: "OurAirports",
  source_url: "https://ourairports.com/data/",
  dataset_version: "ourairports-2026-11-26+9cd57b5d5553",
  retrieved_at: now.toISOString(),
  runway_count: 2,
  runways_with_geometry: 2,
  traffic: { total: 7, airborne: 5, on_ground: 2 },
  updated_at: now.toISOString(),
};
const runwayEnd = (
  ident: string,
  latitude: number,
  longitude: number,
  heading: number,
) => ({
  ident,
  latitude,
  longitude,
  elevation_m: 4.6,
  heading_true_deg: heading,
  displaced_threshold_m: null,
});
const runway = {
  id: 10,
  designation: "01/19",
  length_m: 2185,
  width_m: 45.7,
  surface: "ASP",
  lighted: true,
  closed: false,
  geometry_available: true,
  le: runwayEnd("01", 38.841568, -77.036748, 356),
  he: runwayEnd("19", 38.861198, -77.038696, 176),
  wind: [
    {
      runway_id: 10,
      designation: "01/19",
      runway_end: "01",
      heading_true_deg: 356,
      headwind_kt: 8.39,
      tailwind_kt: 0,
      crosswind_kt: -12.44,
      crosswind_side: "left",
      gust_headwind_kt: 15.66,
      gust_crosswind_kt: -23.21,
      available: true,
      calm: false,
      variable: false,
      reason: null,
    },
    {
      runway_id: 10,
      designation: "01/19",
      runway_end: "19",
      heading_true_deg: 176,
      headwind_kt: -8.39,
      tailwind_kt: 8.39,
      crosswind_kt: 12.44,
      crosswind_side: "right",
      gust_headwind_kt: -15.66,
      gust_crosswind_kt: 23.21,
      available: true,
      calm: false,
      variable: false,
      reason: null,
    },
  ],
};
const runways = {
  icao: "KDCA",
  observation_time: observed,
  observation_age_seconds: 1200,
  wind_reference: "true",
  wind_direction_deg: 320,
  wind_speed_kt: 15,
  wind_gust_kt: 28,
  calm: false,
  variable: false,
  runways: [runway],
  notes: [
    "Components use true wind direction and true runway headings. Positive crosswind is from the right.",
  ],
};
const periods = [
  {
    kind: "prevailing",
    change: null,
    probability: null,
    from: validFrom,
    to: new Date(now.valueOf() + 2 * 3_600_000).toISOString(),
    status: "active",
    wind_direction_deg: 320,
    wind_speed_kt: 15,
    wind_gust_kt: 28,
    visibility_sm: 10,
    visibility_qualifier: "greater_than",
    clouds: [],
    ceiling_ft_agl: null,
    vertical_visibility_ft: null,
    weather: null,
    flight_category: "VFR",
    flight_category_source: "derived",
  },
  {
    kind: "prevailing",
    change: "FM",
    probability: null,
    from: new Date(now.valueOf() + 2 * 3_600_000).toISOString(),
    to: validTo,
    status: "upcoming",
    wind_direction_deg: 280,
    wind_speed_kt: 9,
    wind_gust_kt: null,
    visibility_sm: 4,
    visibility_qualifier: null,
    clouds: [{ cover: "BKN", base_ft_agl: 2500, base_m_agl: 762, type: null }],
    ceiling_ft_agl: 2500,
    vertical_visibility_ft: null,
    weather: "-RA",
    flight_category: "MVFR",
    flight_category_source: "derived",
  },
  {
    kind: "tempo",
    change: "TEMPO",
    probability: null,
    from: new Date(now.valueOf() + 3 * 3_600_000).toISOString(),
    to: new Date(now.valueOf() + 5 * 3_600_000).toISOString(),
    status: "upcoming",
    wind_direction_deg: 280,
    wind_speed_kt: 20,
    wind_gust_kt: 35,
    visibility_sm: 2,
    visibility_qualifier: null,
    clouds: [{ cover: "BKN", base_ft_agl: 800, base_m_agl: 244, type: null }],
    ceiling_ft_agl: 800,
    vertical_visibility_ft: null,
    weather: "TSRA",
    flight_category: "IFR",
    flight_category_source: "derived",
  },
];
const forecast = {
  icao: "KDCA",
  provider: "aviationweather.gov",
  issued_at: issued,
  valid_from: validFrom,
  valid_to: validTo,
  collected_at: now.toISOString(),
  raw_text:
    "TAF KDCA 071726Z 0718/0824 32015G28KT P6SM FEW050 FM072100 28009KT 4SM -RA BKN025 TEMPO 072100/072300 28020G35KT 2SM TSRA BKN008",
  is_amendment: false,
  is_correction: false,
  is_cancelled: false,
  status: "valid",
  periods,
  source_metadata: {},
  age_seconds: 2400,
};
const nearby = [
  {
    identifier: "a00001",
    callsign: "TEST1",
    aircraft_type: "B738",
    latitude: 38.86,
    longitude: -77.04,
    distance_nm: 0.486,
    bearing_deg: 347,
    barometric_altitude_m: 330,
    geometric_altitude_m: null,
    ground_speed_mps: 70,
    ground_track_deg: 356,
    vertical_rate_mps: -2,
    on_ground: false,
    observed_at: observed,
    collected_at: now.toISOString(),
    age_seconds: 1200,
    stale: false,
    region: "washington-dc",
  },
  {
    identifier: "a00006",
    callsign: "TEST6",
    aircraft_type: "B77W",
    latitude: 38.81,
    longitude: -77.02,
    distance_nm: 2.1,
    bearing_deg: 120,
    barometric_altitude_m: 60,
    geometric_altitude_m: null,
    ground_speed_mps: 10,
    ground_track_deg: 356,
    vertical_rate_mps: null,
    on_ground: true,
    observed_at: observed,
    collected_at: now.toISOString(),
    age_seconds: 1200,
    stale: false,
    region: "washington-dc",
  },
];
const traffic = {
  icao: "KDCA",
  radius_nm: 10,
  generated_at: now.toISOString(),
  summary: {
    total: 7,
    airborne: 5,
    on_ground: 2,
    ground_status_unknown: 0,
    fresh: 7,
    stale: 0,
    radius_nm: 10,
    observation_count: 36,
    first_observed_at: observed,
    last_observed_at: observed,
  },
  aircraft: nearby,
  truncated: false,
  limit: 500,
  coverage: {
    last_attempt_at: now.toISOString(),
    last_success_at: now.toISOString(),
    latest_observation_at: observed,
    monitored_regions: 2,
    poll_interval_seconds: 600,
    observation_count: 36,
    distinct_aircraft: 7,
    first_observed_at: observed,
    last_observed_at: observed,
  },
  attribution: "Aircraft data from adsb.lol, available under ODbL 1.0",
};
const trafficHistory = {
  icao: "KDCA",
  radius_nm: 10,
  hours: 24,
  bucket_seconds: 3600,
  points: [
    {
      bucket: new Date(now.valueOf() - 2 * 3_600_000).toISOString(),
      unique_aircraft: 6,
      observations: 24,
      airborne_observations: 16,
      airborne_aircraft: 4,
      ground_aircraft: 2,
      ground_unknown_aircraft: 0,
    },
    {
      bucket: new Date(now.valueOf() - 3_600_000).toISOString(),
      unique_aircraft: 7,
      observations: 28,
      airborne_observations: 18,
      airborne_aircraft: 5,
      ground_aircraft: 2,
      ground_unknown_aircraft: 0,
    },
  ],
  truncated: false,
  expected_buckets: 24,
  empty_buckets: 22,
  methodology:
    "Counts distinct confirmed aircraft identifiers and recorded confirmed positions inside each time bucket.",
  attribution: "Aircraft data from adsb.lol, available under ODbL 1.0",
};
const inference = {
  icao: "KDCA",
  methodology_version: "runway-inference/1",
  generated_at: now.toISOString(),
  window: {
    hours: 6,
    from: new Date(now.valueOf() - 6 * 3_600_000).toISOString(),
    to: now.toISOString(),
  },
  radius_nm: 3,
  evidence_quality: "low",
  insufficient_reason: null,
  directional_inference: {
    supported: false,
    reason:
      "Confirmed observations are a median 300 s apart, so arrival and departure direction cannot be inferred.",
  },
  observation_cadence: {
    median_gap_seconds: 300,
    gap_count: 18,
    supported: false,
    reason:
      "Confirmed observations are a median 300 s apart, so arrival and departure direction cannot be inferred.",
  },
  candidates: [
    {
      runway_id: 10,
      designation: "01/19",
      runway_end: "01",
      heading_true_deg: 356,
      supporting_observations: 8,
      distinct_aircraft: 2,
      points: 42,
      first_observation_at: observed,
      last_observation_at: observed,
      temporal_coverage_seconds: 900,
      max_gap_seconds: 300,
      median_alignment_deg: 0,
      median_cross_track_m: 338.8,
      altitude_references: ["barometric_approximate"],
      evidence_quality: "low",
      explanation:
        "8 confirmed observations from 2 aircraft aligned within 0 degrees of true heading 356.",
    },
  ],
  ambiguity: { ambiguous: false, note: null, candidate_runways: [] },
  conflicts: {
    incompatible_heading: 24,
    ground_observations_excluded: 0,
    nearby_airport_interference: 0,
  },
  closed_runways: [],
  excluded_ground_observations: 0,
  explanation:
    "Low qualitative evidence. The stored cadence cannot establish a runway movement.",
  observations_considered: 24,
  truncated: false,
};
const sources = {
  reference: {
    source: "OurAirports",
    source_url: "https://ourairports.com/data/",
    dictionary_url: "https://ourairports.com/help/data-dictionary.html",
    license: "Public Domain",
    version: "ourairports-2026-11-26+9cd57b5d5553",
    retrieved_at: now.toISOString(),
    airport_count: 4,
    runway_count: 16,
    updated_at: now.toISOString(),
  },
  metar: provider,
  taf: { ...provider, product: "taf" },
  aircraft: {
    last_attempt_at: now.toISOString(),
    last_success_at: now.toISOString(),
    latest_observation_at: observed,
    monitored_regions: 2,
    poll_interval_seconds: 600,
    provider: "adsb.lol",
    quota_used: 2,
    quota_limit: 350,
  },
  recent_minutes: 75,
  stale_minutes: 120,
  notes: ["The browser never contacts the provider."],
};

async function mockApi(page: import("@playwright/test").Page) {
  const providerRequests: string[] = [];
  page.on("request", (request) => {
    const url = request.url();
    if (url.includes("aviationweather.gov") || url.includes("adsb.lol"))
      providerRequests.push(url);
  });
  await page.route("https://tiles.openfreemap.org/**", (route) =>
    route.abort(),
  );
  await page.route("**/api/skyline/**", (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path.endsWith("/airports/geojson"))
      return route.fulfill({
        json: {
          type: "FeatureCollection",
          features: [
            {
              type: "Feature",
              id: "KDCA",
              geometry: { type: "Point", coordinates: [-77.037697, 38.8521] },
              properties: {
                icao: "KDCA",
                iata: "DCA",
                name: airport.name,
                flight_category: "VFR",
                freshness: "recent",
                nearby_aircraft: 7,
                longitude: -77.037697,
                latitude: 38.8521,
              },
            },
          ],
          total: 1,
          radius_nm: 10,
          generated_at: now.toISOString(),
        },
      });
    if (path.endsWith("/airports/sources"))
      return route.fulfill({ json: sources });
    if (path.endsWith("/airports/KDCA/runways"))
      return route.fulfill({ json: runways });
    if (path.endsWith("/airports/KDCA/forecast"))
      return route.fulfill({ json: forecast });
    if (path.endsWith("/airports/KDCA/weather/history"))
      return route.fulfill({
        json: {
          icao: "KDCA",
          hours: 24,
          observation_count: 1,
          points: [
            {
              observation_time: observed,
              report_type: "METAR",
              temperature_c: 16.1,
              dewpoint_c: 0.6,
              wind_direction_deg: 320,
              wind_speed_kt: 15,
              wind_gust_kt: 28,
              visibility_sm: 10,
              ceiling_ft_agl: null,
              altimeter_hpa: 1010.9,
              flight_category: "VFR",
              flight_category_source: "provider",
            },
          ],
          truncated: false,
          attribution: "NOAA Aviation Weather Center",
        },
      });
    if (path.endsWith("/airports/KDCA/traffic/history"))
      return route.fulfill({ json: trafficHistory });
    if (path.endsWith("/airports/KDCA/traffic"))
      return route.fulfill({ json: traffic });
    if (path.endsWith("/airports/KDCA/runway-inference"))
      return route.fulfill({ json: inference });
    if (path.endsWith("/airports/KDCA/weather"))
      return route.fulfill({ json: weather });
    if (path.endsWith("/airports/KDCA")) return route.fulfill({ json: detail });
    if (path.endsWith("/airports"))
      return route.fulfill({
        json: {
          items: [airport],
          radius_nm: 10,
          generated_at: now.toISOString(),
          recent_minutes: 75,
          stale_minutes: 120,
          attribution: "NOAA Aviation Weather Center",
          reference_attribution: "OurAirports",
        },
      });
    if (path.endsWith("/source"))
      return route.fulfill({
        json: {
          state: "fresh",
          regions: [],
          last_success_at: now.toISOString(),
          quota_used: 0,
          quota_limit: 350,
          poll_interval_seconds: 600,
        },
      });
    if (path.endsWith("/geojson"))
      return route.fulfill({
        json: { features: [], total: 0, truncated: false },
      });
    if (path.endsWith("/history"))
      return route.fulfill({
        json: {
          region: null,
          hours: 24,
          bucket_seconds: 600,
          monitored_regions: 2,
          points: [],
          truncated: false,
        },
      });
    if (path.includes("/trail"))
      return route.fulfill({ json: { points: [], truncated: false } });
    return route.fulfill({
      json: {
        latest_position: null,
        stale: true,
        total: 0,
        airborne: 0,
        on_ground: 0,
      },
    });
  });
  return providerRequests;
}

test("airport workspace uses cached conditions, runway components and forecast groups", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const providerRequests = await mockApi(page);
  await page.goto("/skyline/airports/KDCA");
  await expect(
    page.getByRole("heading", {
      name: "Ronald Reagan Washington National Airport",
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.getByText("320° 15 G 28 kt").first()).toBeVisible();
  await expect(page.getByText(">10 SM").first()).toBeVisible();
  await expect(page.getByText("VFR").first()).toBeVisible();
  await expect(page.getByText("Observed nearby").first()).toBeVisible();
  await expect(page.getByText(/38 aircraft|7 aircraft/).first()).toBeVisible();

  await page.getByRole("tab", { name: /Weather/ }).click();
  await expect(
    page.getByText("METAR KDCA 071752Z 32015G28KT 10SM FEW050 16/01 A2985"),
  ).toBeVisible();
  await expect(page.getByText("Weather history")).toBeVisible();

  await page.getByRole("tab", { name: /Forecast/ }).click();
  await expect(page.getByText("Forecast timeline")).toBeVisible();
  await expect(
    page.getByRole("button", { name: /TEMPO/ }).first(),
  ).toBeVisible();
  await page.getByRole("button", { name: /TEMPO/ }).first().click();
  await expect(page.locator(".forecast-detail").first()).toBeVisible();
  await expect(page.getByText("TSRA", { exact: true }).first()).toBeVisible();
  await page.getByLabel(/Airport-local time/).check();
  await expect(page.getByText(/America\/New_York/).first()).toBeVisible();

  await page.getByRole("tab", { name: /Runways/ }).click();
  await expect(
    page.getByRole("heading", { name: "Published runways" }),
  ).toBeVisible();
  await expect(page.getByText("Headwind 8.4 kt")).toBeVisible();
  await expect(page.getByText("12.4 kt from left")).toBeVisible();
  await expect(
    page.getByText(
      "Experimental observed-track inference — not official runway status.",
    ),
  ).toBeVisible();
  await expect(page.getByText("Low evidence").first()).toBeVisible();
  await page.getByText("Methodology and limitations", { exact: true }).click();
  await expect(
    page.getByText(/Only confirmed stored airborne fixes are considered/),
  ).toBeVisible();

  await page.getByRole("tab", { name: /Traffic/ }).click();
  await expect(page.getByText("Unique observed")).toBeVisible();
  await expect(page.getByText("TEST1")).toBeVisible();
  await expect(page.getByText("Observed traffic history")).toBeVisible();
  await page.getByRole("row", { name: /TEST1/ }).click();
  await expect(
    page.getByRole("button", { name: "Open aircraft in radar inspector" }),
  ).toBeVisible();

  await page.getByRole("tab", { name: /Sources/ }).click();
  await expect(page.getByText("OurAirports").first()).toBeVisible();
  await expect(page.getByText("Last METAR success")).toBeVisible();

  expect(providerRequests).toEqual([]);
  expect(errors).toEqual([]);
});

test("airport comparison, favorites and mobile layout persist without overflow", async ({
  page,
}) => {
  const providerRequests = await mockApi(page);
  await page.goto("/skyline/airports");
  await expect(page.getByText("Compare configured airports")).toBeVisible();
  await page.getByRole("button", { name: "Sort by Wind" }).click();
  await expect(
    page.getByRole("table", { name: "Airport comparison · sortable" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Add KDCA to favorites" }).click();
  await expect(
    page.getByRole("button", { name: "Remove KDCA from favorites" }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Remove KDCA from favorites" }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByLabel("Favorites only").check();
  await expect(page.locator(".airport-card-code").first()).toContainText(
    "KDCA",
  );

  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: /KDCA/ }).first().click();
  await expect(page.getByRole("tab", { name: /Runways/ })).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  expect(providerRequests).toEqual([]);
});

test("airport workspace explains missing forecast and source failures", async ({
  page,
}) => {
  await mockApi(page);
  await page.unroute("**/api/skyline/**");
  await page.route("**/api/skyline/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/airports/KDCA/forecast"))
      return route.fulfill({
        status: 404,
        json: { detail: "No stored forecast for this airport" },
      });
    if (path.endsWith("/airports/KDCA/runway-inference"))
      return route.fulfill({
        status: 503,
        json: { detail: "Inference unavailable" },
      });
    if (path.endsWith("/airports/KDCA/weather"))
      return route.fulfill({ status: 404, json: { detail: "No observation" } });
    if (path.endsWith("/airports/KDCA/runways"))
      return route.fulfill({ json: runways });
    if (path.endsWith("/airports/KDCA/weather/history"))
      return route.fulfill({
        json: {
          icao: "KDCA",
          hours: 24,
          observation_count: 0,
          points: [],
          truncated: false,
          attribution: "NOAA Aviation Weather Center",
        },
      });
    if (path.endsWith("/airports/KDCA/traffic"))
      return route.fulfill({ json: traffic });
    if (path.endsWith("/airports/KDCA/traffic/history"))
      return route.fulfill({ json: trafficHistory });
    if (path.endsWith("/airports/KDCA")) return route.fulfill({ json: detail });
    if (path.endsWith("/airports"))
      return route.fulfill({
        json: {
          items: [airport],
          radius_nm: 10,
          generated_at: now.toISOString(),
          recent_minutes: 75,
          stale_minutes: 120,
          attribution: "",
          reference_attribution: "",
        },
      });
    if (path.endsWith("/airports/sources"))
      return route.fulfill({ json: sources });
    if (path.endsWith("/source"))
      return route.fulfill({
        json: {
          state: "fresh",
          regions: [],
          last_success_at: null,
          quota_used: 0,
          quota_limit: 350,
          poll_interval_seconds: 600,
        },
      });
    if (path.endsWith("/geojson"))
      return route.fulfill({
        json: { features: [], total: 0, truncated: false },
      });
    return route.fulfill({
      json: {
        state: "waiting",
        regions: [],
        quota_used: 0,
        quota_limit: 350,
        poll_interval_seconds: 600,
        latest_position: null,
        stale: true,
        total: 0,
        airborne: 0,
        on_ground: 0,
        points: [],
        truncated: false,
      },
    });
  });
  await page.goto("/skyline/airports/KDCA");
  await page.getByRole("tab", { name: /Forecast/ }).click();
  await expect(
    page.getByText(
      "No terminal aerodrome forecast is stored for this airport.",
    ),
  ).toBeVisible();
  await page.getByRole("tab", { name: /Runways/ }).click();
  await expect(page.getByText("Runway inference unavailable.")).toBeVisible();
});

test("radar remains operational after visiting airport intelligence", async ({
  page,
}) => {
  await mockApi(page);
  await page.goto("/skyline/airports");
  await page.getByRole("link", { name: "Radar", exact: true }).click();
  await expect(page.getByRole("heading", { name: "SKYLINE" })).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Interactive world map", exact: true }),
  ).toBeVisible();
});

test("keeps the airport map usable at tablet and small-laptop widths", async ({
  page,
}) => {
  await mockApi(page);
  await page.setViewportSize({ width: 991, height: 800 });
  await page.goto("/skyline/airports/KDCA");
  const map = await page.locator(".airport-map").boundingBox();
  expect(map?.width ?? 0).toBeGreaterThan(500);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(991);
});

test("opens airport intelligence from the radar header", async ({ page }) => {
  await mockApi(page);
  await page.goto("/skyline");
  await page.getByRole("link", { name: "Airports", exact: true }).click();
  await expect(page).toHaveURL(/\/skyline\/airports$/);
  await expect(page.locator(".airport-card").first()).toBeVisible();
});

test("opens an airport from a radar map marker and remembers it", async ({
  page,
}) => {
  await mockApi(page);
  await page.addInitScript(() =>
    localStorage.setItem(
      "nexus-airports-v1",
      JSON.stringify({ state: { lastAirport: "KIAD" }, version: 0 }),
    ),
  );
  await page.goto("/skyline");
  await page.getByLabel("Airport preset").selectOption("DCA");
  await page.waitForTimeout(1200);
  const map = await page.locator(".map-stage").boundingBox();
  await page.mouse.click(
    (map?.x ?? 0) + (map?.width ?? 0) / 2,
    (map?.y ?? 0) + (map?.height ?? 0) / 2,
  );
  await expect(page).toHaveURL(/\/skyline\/airports\/KDCA$/);
  const stored = await page.evaluate(() =>
    JSON.parse(localStorage.getItem("nexus-airports-v1") ?? "{}"),
  );
  expect(stored.state.lastAirport).toBe("KDCA");
  await page.getByRole("button", { name: "Close airport" }).click();
  await expect(page.locator(".airport-card.selected")).toContainText("KDCA");
});
