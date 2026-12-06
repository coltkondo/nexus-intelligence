import { expect, test } from "@playwright/test";

test("serves the console, status API, and interactive local map", async ({
  page,
  request,
}) => {
  const health = await request.get("/api/health");
  const ready = await request.get("/api/ready");
  expect(health.status()).toBe(200);
  expect(await health.json()).toEqual({ status: "ok" });
  expect(ready.status()).toBe(200);
  expect(await ready.json()).toEqual({ status: "ready" });
  expect((await request.get("/api/unknown")).status()).toBe(404);

  const landLoaded = page.waitForResponse((response) =>
    response.url().endsWith("/data/ne_110m_land.geojson"),
  );
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Operations overview" }),
  ).toBeVisible();
  await expect(page.getByText("Online", { exact: true })).toBeVisible();
  await expect(page.getByText("Ready", { exact: true })).toBeVisible();
  expect((await landLoaded).ok()).toBe(true);

  const grid = page.getByRole("button", { name: "Grid", exact: true });
  await expect(grid).toHaveAttribute("aria-pressed", "true");
  await expect(grid).toBeEnabled();
  const mapBounds = await page
    .getByLabel("Interactive world map")
    .boundingBox();
  expect(mapBounds?.height).toBeGreaterThan(250);
  await grid.click();
  await expect(grid).toHaveAttribute("aria-pressed", "false");
  const position = page.getByLabel("Map position");
  const initialPosition = await position.innerText();
  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(position).not.toHaveText(initialPosition);
  await page.getByRole("button", { name: "Reset map view" }).click();
  await expect(position).toHaveText(initialPosition);
});

test("shows a degraded database without marking the API down", async ({
  page,
}) => {
  await page.route("**/api/ready", (route) =>
    route.fulfill({ status: 503, json: { status: "unavailable" } }),
  );
  await page.goto("/");
  await expect(page.getByText("Online", { exact: true })).toBeVisible();
  await expect(page.getByText("Unavailable", { exact: true })).toBeVisible();
});

test("keeps the map and status accessible on a narrow viewport", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "World map" })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "System status" }),
  ).toBeVisible();
  const dimensions = await page.evaluate(() => ({
    viewport: window.innerWidth,
    document: document.documentElement.scrollWidth,
  }));
  expect(dimensions.document).toBeLessThanOrEqual(dimensions.viewport);
});
