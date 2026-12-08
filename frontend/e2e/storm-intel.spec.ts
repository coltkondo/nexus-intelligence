import { expect, test, type Page } from "@playwright/test";

const analysis = (page: Page) =>
  page.getByRole("region", { name: "Storm forecast and analysis" });
const inspector = (page: Page) =>
  page.getByRole("complementary", { name: "Radar inspector" });

async function openStorm(page: Page, path = "/storm") {
  await page.goto(path);
  await expect(page.getByRole("heading", { name: "Storm" })).toBeVisible();
  await expect(page.getByLabel("Storm radar workspace")).toBeVisible();
  await expect(page.getByRole("slider", { name: "Radar frame" })).toBeEnabled({
    timeout: 45_000,
  });
}

async function openWashington(page: Page) {
  await openStorm(page);
  await page
    .getByRole("complementary", { name: "Radar layers" })
    .getByRole("button")
    .filter({ hasText: "Washington, District of Columbia" })
    .click();
  await expect(analysis(page)).toBeVisible();
  await expect(
    inspector(page).getByRole("heading", {
      name: "Washington, District of Columbia",
    }),
  ).toBeVisible();
}

test("shows measured and modeled conditions separately with provider values", async ({
  page,
}) => {
  await openWashington(page);
  const current = inspector(page);
  await expect(current).toContainText("Measured");
  await expect(current).toContainText("Modeled");
  await expect(current.getByRole("heading", { name: /KDCA ·/ })).toBeVisible();
  await expect(current).toContainText("6.5 km from point");
  await expect(current).toContainText("model output, not measured");
  await expect(current).toContainText("Pressure");
  await expect(current).toContainText("MSL");
  await expect(current).toContainText("Nearby stations");
  await expect(current).toContainText("Not reported by this station feed");
  await expect(current).toContainText("Inside published coverage");

  const summaryResponse = await page.request.get(
    "/api/storm/locations/washington-dc/summary",
  );
  expect(summaryResponse.ok()).toBe(true);
  const summary = await summaryResponse.json();
  const timezone = summary.place.timezone;
  expect(timezone).toBe("America/New_York");
  const format = (iso: string) =>
    new Intl.DateTimeFormat("en-US", {
      hour: "numeric",
      minute: "2-digit",
      hour12: true,
      timeZone: timezone,
    }).format(new Date(iso));

  const hourly = analysis(page).getByRole("list", { name: "Hourly forecast" });
  const first = hourly.locator("li").first();
  const cardTime = (
    await first.locator(".storm-hourly-time").innerText()
  ).trim();
  const provider = summary.hourly.items.find(
    (item: { valid_at: string }) => format(item.valid_at) === cardTime,
  );
  expect(provider, `provider hour matching ${cardTime}`).toBeTruthy();
  await expect(first.locator("b")).toHaveText(
    `${Math.round(provider.temperature_c)}°C`,
  );

  await analysis(page).getByRole("button", { name: "°F" }).click();
  await expect(first.locator("b")).toHaveText(
    `${Math.round((provider.temperature_c * 9) / 5 + 32)}°F`,
  );
  await expect(analysis(page)).toContainText("°F · mph · inHg · mi · in");
  await analysis(page).getByRole("button", { name: "°C" }).click();

  await analysis(page)
    .getByRole("group", { name: "Forecast range" })
    .getByRole("button", { name: "Next 24 h" })
    .click();
  await expect(hourly.locator("li")).toHaveCount(24);
  await analysis(page)
    .getByRole("group", { name: "Forecast range" })
    .getByRole("button", { name: "Next 48 h" })
    .click();
  await expect(hourly.locator("li")).toHaveCount(48);
});

test("renders coordinated charts with gaps, fixed percentages and a shared cursor", async ({
  page,
}) => {
  await openWashington(page);
  await analysis(page).getByRole("tab", { name: "Charts" }).click();
  await expect(page.locator(".storm-chart")).toHaveCount(7);
  await expect(
    page.getByRole("group", {
      name: /Forecast temperature, apparent temperature/,
    }),
  ).toBeVisible();
  await expect(
    page.getByRole("img", {
      name: /Forecast precipitation probability\. 0 to 100 %/,
    }),
  ).toBeVisible();

  const temperature = page
    .getByRole("group", {
      name: /Forecast temperature, apparent temperature/,
    })
    .locator("svg");
  const box = await temperature.boundingBox();
  if (!box) throw new Error("Temperature chart did not render");
  await page.mouse.move(box.x + box.width * 0.7, box.y + box.height / 2);
  await expect(page.locator(".storm-chart-readout")).toContainText("Model");
  await expect(page.locator(".storm-chart-readout")).toContainText("°C");
  const observedDot = await page
    .locator(".storm-chart-observed-dot")
    .first()
    .boundingBox();
  if (!observedDot) throw new Error("Observed point did not render");
  await page.mouse.move(
    observedDot.x + observedDot.width / 2,
    observedDot.y + observedDot.height / 2,
  );
  await expect(page.locator(".storm-chart-readout")).toContainText("Measured");
  await expect(page.locator(".storm-chart-cursor")).toHaveCount(7);
});

test("finds an international place and keeps its local timezone", async ({
  page,
}) => {
  await openStorm(page);
  const search = inspector(page).getByRole("textbox", {
    name: "Search for a location",
  });
  await search.fill("Paris");
  const result = page.getByRole("option").filter({ hasText: "France" }).first();
  await expect(result).toBeVisible({ timeout: 15_000 });
  await result.click();

  await expect(
    inspector(page).getByRole("heading", { name: "Paris" }),
  ).toBeVisible({ timeout: 20_000 });
  await expect(inspector(page)).toContainText("Europe/Paris");
  await expect(inspector(page)).toContainText("No nearby measured station");
  await expect(inspector(page)).toContainText("Open-Meteo current hour");
  await expect(inspector(page)).toContainText("Outside published coverage");
  await expect(
    analysis(page).getByRole("heading", { name: "Paris" }),
  ).toBeVisible();
  await expect(page).toHaveURL(/lat=48\.85/);
  await expect(page).toHaveURL(/tz=Europe%2FParis/);
});

test("opens stations and coordinates through URL parameters", async ({
  page,
}) => {
  await openStorm(page, "/storm?station=KDCA");
  await expect(
    inspector(page).getByRole("heading", { name: /KDCA ·/ }),
  ).toBeVisible({ timeout: 20_000 });
  await expect(page).toHaveURL(/station=KDCA/);
  await expect(inspector(page)).toContainText("Inside published coverage");

  await openStorm(
    page,
    "/storm?lat=48.8566&lon=2.3522&name=Paris&tz=Europe%2FParis",
  );
  await expect(
    inspector(page).getByRole("heading", { name: "Paris" }),
  ).toBeVisible({ timeout: 20_000 });
  await expect(analysis(page)).toBeVisible();
  await expect(inspector(page)).toContainText("Outside published coverage");
});

test("persists saved locations through rename, reorder, reload and delete", async ({
  page,
}) => {
  await openStorm(
    page,
    "/storm?lat=42.3601&lon=-71.0589&name=Boston&tz=America%2FNew_York",
  );
  await expect(analysis(page)).toBeVisible({ timeout: 20_000 });
  await analysis(page).getByRole("tab", { name: "Saved" }).click();
  await expect(analysis(page)).toContainText("Saved monitoring locations");

  const form = analysis(page).locator(".storm-save-form");
  await expect(
    form.getByRole("textbox", { name: "New saved location name" }),
  ).toHaveValue("Boston");
  await form.getByRole("button", { name: "Add location" }).click();
  const boston = analysis(page)
    .locator(".storm-compare")
    .filter({ hasText: "Boston" })
    .last();
  await expect(boston).toBeVisible({ timeout: 15_000 });

  await boston.getByRole("button", { name: "Rename Boston" }).click();
  const rename = boston.locator(".storm-compare-rename");
  await rename.locator("input").fill("E2E Boston");
  await rename.getByRole("button", { name: "Save" }).click();
  await expect(analysis(page)).toContainText("E2E Boston");

  const namesBefore = await analysis(page)
    .locator(".storm-compare h3")
    .allInnerTexts();
  await analysis(page)
    .getByRole("button", { name: "Move E2E Boston up" })
    .click();
  await expect
    .poll(async () =>
      analysis(page).locator(".storm-compare h3").allInnerTexts(),
    )
    .not.toEqual(namesBefore);
  const reordered = await analysis(page)
    .locator(".storm-compare h3")
    .allInnerTexts();
  expect(reordered.indexOf("E2E Boston")).toBeLessThan(
    reordered.indexOf("Atlanta, Georgia"),
  );

  await page.reload();
  await expect(page.getByLabel("Storm radar workspace")).toBeVisible();
  await analysis(page).getByRole("tab", { name: "Saved" }).click();
  await expect(analysis(page)).toContainText("E2E Boston", {
    timeout: 15_000,
  });

  await analysis(page)
    .getByRole("button", { name: "Delete E2E Boston" })
    .click();
  await analysis(page)
    .getByRole("button", { name: "Confirm delete E2E Boston" })
    .click();
  await expect(analysis(page)).not.toContainText("E2E Boston", {
    timeout: 15_000,
  });
});

test("a forecast failure leaves radar playback intact", async ({ page }) => {
  await page.route("**/api/storm/point*", (route) =>
    route.fulfill({ status: 503, json: { detail: "point unavailable" } }),
  );
  let radarTiles = 0;
  page.on("response", (response) => {
    if (
      response.url().includes("/api/storm/radar/tiles/") &&
      response.status() === 200
    )
      radarTiles += 1;
  });
  const tile = page.waitForResponse(
    (response) =>
      response.url().includes("/api/storm/radar/tiles/") &&
      response.status() === 200,
    { timeout: 45_000 },
  );
  await openStorm(
    page,
    "/storm?lat=35&lon=-100&name=Forecast%20failure&tz=America%2FChicago",
  );
  await tile;
  await expect(page.getByLabel("Storm radar workspace")).toContainText(
    "Forecast and observation data are unavailable",
    { timeout: 20_000 },
  );
  await expect(page.getByText("NO FRAMES")).not.toBeVisible();
  expect(radarTiles).toBeGreaterThan(0);
  const slider = page.getByRole("slider", { name: "Radar frame" });
  await expect(slider).toBeEnabled();
  const before = await page.locator(".storm-frame-readout strong").innerText();
  await page.getByRole("button", { name: "Play radar animation" }).click();
  await expect(
    page.getByRole("button", { name: "Pause radar animation" }),
  ).toBeVisible();
  await page.waitForTimeout(2400);
  await expect(page.locator(".storm-frame-readout strong")).not.toHaveText(
    before,
  );
});

test("analysis stays usable on a mobile viewport", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await openStorm(page);
  await page.getByRole("button", { name: "Toggle radar layers" }).click();
  const layers = page.getByRole("dialog", { name: "Radar layers" });
  await layers
    .getByRole("button")
    .filter({ hasText: "Washington, District of Columbia" })
    .click();
  await page
    .getByRole("button", { name: "Toggle forecast and analysis" })
    .click();
  const dialog = page.getByRole("dialog", {
    name: "Forecast and analysis",
  });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Washington, District of Columbia");
  await dialog.getByRole("tab", { name: "Charts" }).click();
  await expect(dialog.locator(".storm-chart")).toHaveCount(7);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    375,
  );
});
