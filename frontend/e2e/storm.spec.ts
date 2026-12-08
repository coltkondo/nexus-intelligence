import { expect, test, type Page } from "@playwright/test";

async function openStorm(page: Page) {
  await page.goto("/storm");
  await expect(page.getByRole("heading", { name: "Storm" })).toBeVisible();
  await expect(page.getByLabel("Storm radar workspace")).toBeVisible();
}

test("renders genuine archived radar tiles and provider timestamps", async ({
  page,
}) => {
  const tile = page.waitForResponse(
    (response) =>
      response.url().includes("/api/storm/radar/tiles/") &&
      response.status() === 200,
    { timeout: 45_000 },
  );
  await openStorm(page);
  const response = await tile;
  expect(response.headers()["content-type"]).toContain("image/png");
  const body = await response.body();
  expect(body.byteLength).toBeGreaterThan(500);
  expect(body.subarray(1, 4).toString()).toBe("PNG");

  const slider = page.getByRole("slider", { name: "Radar frame" });
  await expect(slider).toBeEnabled();
  const label = await slider.getAttribute("aria-valuetext");
  expect(label).toMatch(/^\d{2}:\d{2}:\d{2}Z, frame \d+ of \d+$/);
  await expect(page.getByLabel("Storm radar workspace")).toContainText(
    /LIVE|STALE|HISTORICAL/,
  );
  await expect(page.getByLabel("Storm radar workspace")).toContainText(
    "Base reflectivity",
  );
  await expect(
    page.getByRole("img", { name: /Base reflectivity color scale/ }).first(),
  ).toBeVisible();
});

test("plays, pauses and scrubs stored frames", async ({ page }) => {
  await openStorm(page);
  await expect(page.getByRole("slider", { name: "Radar frame" })).toBeEnabled();
  const readout = page.locator(".storm-frame-readout strong");
  const before = await readout.innerText();
  expect(before).toMatch(/^\d{2}:\d{2}:\d{2}Z$/);

  await page.getByRole("button", { name: "Play radar animation" }).click();
  await expect(
    page.getByRole("button", { name: "Pause radar animation" }),
  ).toBeVisible();
  await page.waitForTimeout(2600);
  await expect(readout).not.toHaveText(before);
  await page.getByRole("button", { name: "Pause radar animation" }).click();
  await expect(
    page.getByRole("button", { name: "Play radar animation" }),
  ).toBeVisible();

  const slider = page.getByRole("slider", { name: "Radar frame" });
  await slider.fill("0");
  await expect(page.getByText("HISTORICAL")).toBeVisible();
  const last = await slider.getAttribute("max");
  await page.getByRole("button", { name: "Previous radar frame" }).click();
  await expect(slider).toHaveValue(last!);
  await page.getByLabel("Loop playback").uncheck();
  await slider.fill("0");
  await page.getByRole("button", { name: "Previous radar frame" }).click();
  await expect(slider).toHaveValue("0");

  await page.getByRole("button", { name: "Return to latest frame" }).click();
  await expect(page.locator(".storm-chip.live")).toHaveText("LIVE");
});

test("changes visibility and opacity without refetching the frame archive", async ({
  page,
}) => {
  await openStorm(page);
  let archiveRequests = 0;
  page.on("request", (request) => {
    if (request.url().includes("/api/storm/radar/frames")) archiveRequests += 1;
  });

  await page.getByLabel("Radar opacity").fill("0.45");
  await expect(page.getByText("Opacity 45%")).toBeVisible();

  await page.getByLabel("Show radar layer").uncheck();
  await expect(page.getByLabel("Storm radar workspace")).toContainText(
    "hidden",
  );
  await page.getByLabel("Show radar layer").check();
  await expect(page.getByLabel("Storm radar workspace")).toContainText(
    "visible",
  );
  await page.getByRole("slider", { name: "Radar frame" }).fill("1");
  await page.getByRole("slider", { name: "Radar frame" }).fill("2");
  expect(archiveRequests).toBe(0);
});

test("applies radar regions and inspects coordinates", async ({ page }) => {
  await openStorm(page);
  const regions = page.getByRole("group", { name: "Radar regions" });
  await regions.getByRole("button", { name: "Washington DC" }).click();
  await expect(page.getByLabel("Map position")).toContainText("38.9");
  const dc = await page.getByLabel("Map position").innerText();
  await regions.getByRole("button", { name: "CONUS" }).click();
  await expect(page.getByLabel("Map position")).not.toHaveText(dc);
  await expect(regions.getByRole("button", { name: "CONUS" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );

  const map = page.getByRole("region", { name: "Interactive world map" });
  const box = await map.boundingBox();
  if (!box) throw new Error("Map did not render");
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  const inspector = page.getByRole("complementary", {
    name: "Radar inspector",
  });
  await expect(inspector).toContainText("Map point");
  await expect(inspector).toContainText(
    /Inside published coverage|Outside published coverage/,
  );
});

test("reports a provider outage without inventing imagery", async ({
  page,
}) => {
  await page.route("**/api/storm/radar/frames?**", (route) =>
    route.fulfill({ status: 503, json: { detail: "unavailable" } }),
  );
  await openStorm(page);
  await expect(page.getByText(/STORM archive is unavailable/)).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.getByText("NO FRAMES")).toBeVisible();
});

test("labels stale archived frames instead of showing them as live", async ({
  page,
}) => {
  await page.route("**/api/storm/radar/frames?**", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const shift = 45 * 60_000;
    body.frames = body.frames.map(
      (frame: { frame_time: string; age_seconds: number }) => ({
        ...frame,
        frame_time: new Date(
          Date.parse(frame.frame_time) - shift,
        ).toISOString(),
        age_seconds: frame.age_seconds + 2700,
      }),
    );
    await route.fulfill({ response, json: body });
  });
  await openStorm(page);
  await expect(page.getByText("STALE", { exact: true })).toBeVisible({
    timeout: 20_000,
  });
});

test("keeps STORM usable on a mobile viewport", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await openStorm(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    375,
  );
  await expect(page.getByRole("slider", { name: "Radar frame" })).toBeEnabled();
  await page.getByRole("button", { name: "Toggle radar layers" }).click();
  const dialog = page.getByRole("dialog", { name: "Radar layers" });
  await expect(dialog).toBeVisible();
  await expect(
    dialog.getByText("Base reflectivity", { exact: true }),
  ).toBeVisible();
  await dialog.getByRole("button", { name: "Close radar layers" }).click();
  await page.getByRole("button", { name: "Toggle radar inspector" }).click();
  await expect(
    page.getByRole("dialog", { name: "Radar inspector" }),
  ).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    375,
  );
});

test("stops playback when the module unmounts", async ({ page }) => {
  await openStorm(page);
  await page.getByRole("button", { name: "Play radar animation" }).click();
  await expect(
    page.getByRole("button", { name: "Pause radar animation" }),
  ).toBeVisible();
  await page
    .getByRole("navigation", { name: "Modules" })
    .getByRole("link", { name: "Atlas", exact: true })
    .click();
  await expect(page).toHaveURL(/\/atlas$/);
  await page
    .getByRole("navigation", { name: "Modules" })
    .getByRole("link", { name: "Storm", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Play radar animation" }),
  ).toBeVisible();
});

test("expands the radar workspace and leaves navigation intact", async ({
  page,
}) => {
  await openStorm(page);
  await page.getByRole("button", { name: "Expand radar workspace" }).click();
  await expect(
    page.getByRole("button", { name: "Collapse radar workspace" }),
  ).toBeVisible();
  const layers = page.getByRole("complementary", { name: "Radar layers" });
  await expect(layers).not.toBeVisible();
  await page.getByRole("button", { name: "Collapse radar workspace" }).click();
  await expect(layers).toBeVisible();

  await page
    .getByRole("navigation", { name: "Modules" })
    .getByRole("link", { name: "Atlas", exact: true })
    .click();
  await expect(page).toHaveURL(/\/atlas$/);
  await expect(
    page.getByRole("region", { name: "Interactive world map" }),
  ).toBeVisible();
  await page
    .getByRole("navigation", { name: "Modules" })
    .getByRole("link", { name: "Skyline", exact: true })
    .click();
  await expect(page).toHaveURL(/\/skyline$/);
  await expect(page.getByRole("heading", { name: "Skyline" })).toBeVisible();
});
