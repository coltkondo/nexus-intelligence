import { test, expect, type Page } from "@playwright/test";
const clock = Date.parse("2026-12-07T12:00:00Z");
function observation() {
  return {
    identifier: "a00001",
    callsign: "MOTION TEST",
    aircraft_type: "TEST",
    latitude: 38.9,
    longitude: -77.04,
    barometric_altitude_m: 9000,
    geometric_altitude_m: 9000,
    ground_speed_mps: 100,
    ground_track_deg: 90,
    vertical_rate_mps: 0,
    on_ground: false,
    stale: false,
    observed_at: new Date(clock - 5000).toISOString(),
    collected_at: new Date(clock).toISOString(),
  };
}
async function fixture(page: Page) {
  let position = observation();
  let present = true;
  let requests = 0;
  await page.route("https://tiles.openfreemap.org/**", (r) => r.abort());
  await page.route("**/api/skyline/**", (r) => {
    const path = new URL(r.request().url()).pathname;
    if (path.endsWith("/geojson")) requests++;
    const json = path.endsWith("/source")
      ? {
          state: "fresh",
          regions: [],
          last_success_at: new Date(clock).toISOString(),
          quota_used: 2,
          quota_limit: 350,
          poll_interval_seconds: 600,
        }
      : path.endsWith("/summary")
        ? { total: present ? 1 : 0, airborne: present ? 1 : 0, on_ground: 0 }
        : path.endsWith("/geojson")
          ? {
              features: present ? [{ properties: position }] : [],
              total: present ? 1 : 0,
              truncated: false,
            }
          : path.endsWith("/trail")
            ? { points: [position], truncated: false }
            : { latest_position: position, stale: false };
    return r.fulfill({ json });
  });
  return {
    requests: () => requests,
    update: (patch: Partial<typeof position>) => {
      position = { ...position, ...patch };
    },
    remove: () => {
      present = false;
    },
    restore: () => {
      present = true;
    },
  };
}
test("automatic synchronization preserves selection and recovers after hidden, offline and missing snapshots", async ({
  page,
  context,
}) => {
  const providerRequests: string[] = [];
  page.on("request", (r) => {
    if (new URL(r.url()).hostname === "api.adsb.lol")
      providerRequests.push(r.url());
  });
  const mock = await fixture(page);
  await page.clock.install({ time: clock });
  await page.goto("/skyline");
  await expect(
    page.getByRole("button", { name: "Zoom in", exact: true }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "MOTION TEST", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Aircraft inspector" }),
  ).toBeVisible();
  const initial = mock.requests();
  mock.update({
    callsign: "UPDATED",
    longitude: -77.03,
    observed_at: new Date(clock + 5000).toISOString(),
  });
  await page.clock.fastForward(11000);
  await expect(
    page.getByRole("button", { name: "UPDATED", exact: true }),
  ).toBeVisible();
  await expect(page.locator('tr[aria-selected="true"]')).toContainText(
    "UPDATED",
  );
  expect(mock.requests()).toBeGreaterThan(initial);
  await page.getByText(/Synchronization and motion/).click();
  await page.getByLabel("Automatic synchronization", { exact: true }).uncheck();
  const paused = mock.requests();
  await page.clock.fastForward(21000);
  expect(mock.requests()).toBe(paused);
  await page.getByLabel("Automatic synchronization", { exact: true }).check();
  await context.setOffline(true);
  await expect(page.getByText(/Backend · Disconnected/)).toBeVisible();
  await context.setOffline(false);
  await expect(page.getByText(/Backend · Connected/)).toBeVisible();
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: true,
    });
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    document.dispatchEvent(new Event("visibilitychange"));
    window.dispatchEvent(new Event("visibilitychange"));
  });
  const hidden = mock.requests();
  await page.clock.fastForward(21000);
  expect(mock.requests()).toBe(hidden);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: false,
    });
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
    document.dispatchEvent(new Event("visibilitychange"));
    window.dispatchEvent(new Event("visibilitychange"));
  });
  await expect.poll(mock.requests).toBeGreaterThan(hidden);
  mock.remove();
  await page.getByRole("button", { name: "Refresh cache" }).click();
  await expect(
    page.getByRole("heading", { name: "Aircraft inspector" }),
  ).toBeVisible();
  await expect(
    page.getByText(/outside the current filtered snapshot/),
  ).toBeVisible();
  mock.restore();
  await page.getByRole("button", { name: "Refresh cache" }).click();
  await expect(page.locator('tr[aria-selected="true"]')).toContainText(
    "UPDATED",
  );
  expect(providerRequests).toEqual([]);
});
test("estimates are opt-in, expire at the observation age limit and respect reduced motion", async ({
  page,
}) => {
  await fixture(page);
  await page.clock.install({ time: clock });
  await page.goto("/skyline");
  await expect(
    page.getByRole("button", { name: "Zoom in", exact: true }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "MOTION TEST", exact: true }).click();
  await page.getByText(/Synchronization and motion/).click();
  await page.getByLabel("Estimated motion", { exact: true }).check();
  await page.clock.fastForward(1000);
  const inspector = page.getByRole("region", {
    name: "Aircraft inspector",
    exact: true,
  });
  await expect(inspector.locator("dl")).toContainText("estimated");
  await expect(inspector.locator("dl")).toContainText("Estimation duration");
  await page
    .getByRole("button", { name: "Follow selected aircraft", exact: true })
    .click();
  await page.clock.fastForward(1000);
  await expect(
    page.getByRole("button", { name: "Stop following", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Zoom in", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Follow selected aircraft", exact: true }),
  ).toBeVisible();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(
    page.getByText(/Reduced motion preference is active/),
  ).toBeVisible();
  await expect(inspector.locator("dl")).toContainText("Not estimated");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.clock.fastForward(61000);
  await expect(inspector.locator("dl")).toContainText("aging");
  await expect(inspector.locator("dl")).toContainText("Not estimated");
  await expect(
    page.getByText(
      "Newer observations unavailable. Displaying the last confirmed position.",
    ),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Confirmed positions only", exact: true })
    .click();
  await expect(
    page.getByLabel("Estimated motion", { exact: true }),
  ).not.toBeChecked();
});
