import { expect, test, type Page } from "@playwright/test";

const provider = "https://tiles.openfreemap.org/**";

test.beforeEach(async ({ page }) => {
  await page.route(
    /\/api\/earthquakes(?:\/(?:source|geojson|summary))?(?:\?.*)?$/,
    (route) => {
      const { pathname, searchParams } = new URL(route.request().url());
      const window = {
        start: searchParams.get("start"),
        end: searchParams.get("end"),
      };
      const fixture = pathname.endsWith("/source")
        ? { state: "fresh", last_success_at: new Date().toISOString() }
        : pathname.endsWith("/geojson")
          ? { features: [], total: 0, truncated: false }
          : pathname.endsWith("/summary")
            ? {
                window,
                total: 0,
                magnitude_bins: {
                  below_2: 0,
                  "2_to_4": 0,
                  "4_to_6": 0,
                  "6_and_above": 0,
                  unknown: 0,
                },
                depth_count: 0,
                depth_mean_km: null,
                depth_min_km: null,
                depth_max_km: null,
              }
            : { items: [], total: 0, offset: 0, limit: 30, window };
      return route.fulfill({ json: fixture });
    },
  );
});

async function blockMapProvider(page: Page) {
  await page.route(provider, (route) => route.abort("failed"));
}

async function openFallback(page: Page) {
  await blockMapProvider(page);
  await page.goto("/");
  await expect(
    page.getByLabel("Source availability and freshness"),
  ).toContainText("Local fallback");
}

test("serves the console and working map on provider failure", async ({
  page,
  request,
}) => {
  const health = await request.get("/api/health");
  expect(health.status()).toBe(200);
  expect(await health.json()).toEqual({ status: "ok" });
  const ready = await request.get("/api/ready");
  expect(ready.status()).toBe(200);
  expect(await ready.json()).toEqual({ status: "ready" });
  expect((await request.get("/api/unknown")).status()).toBe(404);

  const fallbackGeoJson = page.waitForResponse(
    (response) =>
      response.url().endsWith("/data/ne_110m_land.geojson") && response.ok(),
  );
  await openFallback(page);
  const geography = await (await fallbackGeoJson).json();
  expect(geography.features.length).toBeGreaterThan(100);
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "System status, Services ready" }),
  ).toBeVisible();
  await expect(
    page.getByText("No stored earthquakes match this window and filters."),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Natural Earth" })).toBeVisible();
  const map = page.getByRole("region", { name: "Interactive world map" });
  expect((await map.boundingBox())?.height).toBeGreaterThan(250);
  const position = page.getByLabel("Map position");
  const beforeZoom = await position.innerText();
  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(position).not.toHaveText(beforeZoom, { useInnerText: true });
  await page.getByRole("button", { name: "Reset camera" }).click();
  await expect(position).toHaveText(beforeZoom, { useInnerText: true });
  const area = await map.boundingBox();
  if (!area) throw new Error("Map viewport is missing");
  await page.mouse.move(area.x + area.width / 2, area.y + area.height / 2);
  await page.mouse.down();
  await page.mouse.move(
    area.x + area.width / 2 + 90,
    area.y + area.height / 2 + 25,
    { steps: 8 },
  );
  await page.mouse.up();
  await expect(position).not.toHaveText(beforeZoom, { useInnerText: true });
  await page.getByRole("button", { name: "Collapse event stream" }).click();
  await expect(
    page.getByText("No stored earthquakes match this window and filters."),
  ).not.toBeVisible();
  await page.getByRole("button", { name: "Expand event stream" }).click();
  await expect(
    page.getByText("No stored earthquakes match this window and filters."),
  ).toBeVisible();
});

test("loads a configured OpenFreeMap style, attribution and local layers, then retries cleanly", async ({
  page,
}) => {
  const source = "https://tiles.openfreemap.org/test/geography.geojson";
  let failSource = false;
  await page.route(provider, (route) => {
    if (route.request().url() === "https://tiles.openfreemap.org/styles/dark") {
      return route.fulfill({
        json: {
          version: 8,
          sources: {
            test: {
              type: "geojson",
              data: failSource ? source : "/data/ne_110m_land.geojson",
              attribution:
                '<a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
            },
          },
          layers: [
            {
              id: "land",
              type: "fill",
              source: "test",
              paint: { "fill-color": "#273d4b" },
            },
          ],
        },
      });
    }
    return route.abort("failed");
  });
  await page.goto("/");
  const footer = page.getByLabel("Source availability and freshness");
  await expect(footer).toContainText("OpenFreeMap available");
  await expect(page.getByRole("link", { name: "OpenStreetMap" })).toBeVisible();
  const basemap = page.getByRole("combobox", { name: "Basemap" });
  await basemap.selectOption("local");
  await expect(footer).toContainText("Local geography");
  failSource = true;
  await basemap.selectOption("online");
  await expect(footer).toContainText("Local fallback");
  failSource = false;
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(footer).toContainText("OpenFreeMap available");
  await expect(page.getByRole("list", { name: "Map legend" })).toContainText(
    "Reference cities",
  );
});

test("shows a disconnected API and lets the user retry a failed local map", async ({
  page,
}) => {
  await blockMapProvider(page);
  await page.route("**/api/health", (route) => route.abort("failed"));
  const geography = "**/data/ne_110m_land.geojson";
  await page.route(geography, (route) => route.abort("failed"));
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "System status, Disconnected" }),
  ).toBeVisible();
  await expect(
    page.getByLabel("Source availability and freshness"),
  ).toContainText("Basemap unavailable", { timeout: 12_000 });
  await expect(page.getByRole("button", { name: "Zoom in" })).toBeDisabled();
  await page.unroute(geography);
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(page.getByRole("button", { name: "Zoom in" })).toBeEnabled();
  await expect(
    page.getByLabel("Source availability and freshness"),
  ).toContainText("Local fallback");
});

test("applies geographic presets and restores display preferences on reload", async ({
  page,
}) => {
  await openFallback(page);
  const presets = page.getByRole("group", { name: "Geographic presets" });
  const region = page.getByLabel("Active region");
  for (const name of [
    "North America",
    "Europe",
    "Asia-Pacific",
    "World",
    "Washington DC",
    "Atlanta",
  ]) {
    const button = presets.getByRole("button", { name, exact: true });
    await button.click();
    await expect(button).toHaveAttribute("aria-pressed", "true");
    await expect(region).toHaveText(name);
  }
  await expect(page.getByLabel("Map position")).toContainText("33.75° N");
  await page.getByRole("checkbox", { name: "Coordinate grid" }).uncheck();
  await page.getByRole("button", { name: "Collapse inspector" }).click();
  await page.reload();
  await expect(region).toHaveText("Atlanta");
  await expect(
    page.getByRole("checkbox", { name: "Coordinate grid" }),
  ).not.toBeChecked();
  await expect(
    page.getByRole("list", { name: "Map legend" }),
  ).not.toContainText("Coordinate grid");
  await expect(
    page.getByRole("button", { name: "Show inspector" }),
  ).toBeVisible();
  await expect(page.getByLabel("Map position")).toContainText("33.75° N");
});

test("selects events both from the stream and the map with demo mode isolated", async ({
  page,
}) => {
  await openFallback(page);
  await page.getByRole("button", { name: "Event filters" }).click();
  await page.getByRole("checkbox", { name: /Demo mode/ }).check();
  await page.getByRole("button", { name: "Seismic", exact: true }).click();
  await page.getByRole("button", { name: "Close event filters" }).click();
  await expect(page.getByText("Demo mode · synthetic events")).toBeVisible();
  const stream = page.getByRole("region", { name: "Event stream" });
  const quake = stream.getByRole("button", { name: /Seismic exercise/ });
  await expect(
    stream.getByRole("button", { name: /Weather exercise/ }),
  ).toHaveCount(0);
  await quake.click();
  const inspector = page.getByRole("complementary", { name: "Inspector" });
  await expect(
    inspector.getByRole("heading", { name: "Seismic exercise" }),
  ).toBeVisible();
  await expect(quake).toHaveAttribute("aria-pressed", "true");
  await inspector.getByRole("button", { name: "Focus on map" }).click();
  await expect(page.getByLabel("Map position")).toContainText("45.10° N");
  await inspector.getByRole("button", { name: "Clear selection" }).click();
  await expect(quake).toHaveAttribute("aria-pressed", "false");
  const bounds = await page
    .getByRole("region", { name: "Interactive world map" })
    .boundingBox();
  if (!bounds) throw new Error("Map did not render");
  await page.mouse.click(
    bounds.x + bounds.width / 2,
    bounds.y + bounds.height / 2,
  );
  await expect(quake).toHaveAttribute("aria-pressed", "true");
  await expect(inspector.getByText("Synthetic demo event")).toBeVisible();
  await page.reload();
  await expect(
    page.getByText("No stored earthquakes match this window and filters."),
  ).toBeVisible();
  await expect(page.getByText("Demo mode · synthetic events")).toHaveCount(0);
});

test("navigates all module routes and supports keyboard commands and city search", async ({
  page,
}) => {
  await openFallback(page);
  const modules = page.getByRole("navigation", { name: "Modules" });
  for (const name of [
    "Skyline",
    "Storm",
    "Signal",
    "Quant",
    "Sentinel",
    "Archive",
    "Watchtower",
  ]) {
    await modules.getByRole("link", { name, exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`/${name.toLowerCase()}$`));
    await expect(page.getByRole("heading", { name })).toBeVisible();
    if (name === "Storm")
      await expect(page.getByLabel("Storm radar workspace")).toBeVisible();
    if (name !== "Skyline" && name !== "Storm")
      await expect(page.getByText("Future module")).toBeVisible();
  }
  await page.reload();
  await expect(page.getByRole("heading", { name: "Watchtower" })).toBeVisible();
  await page.keyboard.press("Control+k");
  const command = page.getByRole("combobox", { name: "Search commands" });
  await expect(command).toBeFocused();
  await command.fill("overview");
  await command.press("Enter");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.getByRole("button", { name: "Find a place" }).click();
  const places = page.getByRole("combobox", { name: "Search local places" });
  await places.fill("London");
  await places.press("Enter");
  await expect(page.getByRole("heading", { name: "London" })).toBeVisible();
  await expect(page.getByLabel("Map position")).toContainText("51.51° N");
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Watchtower" })).toBeVisible();
});

test("uses wallboard and fullscreen and shows actual degraded service status", async ({
  page,
}) => {
  await page.route("**/api/ready", (route) =>
    route.fulfill({ status: 503, json: { status: "unavailable" } }),
  );
  await openFallback(page);
  await page
    .getByRole("button", { name: "System status, Database unavailable" })
    .click();
  const services = page.getByRole("dialog", { name: "System status" });
  await expect(services.getByText("Reachable", { exact: true })).toBeVisible();
  await expect(
    services.getByText("Unavailable", { exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Wallboard mode" }).click();
  await expect(
    page.getByRole("navigation", { name: "Modules" }),
  ).not.toBeVisible();
  await page.getByRole("button", { name: "Exit wallboard" }).click();
  await expect(page.getByRole("navigation", { name: "Modules" })).toBeVisible();
  await page.getByRole("button", { name: "Fullscreen map" }).click();
  await expect(
    page.getByRole("button", { name: "Exit fullscreen" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Exit fullscreen" }).click();
  await expect(
    page.getByRole("button", { name: "Fullscreen map" }),
  ).toBeVisible();
});

test("shows release identity and known limitations in system status", async ({
  page,
}) => {
  await page.route("**/api/release", (route) =>
    route.fulfill({
      json: {
        version: "0.1.0",
        commit: "a".repeat(40),
        build_date: "2026-12-08T12:34:56Z",
        migration: "0008_storm_alert_intelligence",
        modules: ["ATLAS", "SKYLINE", "Airport Intelligence", "STORM"],
        required_env: ["NEXUS_DB_APP_PASSWORD"],
        recommended_env: ["NEXUS_STORM_ENABLED"],
        known_limitations: ["Private network access is required."],
        source: "image",
      },
    }),
  );
  await openFallback(page);
  await page.getByRole("button", { name: /System status/ }).click();
  const services = page.getByRole("dialog", { name: "System status" });
  await expect(
    services.getByRole("heading", { name: "Release" }),
  ).toBeVisible();
  await expect(services.getByText("0.1.0", { exact: true })).toBeVisible();
  await expect(
    services.getByText("0008_storm_alert_intelligence", { exact: true }),
  ).toBeVisible();
  await expect(
    services.getByText("ATLAS, SKYLINE, Airport Intelligence, STORM", {
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    services.getByText("Known limitations (1)", { exact: true }),
  ).toBeVisible();
});

test("offers full-width map and touch-friendly mobile sheets without overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await openFallback(page);
  const dock = page.getByRole("navigation", { name: "Map panels" });
  await expect(dock).toBeVisible();
  expect(
    (
      await page
        .getByRole("region", { name: "Interactive world map" })
        .boundingBox()
    )?.width,
  ).toBe(375);
  await expect(page.getByLabel("Map position")).toContainText(/Zoom -0\./);
  await dock.getByRole("button", { name: "Layers" }).click();
  const layers = page.getByRole("dialog", { name: "Map layers" });
  await layers.getByRole("button", { name: "Washington DC" }).click();
  await expect(layers).not.toBeVisible();
  await expect(page.getByLabel("Active region")).toHaveText("Washington DC");
  await dock.getByRole("button", { name: "Event filters" }).click();
  await page.getByRole("checkbox", { name: /Demo mode/ }).check();
  await page.getByRole("button", { name: "Close event filters" }).click();
  await dock.getByRole("button", { name: "Events" }).click();
  await page
    .getByRole("dialog", { name: "Event stream" })
    .getByRole("button", { name: /Weather exercise/ })
    .click();
  await expect(
    page
      .getByRole("dialog", { name: "Details" })
      .getByRole("heading", { name: "Weather exercise" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Close details" }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    375,
  );
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});
