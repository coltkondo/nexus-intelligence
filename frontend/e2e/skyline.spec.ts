import { test, expect } from "@playwright/test";
test("SKYLINE cached observations support selection, filtering, trails and mobile inspection", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("https://tiles.openfreemap.org/**", (r) => r.abort());
  const p = {
    identifier: "a00001",
    callsign: "RECORDED1",
    aircraft_type: "E55P",
    latitude: 38.9,
    longitude: -77.04,
    barometric_altitude_m: 3000,
    geometric_altitude_m: null,
    ground_speed_mps: 120,
    ground_track_deg: 90,
    vertical_rate_mps: null,
    on_ground: false,
    stale: true,
    observed_at: "2026-12-06T12:00:00Z",
    collected_at: "2026-12-06T12:01:00Z",
  };
  await page.route("**/api/skyline/**", (r) => {
    const path = new URL(r.request().url()).pathname;
    const json = path.endsWith("/summary")
      ? { total: 1, airborne: 1, on_ground: 0 }
      : path.endsWith("/source")
        ? {
            state: "paused",
            regions: [
              {
                slug: "washington-dc",
                name: "Washington",
                latitude: 38.9,
                longitude: -77.04,
                radius_nm: 45,
              },
            ],
            quota_used: 2,
            quota_limit: 350,
            poll_interval_seconds: 600,
            last_success_at: p.collected_at,
          }
        : path.endsWith("/geojson")
          ? {
              features:
                new URL(r.request().url()).searchParams.get("q") === "missing"
                  ? []
                  : [{ properties: p }],
              total:
                new URL(r.request().url()).searchParams.get("q") === "missing"
                  ? 0
                  : 1,
              truncated: false,
            }
          : path.endsWith("/history")
            ? {
                region: null,
                hours: 24,
                bucket_seconds: 600,
                monitored_regions: 2,
                truncated: false,
                points: [
                  {
                    collected_at: "2026-12-06T11:50:00Z",
                    total: 2,
                    airborne: 1,
                    on_ground: 1,
                    ground_status_unknown: 0,
                    regions: 2,
                  },
                  {
                    collected_at: "2026-12-06T12:00:00Z",
                    total: 1,
                    airborne: 1,
                    on_ground: 0,
                    ground_status_unknown: 0,
                    regions: 2,
                  },
                ],
              }
            : path.endsWith("/trail")
              ? {
                  points: [
                    p,
                    {
                      ...p,
                      longitude: -77.02,
                      observed_at: "2026-12-06T12:10:00Z",
                    },
                  ],
                  truncated: false,
                }
              : { latest_position: p, stale: true };
    return r.fulfill({ json });
  });
  await page.goto("/skyline");
  await expect(
    page.getByRole("button", { name: "RECORDED1", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "RECORDED1", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Aircraft inspector" }),
  ).toBeVisible();
  await expect(page.getByText("Stale observation · adsb.lol")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Follow aircraft" }),
  ).toBeDisabled();
  await expect(
    page.getByText(
      "Follow unavailable while the observation is stale or unavailable.",
    ),
  ).toBeVisible();
  await expect(
    page.locator("dl > div", { hasText: "Estimation duration" }),
  ).toContainText("Not estimated");
  await expect(
    page.getByText("Observed altitude · m", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Regional traffic history · observed aircraft"),
  ).toBeVisible();
  await expect(page.getByText(/2 intervals/)).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Interactive world map", exact: true }),
  ).toHaveAttribute("aria-busy", "false");
  await expect(page.locator(".coordinates")).toContainText("Zoom 9.0");
  await page.getByRole("button", { name: "Close aircraft" }).click();
  const canvas = page.getByRole("region", {
    name: "Interactive geographic map canvas",
    exact: true,
  });
  await page.evaluate(
    () =>
      new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)),
      ),
  );
  // Source workers and the ResizeObserver finish independently of React updates.
  await expect(async () => {
    const currentBox = await canvas.boundingBox();
    await canvas.click({
      position: { x: currentBox!.width / 2, y: currentBox!.height / 2 },
    });
    await expect(
      page.getByRole("heading", { name: "Aircraft inspector" }),
    ).toBeVisible({ timeout: 300 });
  }).toPass({ timeout: 5000, intervals: [100, 200] });
  await expect(page.locator('tr[aria-selected="true"]')).toContainText(
    "RECORDED1",
  );
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("heading", { name: "Aircraft inspector" }),
  ).not.toBeVisible();
  await page
    .getByRole("searchbox", { name: "Search", exact: true })
    .fill("missing");
  await expect(
    page.getByText("No stored aircraft match these filters."),
  ).toBeVisible();
  await page.getByRole("searchbox", { name: "Search", exact: true }).fill("");
  await page
    .getByRole("combobox", { name: "Ground status", exact: true })
    .selectOption("true");
  await expect(
    page.getByText("No stored aircraft match these filters."),
  ).toBeVisible();
  await page.getByRole("button", { name: "Reset filters" }).click();
  await page.getByLabel("labels", { exact: true }).uncheck();
  await page.reload();
  await expect(page.getByLabel("labels", { exact: true })).not.toBeChecked();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: "RECORDED1", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Aircraft inspector" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  expect(errors).toEqual([]);
});

test("SKYLINE shows loading, empty, unavailable and retry states using only local reads", async ({
  page,
}) => {
  await page.route("https://tiles.openfreemap.org/**", (r) => r.abort());
  let fail = false;
  const requests: string[] = [];
  await page.route("**/api/skyline/**", async (r) => {
    const path = new URL(r.request().url()).pathname;
    requests.push(r.request().method() + " " + path);
    if (fail)
      return r.fulfill({ status: 503, json: { detail: "Unavailable" } });
    if (path.endsWith("/geojson")) {
      await new Promise((resolve) => setTimeout(resolve, 500));
      return r.fulfill({ json: { features: [], total: 0, truncated: false } });
    }
    if (path.endsWith("/history"))
      return r.fulfill({
        json: {
          region: null,
          hours: 24,
          bucket_seconds: 600,
          monitored_regions: 2,
          points: [],
          truncated: false,
        },
      });
    return r.fulfill({
      json: {
        state: "waiting",
        regions: [],
        last_success_at: null,
        quota_used: 0,
        quota_limit: 350,
        poll_interval_seconds: 600,
        total: 0,
        airborne: 0,
        on_ground: 0,
      },
    });
  });
  await page.goto("/skyline");
  await expect(
    page.getByText("Loading observations…", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("No stored aircraft match these filters."),
  ).toBeVisible();
  await expect(
    page.getByText(/No stored regional history in the last 24 h/),
  ).toBeVisible();
  fail = true;
  await page.getByRole("button", { name: "Refresh cache" }).click();
  await expect(page.getByRole("alert")).toContainText(
    "Aircraft cache unavailable",
  );
  fail = false;
  await page.getByRole("button", { name: "Refresh cache" }).click();
  await expect(page.getByRole("alert")).not.toBeVisible();
  expect(
    requests.every((request) => request.startsWith("GET /api/skyline/")),
  ).toBe(true);
});

test("SKYLINE labels combined intervals and region snapshots with partial coverage", async ({
  page,
}) => {
  await page.route("https://tiles.openfreemap.org/**", (r) => r.abort());
  await page.route("**/api/skyline/**", (r) => {
    const url = new URL(r.request().url());
    const path = url.pathname;
    const region = url.searchParams.get("region");
    if (path.endsWith("/history")) {
      const points = [
        {
          collected_at: "2026-12-07T10:00:00Z",
          total: 4,
          airborne: 2,
          on_ground: 2,
          ground_status_unknown: 0,
          regions: 2,
        },
        {
          collected_at: "2026-12-07T10:10:00Z",
          total: 2,
          airborne: 1,
          on_ground: 1,
          ground_status_unknown: 0,
          regions: 1,
        },
        {
          collected_at: "2026-12-07T10:20:00Z",
          total: 4,
          airborne: 2,
          on_ground: 2,
          ground_status_unknown: 0,
          regions: 2,
        },
      ];
      return r.fulfill({
        json: {
          region,
          hours: 24,
          bucket_seconds: region ? null : 600,
          monitored_regions: 2,
          points: region
            ? points.map((point) => ({ ...point, total: 1, regions: 1 }))
            : points,
          truncated: false,
        },
      });
    }
    if (path.endsWith("/geojson"))
      return r.fulfill({ json: { features: [], total: 0, truncated: false } });
    if (path.endsWith("/summary"))
      return r.fulfill({ json: { total: 0, airborne: 0, on_ground: 0 } });
    if (path.endsWith("/source"))
      return r.fulfill({
        json: {
          state: "fresh",
          regions: [
            {
              slug: "washington-dc",
              name: "Washington",
              latitude: 38.9072,
              longitude: -77.0369,
              radius_nm: 45,
              freshness: "fresh",
            },
            {
              slug: "atlanta",
              name: "Atlanta",
              latitude: 33.749,
              longitude: -84.388,
              radius_nm: 40,
              freshness: "fresh",
            },
          ],
          last_success_at: "2026-12-07T10:20:00Z",
          quota_used: 2,
          quota_limit: 350,
          poll_interval_seconds: 600,
        },
      });
    return r.fulfill({ json: { points: [], truncated: false } });
  });
  await page.goto("/skyline");
  await expect(
    page.getByText("3 intervals · peak 4", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText(
      /Partial coverage in 1 of 3 intervals: fewer than 2 monitored regions/,
    ),
  ).toBeVisible();
  await page
    .getByRole("combobox", { name: "Region", exact: true })
    .selectOption("washington-dc");
  await expect(page.getByText(/3 stored snapshots/)).toBeVisible();
  await expect(page.getByText(/include fewer than/)).not.toBeVisible();
});

test("SKYLINE discloses partial coverage for a single interval without source health", async ({
  page,
}) => {
  await page.route("https://tiles.openfreemap.org/**", (r) => r.abort());
  await page.route("**/api/skyline/**", (r) => {
    const path = new URL(r.request().url()).pathname;
    if (path.endsWith("/history"))
      return r.fulfill({
        json: {
          region: null,
          hours: 24,
          bucket_seconds: 600,
          monitored_regions: 2,
          points: [
            {
              collected_at: "2026-12-07T10:00:00Z",
              total: 3,
              airborne: 2,
              on_ground: 1,
              ground_status_unknown: 0,
              regions: 1,
            },
          ],
          truncated: false,
        },
      });
    if (path.endsWith("/geojson"))
      return r.fulfill({ json: { features: [], total: 0, truncated: false } });
    if (path.endsWith("/summary"))
      return r.fulfill({ json: { total: 0, airborne: 0, on_ground: 0 } });
    if (path.endsWith("/source"))
      return r.fulfill({
        status: 503,
        json: { detail: "Source status unavailable" },
      });
    return r.fulfill({ json: { points: [], truncated: false } });
  });
  await page.goto("/skyline");
  await expect(page.getByText(/One interval in the last 24 h/)).toBeVisible();
  await expect(
    page.getByText(
      /Partial coverage in 1 of 1 intervals: fewer than 2 monitored regions/,
    ),
  ).toBeVisible();
});

test("SKYLINE disables follow when the aircraft snapshot is unavailable", async ({
  page,
}) => {
  await page.route("https://tiles.openfreemap.org/**", (r) => r.abort());
  const observed = new Date().toISOString();
  const p = {
    identifier: "b00002",
    callsign: "CURRENT1",
    aircraft_type: "B738",
    latitude: 38.92,
    longitude: -77.05,
    barometric_altitude_m: 9000,
    geometric_altitude_m: null,
    ground_speed_mps: 210,
    ground_track_deg: 180,
    vertical_rate_mps: 0,
    on_ground: false,
    stale: false,
    observed_at: observed,
    collected_at: observed,
  };
  await page.route("**/api/skyline/**", (r) => {
    const url = new URL(r.request().url());
    if (url.pathname.endsWith("/geojson")) {
      if (url.searchParams.get("q") === "ZZZ")
        return r.fulfill({ status: 503, json: { detail: "Unavailable" } });
      return r.fulfill({
        json: { features: [{ properties: p }], total: 1, truncated: false },
      });
    }
    if (url.pathname.endsWith("/trail"))
      return r.fulfill({ json: { points: [p], truncated: false } });
    if (url.pathname.endsWith("/summary"))
      return r.fulfill({ json: { total: 1, airborne: 1, on_ground: 0 } });
    if (url.pathname.endsWith("/source"))
      return r.fulfill({
        json: {
          state: "waiting",
          regions: [],
          last_success_at: observed,
          quota_used: 0,
          quota_limit: 350,
          poll_interval_seconds: 600,
        },
      });
    return r.fulfill({ json: { latest_position: p, stale: false } });
  });
  await page.goto("/skyline");
  await page.getByRole("button", { name: "CURRENT1", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Aircraft inspector" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Follow aircraft" }).click();
  const stop = page.getByRole("button", { name: "Stop following aircraft" });
  await expect(stop).toHaveAttribute("aria-pressed", "true");
  await page.waitForTimeout(1200);
  await expect(stop).toHaveAttribute("aria-pressed", "true");
  await stop.click();
  await page
    .getByRole("searchbox", { name: "Search", exact: true })
    .fill("ZZZ");
  await expect(
    page.getByText(
      "Aircraft cache unavailable. Check your connection and refresh.",
    ),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Follow aircraft" }),
  ).toBeDisabled();
  await expect(
    page.getByText(
      "Follow unavailable while aircraft observations are unavailable.",
    ),
  ).toBeVisible();
});

test("SKYLINE disables follow when the snapshot fix is stale", async ({
  page,
}) => {
  await page.route("https://tiles.openfreemap.org/**", (r) => r.abort());
  const observed = new Date().toISOString();
  const p = {
    identifier: "c00003",
    callsign: "REGION1",
    aircraft_type: "CRJ7",
    latitude: 38.8,
    longitude: -77.1,
    barometric_altitude_m: 6000,
    geometric_altitude_m: null,
    ground_speed_mps: 180,
    ground_track_deg: 270,
    vertical_rate_mps: 0,
    on_ground: false,
    stale: true,
    observed_at: observed,
    collected_at: observed,
  };
  await page.route("**/api/skyline/**", (r) => {
    const path = new URL(r.request().url()).pathname;
    if (path.endsWith("/geojson"))
      return r.fulfill({
        json: { features: [{ properties: p }], total: 1, truncated: false },
      });
    if (path.endsWith("/trail"))
      return r.fulfill({ json: { points: [p], truncated: false } });
    if (path.endsWith("/summary"))
      return r.fulfill({ json: { total: 1, airborne: 1, on_ground: 0 } });
    if (path.endsWith("/source"))
      return r.fulfill({
        json: {
          state: "degraded",
          regions: [],
          last_success_at: observed,
          quota_used: 0,
          quota_limit: 350,
          poll_interval_seconds: 600,
        },
      });
    // The detail endpoint reports a current fix while its region snapshot is stale.
    return r.fulfill({
      json: { latest_position: { ...p, stale: false }, stale: false },
    });
  });
  await page.goto("/skyline");
  await page.getByRole("button", { name: "REGION1", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Aircraft inspector" }),
  ).toBeVisible();
  await expect(
    page.getByText("Confirmed observation · adsb.lol"),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Follow aircraft" }),
  ).toBeDisabled();
  await expect(
    page.getByText(
      "Follow unavailable while the observation is stale or unavailable.",
    ),
  ).toBeVisible();
});
