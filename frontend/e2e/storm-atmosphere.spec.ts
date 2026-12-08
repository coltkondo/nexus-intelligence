import { expect, test, type Page } from "@playwright/test";

test.setTimeout(90_000);

async function openAtmosphere(page: Page) {
  await page.goto("/storm");
  await expect(page.getByRole("heading", { name: "Storm" })).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Interactive world map" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Toggle atmospheric layers" }).click();
  await expect(page.getByRole("heading", { name: "Atmosphere" })).toBeVisible();
}

test("renders verified sampled wind, temperature and pressure layers", async ({
  page,
}) => {
  let fieldRequests = 0;
  page.on("request", (request) => {
    if (request.url().includes("/api/storm/atmosphere/field"))
      fieldRequests += 1;
  });
  await openAtmosphere(page);

  const fieldResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/storm/atmosphere/field") &&
      response.status() === 200,
    { timeout: 45_000 },
  );
  await page.getByRole("checkbox", { name: /Wind vectors/ }).check();
  const response = await fieldResponse;
  const field = await response.json();
  expect(field.classification).toBe("forecast");
  expect(field.source_resolution_deg).toBe(0.25);
  expect(field.valid_times.length).toBeGreaterThan(12);
  expect(field.sample_count).toBe(field.nx * field.ny);
  expect(field.issued_at).toBeNull();
  await expect(
    page.getByText(/valid \d{2}:\d{2}:\d{2}Z/).first(),
  ).toBeVisible();
  await expect(page.getByText(/\d+ samples/)).toBeVisible();
  await page.waitForFunction(() =>
    document
      .querySelector(".map-viewport")
      ?.getAttribute("data-atmosphere-layers")
      ?.includes("storm-atmo-wind"),
  );

  await page.getByRole("checkbox", { name: /2 m temperature/ }).check();
  await page.waitForFunction(() =>
    document
      .querySelector(".map-viewport")
      ?.getAttribute("data-atmosphere-layers")
      ?.includes("storm-atmo-field-temperature"),
  );
  await expect(
    page.locator(".storm-atmo-legend").filter({ hasText: "2 m temperature" }),
  ).toBeVisible();
  await page
    .locator(".storm-atmo-units label")
    .filter({ hasText: "°F" })
    .locator("input")
    .check();
  await expect(
    page.locator(".storm-atmo-legend").filter({ hasText: "2 m temperature" }),
  ).toContainText("°F");

  await page.getByRole("checkbox", { name: /Mean sea-level pressure/ }).check();
  await page.waitForFunction(() =>
    document
      .querySelector(".map-viewport")
      ?.getAttribute("data-atmosphere-layers")
      ?.includes("storm-atmo-contour-pressure_msl"),
  );
  expect(fieldRequests).toBe(1);

  const slider = page.getByRole("slider", { name: "Forecast valid time" });
  await slider.fill("4");
  await expect(
    page.getByText(/valid \d{2}:\d{2}:\d{2}Z/).first(),
  ).toBeVisible();
  expect(fieldRequests).toBe(1);
});

test("renders an actual GOES-East observation and preserves its timestamp", async ({
  page,
}) => {
  await openAtmosphere(page);
  const satelliteResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/storm/atmosphere/satellite") &&
      !response.url().includes("/tiles/") &&
      response.status() === 200,
    { timeout: 45_000 },
  );
  await page.getByRole("checkbox", { name: /GOES-East GeoColor/ }).check();
  const response = await satelliteResponse;
  const payload = await response.json();
  const geocolor = payload.products.find(
    (product: { id: string }) => product.id === "geocolor",
  );
  expect(geocolor.frames.length).toBeGreaterThan(0);
  expect(geocolor.latest_time).toMatch(
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/,
  );
  await expect(page.getByText(/observed \d{2}:\d{2}:\d{2}Z/)).toBeVisible();

  const tile = page.waitForResponse(
    (item) =>
      item.url().includes("/api/storm/atmosphere/satellite/tiles/geocolor/") &&
      item.status() === 200,
    { timeout: 45_000 },
  );
  const tileResponse = await tile;
  expect(tileResponse.headers()["content-type"]).toContain("image/png");
  expect((await tileResponse.body()).byteLength).toBeGreaterThan(1000);
  await page.waitForFunction(() =>
    document
      .querySelector(".map-viewport")
      ?.getAttribute("data-atmosphere-layers")
      ?.includes("storm-atmo-satellite"),
  );
  await page.getByRole("checkbox", { name: /GOES-East GeoColor/ }).uncheck();
  await page.waitForFunction(
    () =>
      !document
        .querySelector(".map-viewport")
        ?.getAttribute("data-atmosphere-layers")
        ?.includes("storm-atmo-satellite"),
  );
});

test("cleans up raster, vector and contour resources when layers are disabled", async ({
  page,
}) => {
  await openAtmosphere(page);
  for (const name of [
    /Wind vectors/,
    /2 m temperature/,
    /Mean sea-level pressure/,
  ]) {
    await page.getByRole("checkbox", { name }).check();
  }
  await page.waitForFunction(() => {
    const value =
      document
        .querySelector(".map-viewport")
        ?.getAttribute("data-atmosphere-layers") ?? "";
    return (
      value.includes("storm-atmo-wind") && value.includes("storm-atmo-contour")
    );
  });
  for (const name of [
    /Wind vectors/,
    /2 m temperature/,
    /Mean sea-level pressure/,
  ]) {
    await page.getByRole("checkbox", { name }).uncheck();
  }
  await page.waitForFunction(
    () =>
      document
        .querySelector(".map-viewport")
        ?.getAttribute("data-atmosphere-layers") === "",
  );
  await expect(page.getByText("No field loaded")).toBeVisible();
});

test("inspects the nearest model sample and discloses a time mismatch", async ({
  page,
}) => {
  // Pin satellite metadata so the mismatch assertion does not depend on the
  // live provider happening to lag the model on this run.
  await page.route("**/api/storm/atmosphere/satellite", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.products = body.products.map((product: Record<string, unknown>) => ({
      ...product,
      latest_time: "2026-12-08T11:50:00Z",
      frames: ["2026-12-08T11:50:00Z"],
    }));
    await route.fulfill({ response, json: body });
  });
  await openAtmosphere(page);
  await page.getByRole("checkbox", { name: /Wind vectors/ }).check();
  await page.waitForFunction(() =>
    document
      .querySelector(".map-viewport")
      ?.getAttribute("data-atmosphere-layers")
      ?.includes("storm-atmo-wind"),
  );
  const panel = page.locator(".storm-atmosphere-body");
  await page.locator(".map-viewport").click({ position: { x: 420, y: 300 } });
  await expect(panel).toContainText("Point sample");
  await expect(panel).toContainText(/nearest sample/);
  await expect(panel).toContainText(/from \d+°/);
  await expect(panel).toContainText("Humidity");
  await expect(panel).toContainText("MSL pressure");

  await page.getByRole("checkbox", { name: /GOES-East GeoColor/ }).check();
  await expect(page.getByText(/observed \d{2}:\d{2}:\d{2}Z/)).toBeVisible();
  await expect(panel).toContainText(/Model and satellite differ by \d+ min/);
});

test("keeps the atmospheric panel usable on mobile without horizontal overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/storm");
  await page.getByRole("button", { name: "Toggle atmospheric layers" }).click();
  const dialog = page.getByRole("dialog", { name: "Atmospheric layers" });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("not a continuous high-resolution raster");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    375,
  );
  await dialog
    .getByRole("button", { name: "Close atmospheric layers" })
    .click();
});

test("installs every implemented sampled and satellite layer", async ({
  page,
}) => {
  await openAtmosphere(page);
  const layers = [
    [/Wind vectors/, "storm-atmo-wind"],
    [/2 m temperature/, "storm-atmo-field-temperature"],
    [/Mean sea-level pressure/, "storm-atmo-field-pressure_msl"],
    [/Surface pressure/, "storm-atmo-field-surface_pressure"],
    [/Precipitation/, "storm-atmo-field-precipitation"],
    [/Cloud cover/, "storm-atmo-field-cloud_cover"],
    [/Relative humidity/, "storm-atmo-field-humidity"],
    [/Wind gusts/, "storm-atmo-field-wind_gusts"],
  ] as const;
  for (const [name, marker] of layers) {
    const checkbox = page.getByRole("checkbox", { name });
    await checkbox.check();
    await page.waitForFunction(
      (attribute) =>
        document
          .querySelector(".map-viewport")
          ?.getAttribute("data-atmosphere-layers")
          ?.includes(attribute),
      marker,
    );
    if (name.source.includes("Surface pressure")) {
      expect(
        await page
          .locator(".map-viewport")
          .getAttribute("data-atmosphere-layers"),
      ).not.toContain("contour-surface_pressure");
    }
    await checkbox.uncheck();
  }
  for (const name of [
    /GOES-East GeoColor/,
    /clean infrared/,
    /visible \(Band 2\)/,
  ]) {
    await page.getByRole("checkbox", { name }).check();
    await page.waitForFunction(() =>
      document
        .querySelector(".map-viewport")
        ?.getAttribute("data-atmosphere-layers")
        ?.includes("storm-atmo-satellite"),
    );
    await expect(page.getByText(/observed \d{2}:\d{2}:\d{2}Z/)).toBeVisible();
  }
  const checked = await page
    .locator('input[type="checkbox"]')
    .evaluateAll(
      (items) =>
        items.filter(
          (item) =>
            (item as HTMLInputElement).checked &&
            (item as HTMLInputElement)
              .closest("label")
              ?.innerText.includes("GOES-East"),
        ).length,
    );
  expect(checked).toBe(1);
});
