import { expect, test, type Page, type Route } from "@playwright/test";

const NOW = "2026-12-08T12:00:00Z";
const inspector = (page: Page) =>
  page.getByRole("complementary", { name: "Radar inspector" });

const product = {
  provider: "nowcoast",
  product: "conus_base_reflectivity_mosaic",
  title: "Base reflectivity",
  description: "Deterministic fixture",
  crs: "EPSG:3857",
  image_format: "image/png",
  temporal_support: "provider",
  attribution: "Fixture",
  license_name: null,
  license_url: null,
  homepage: null,
  coverage: { west: -80, south: 36, east: -74, north: 41 },
  url_template: "https://nowcoast.noaa.gov/fixture/{z}/{x}/{y}.png",
  enabled: true,
  frame_count: 0,
  newest_frame_at: null,
};

const status = {
  generated_at: NOW,
  state: "ok",
  partial: false,
  counts: {
    stations: 0,
    observations: 0,
    locations: 0,
    forecast_runs: 0,
    forecast_values: 0,
    alerts_total: 0,
    alerts_active: 0,
    raster_products: 1,
    raster_frames: 0,
  },
  providers: [],
  latest: {},
  issues: [],
  attribution: [],
};

const frames = {
  generated_at: NOW,
  state: "ok",
  products: [product],
  frames: [],
  truncated: false,
  sources: [],
  issues: [],
};

const locations = { generated_at: NOW, state: "ok", items: [] };
const stations = {
  generated_at: NOW,
  state: "ok",
  total: 0,
  truncated: false,
  items: [],
};
const alertFeed = {
  type: "FeatureCollection",
  generated_at: NOW,
  feed_state: "ok",
  issues: [],
  features: [],
};

function intel(name: string) {
  return {
    generated_at: NOW,
    state: "ok",
    place: {
      kind: "point",
      name,
      latitude: 38.9,
      longitude: -77,
      timezone: "UTC",
      timezone_label: "UTC",
      slug: null,
    },
    observed: {
      station: null,
      latest: null,
      history: [],
      distance_km: null,
      stale: false,
      incomplete: true,
      note: null,
    },
    modeled: null,
    hourly: null,
    daily: null,
    alerts: [],
    nearby: [],
    sources: [],
    issues: [],
    caveats: [],
  };
}

async function mockProviderRoutes(
  page: Page,
  point: (route: Route) => Promise<void>,
) {
  await page.route("**/api/storm/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/storm/point") return point(route);
    if (path === "/api/storm/status") return route.fulfill({ json: status });
    if (path === "/api/storm/radar/frames")
      return route.fulfill({ json: frames });
    if (path === "/api/storm/locations") {
      return route.fulfill({ json: locations });
    }
    if (path === "/api/storm/stations") {
      return route.fulfill({ json: stations });
    }
    if (path === "/api/storm/alerts/geojson") {
      return route.fulfill({ json: alertFeed });
    }
    if (path === "/api/storm/geocode") {
      return route.fulfill({
        json: {
          query: "",
          generated_at: NOW,
          items: [],
          cached: false,
          source: {},
        },
      });
    }
    return route.fulfill({ status: 404, json: { detail: "fixture route" } });
  });
  await page.route("**/api/health", (route) =>
    route.fulfill({ json: { status: "ok" } }),
  );
  await page.route("**/api/ready", (route) =>
    route.fulfill({ json: { status: "ready" } }),
  );
  await page.route("**/api/release", (route) =>
    route.fulfill({
      json: {
        version: "0.1.0",
        commit: null,
        build_date: null,
        migration: "fixture",
        modules: ["STORM"],
        required_env: [],
        recommended_env: [],
        known_limitations: [],
        source: "development",
      },
    }),
  );
  await page.route("https://**/*", (route) => route.abort());
}

async function openStorm(page: Page) {
  await page.goto("/storm?lat=38.9&lon=-77&name=Test%20Point&tz=UTC");
  await expect(page.getByRole("heading", { name: "Storm" })).toBeVisible();
  await expect(page.getByLabel("Storm radar workspace")).toBeVisible();
}

test("shows a bounded loading state and then the successful point forecast", async ({
  page,
}) => {
  await mockProviderRoutes(page, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 450));
    await route.fulfill({ json: intel("Test Point") });
  });
  await openStorm(page);
  await expect(inspector(page)).toContainText("Loading location intelligence");
  await expect(
    inspector(page).getByRole("heading", { name: "Test Point" }),
  ).toBeVisible();
  await expect(inspector(page)).not.toContainText(
    "Loading location intelligence",
  );
});

test("HTTP 503 leaves an explicit unavailable state instead of loading forever", async ({
  page,
}) => {
  await mockProviderRoutes(page, (route) =>
    route.fulfill({ status: 503, json: { detail: "provider unavailable" } }),
  );
  await openStorm(page);
  const alert = inspector(page).getByRole("alert");
  await expect(alert).toContainText("temporarily unavailable", {
    timeout: 10_000,
  });
  await expect(inspector(page)).not.toContainText(
    "Loading location intelligence",
  );
  await expect(
    inspector(page).getByRole("button", { name: "Retry weather data" }),
  ).toBeVisible();
});

test("HTTP 429 is reported with provider retry guidance", async ({ page }) => {
  await mockProviderRoutes(page, (route) =>
    route.fulfill({
      status: 429,
      headers: { "Retry-After": "1" },
      json: { detail: "slow down" },
    }),
  );
  await openStorm(page);
  await expect(inspector(page).getByRole("alert")).toContainText(
    "Too many weather requests",
    { timeout: 10_000 },
  );
});

test("a provider that never responds reaches the bounded timeout state", async ({
  page,
}) => {
  await page.clock.install();
  await mockProviderRoutes(page, () => new Promise(() => {}));
  await openStorm(page);
  await expect(inspector(page)).toContainText("Loading location intelligence");
  // One timeout, the automatic retry delay, then the retry timeout. runFor()
  // advances timers scheduled by the first failure as well.
  await page.clock.runFor(32_000);
  await expect(inspector(page).getByRole("alert")).toContainText("timed out", {
    timeout: 5_000,
  });
  await expect(inspector(page)).not.toContainText(
    "Loading location intelligence",
  );
});

test("a malformed response is explicit and does not loop", async ({ page }) => {
  await mockProviderRoutes(page, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: "{",
    }),
  );
  await openStorm(page);
  await expect(inspector(page).getByRole("alert")).toContainText(
    "unexpected format",
    { timeout: 10_000 },
  );
  await expect(inspector(page)).not.toContainText(
    "Loading location intelligence",
  );
});

test("keeps stale data visible and recovers after an explicit retry", async ({
  page,
}) => {
  let failing = false;
  let name = "Initial Point";
  await mockProviderRoutes(page, (route) => {
    if (failing) {
      return route.fulfill({ status: 503, json: { detail: "down" } });
    }
    return route.fulfill({ json: intel(name) });
  });
  await openStorm(page);
  await expect(
    inspector(page).getByRole("heading", { name: "Initial Point" }),
  ).toBeVisible();

  await page
    .getByRole("button", { name: "Close forecast and analysis" })
    .click();
  failing = true;
  await inspector(page)
    .getByRole("button", { name: "Refresh location intelligence" })
    .click();
  await expect(inspector(page).getByRole("alert")).toBeVisible({
    timeout: 10_000,
  });
  await expect(inspector(page)).toContainText("last successful snapshot");
  await expect(
    inspector(page).getByRole("heading", { name: "Initial Point" }),
  ).toBeVisible();

  failing = false;
  name = "Recovered Point";
  await inspector(page)
    .getByRole("button", { name: "Retry weather data" })
    .click();
  await expect(
    inspector(page).getByRole("heading", { name: "Recovered Point" }),
  ).toBeVisible({ timeout: 10_000 });
  await expect(inspector(page).getByRole("alert")).toHaveCount(0);
});
