import { expect, test, type Page } from "@playwright/test";

async function mockAtlas(
  page: Page,
  options: { stale?: boolean; gate?: Promise<void> } = {},
) {
  const time = new Date(Date.now() - 3600_000).toISOString();
  const catalog = [
    {
      id: 601,
      source_event_id: "test-dc",
      title: "Capital region test earthquake",
      place: "Capital region",
      longitude: -77.0365,
      latitude: 38.8977,
      magnitude: 5.2,
      depth_km: 18,
    },
    {
      id: 602,
      source_event_id: "test-dc-north",
      title: "Nearby test earthquake",
      place: "Northern region",
      longitude: -77.011,
      latitude: 38.945,
      magnitude: 2.2,
      depth_km: 4,
    },
  ].map((event) => ({
    ...event,
    occurred_at: time,
    source_updated_at: time,
    last_observed_at: time,
    source_url: `https://earthquake.usgs.gov/earthquakes/eventpage/${event.source_event_id}`,
  }));
  await page.route("https://tiles.openfreemap.org/**", (route) =>
    route.abort("failed"),
  );
  await page.route(
    /\/api\/earthquakes(?:\/[^?]+)?(?:\?.*)?$/,
    async (route) => {
      const { pathname, searchParams } = new URL(route.request().url());
      if (pathname.endsWith("/source"))
        return route.fulfill({
          json: {
            state: options.stale ? "stale" : "fresh",
            last_success_at: time,
            consecutive_failures: options.stale ? 2 : 0,
          },
        });
      await options.gate;
      const selected = catalog.filter(
        (event) =>
          event.magnitude >= Number(searchParams.get("min_magnitude") || -10) &&
          event.depth_km >= Number(searchParams.get("min_depth") || -20) &&
          event.place
            .toLowerCase()
            .includes((searchParams.get("q") || "").toLowerCase()),
      );
      const window = {
        start: searchParams.get("start"),
        end: searchParams.get("end"),
      };
      if (pathname.endsWith("/geojson"))
        return route.fulfill({
          json: {
            total: selected.length,
            truncated: false,
            features: selected.map((event) => ({
              id: event.id,
              geometry: { coordinates: [event.longitude, event.latitude] },
              properties: event,
            })),
          },
        });
      if (pathname.endsWith("/summary"))
        return route.fulfill({
          json: {
            window,
            total: selected.length,
            first_matching_at: time,
            last_matching_at: time,
            depth_count: selected.length,
            depth_mean_km: selected.length === 1 ? 18 : 11,
            depth_min_km: selected.length === 1 ? 18 : 4,
            depth_max_km: 18,
            magnitude_bins: {
              below_2: 0,
              "2_to_4": selected.length > 1 ? 1 : 0,
              "4_to_6": selected.length ? 1 : 0,
              "6_and_above": 0,
              unknown: 0,
            },
          },
        });
      const detail = catalog.find((event) => pathname.endsWith(`/${event.id}`));
      return route.fulfill({
        json: detail ?? {
          items: selected,
          total: selected.length,
          limit: 30,
          offset: 0,
          window,
        },
      });
    },
  );
}

test("renders selectable USGS map markers and filters the list, map, and statistics", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await mockAtlas(page);
  await page.goto("/atlas");
  await expect(
    page.getByRole("heading", { name: "Atlas", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("2 matching · Past 24 hours")).toBeVisible();
  await expect(
    page
      .getByRole("list", { name: "USGS earthquake observations" })
      .getByRole("button"),
  ).toHaveCount(2);
  await expect(
    page.getByLabel("Source availability and freshness"),
  ).toContainText("USGS synced");

  await expect(page.getByRole("button", { name: "Zoom in" })).toBeEnabled();
  await page
    .getByRole("button", { name: "Washington DC", exact: true })
    .click();
  await expect(page).toHaveURL(/\/atlas$/);
  await expect(page.getByLabel("Map position")).toContainText("Zoom 10.0");
  const map = await page
    .getByRole("region", { name: "Interactive world map" })
    .boundingBox();
  if (!map) throw new Error("Map canvas has no bounds");
  for (let step = 0; step < 6; step++)
    await page.getByRole("button", { name: "Zoom out" }).click();
  await expect(page.getByLabel("Map position")).toContainText("Zoom 4.0");
  await page.mouse.click(map.x + map.width / 2, map.y + map.height / 2);
  await expect(page.getByLabel("Map position")).not.toContainText("Zoom 4.0");
  await page.getByRole("button", { name: "Reset camera" }).click();
  await expect(page.getByLabel("Map position")).toContainText("Zoom 10.0");
  await page.mouse.click(map.x + map.width / 2, map.y + map.height / 2);
  const inspector = page.getByRole("complementary", { name: "Inspector" });
  await expect(
    inspector.getByRole("heading", { name: "Capital region test earthquake" }),
  ).toBeVisible();
  await expect(
    inspector.getByRole("link", { name: "Original USGS event" }),
  ).toHaveAttribute(
    "href",
    "https://earthquake.usgs.gov/earthquakes/eventpage/test-dc",
  );
  await expect(
    inspector.getByText("18.0 km", { exact: true }).first(),
  ).toBeVisible();

  await page.getByRole("button", { name: "Event filters" }).click();
  await page
    .getByRole("searchbox", { name: "Search earthquakes" })
    .fill("capital");
  await page.getByLabel("Observation period").selectOption("168");
  await page.getByLabel("Minimum magnitude").fill("4");
  await page.getByLabel("Minimum depth (km)").fill("10");
  const filtered = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return (
      url.pathname.endsWith("/geojson") &&
      url.searchParams.get("min_magnitude") === "4" &&
      url.searchParams.get("min_depth") === "10"
    );
  });
  await page.getByRole("button", { name: "Apply filters" }).click();
  const query = new URL((await filtered).url()).searchParams;
  expect(query.get("q")).toBe("capital");
  expect(Date.parse(query.get("end")!) - Date.parse(query.get("start")!)).toBe(
    7 * 86400_000,
  );
  await expect(page.getByText("1 matching · Past 7 days")).toBeVisible();
  await expect(
    inspector.getByRole("heading", { name: "Magnitude distribution" }),
  ).toBeVisible();
  await expect(
    inspector.getByRole("heading", { name: "Depth statistics · 1 known" }),
  ).toBeVisible();
});

test("shows a loading and stale source state without replacing stored observations", async ({
  page,
}) => {
  let release = () => {};
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await mockAtlas(page, { stale: true, gate });
  await page.goto("/");
  await expect(
    page.getByText("Loading earthquake observations…"),
  ).toBeVisible();
  await expect(
    page.getByText(/USGS observations may be stale.*Last successful sync/),
  ).toBeVisible();
  release();
  await expect(page.getByText("2 matching · Past 24 hours")).toBeVisible();
  await expect(
    page.getByRole("list", { name: "USGS earthquake observations" }),
  ).toBeVisible();
  await expect(page.getByText(/USGS observations may be stale/)).toBeVisible();
});
