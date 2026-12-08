import { expect, test, type Page } from "@playwright/test";

async function openStorm(page: Page, query = "") {
  await page.goto(`/storm${query}`);
  await expect(page.getByRole("heading", { name: "Storm" })).toBeVisible();
  await expect(page.getByLabel("Storm radar workspace")).toBeVisible();
}

test("Overview summarizes stored STORM state without placeholders", async ({
  page,
}) => {
  await page.goto("/");
  const card = page.getByRole("region", { name: "Storm weather overview" });
  await expect(card).toBeVisible({ timeout: 20_000 });
  await expect(card.getByText("Active warnings")).toBeVisible();
  await expect(card.getByText("Latest radar")).toBeVisible();
  await expect(card.getByText("Saved locations")).toBeVisible();
  await expect(card.getByText(/UTC/).first()).toBeVisible();
  await card.getByRole("button", { name: "Details" }).click();
  await expect(card.getByText("Saved location weather")).toBeVisible();
  await expect(card.getByText("Significant official alerts")).toBeVisible();
  await expect(card.getByText("STORM provider status")).toBeVisible();
  await card.getByRole("link", { name: "Open STORM" }).click();
  await expect(page).toHaveURL(/\/storm$/);
  await expect(page.getByLabel("Storm radar workspace")).toBeVisible();
});

test("STORM exposes opt-in SKYLINE aviation overlays", async ({ page }) => {
  await openStorm(page);
  const layers = page.getByRole("complementary", { name: "Radar layers" });
  await expect(layers).toBeVisible();
  await expect(layers.getByText("Aviation overlays")).toBeVisible();
  const aircraft = layers.getByLabel("Observed aircraft");
  const airports = layers.getByLabel("Airports and flight category");
  await expect(aircraft).not.toBeChecked();
  await expect(airports).not.toBeChecked();
  await aircraft.check();
  await airports.check();
  await expect(aircraft).toBeChecked();
  await expect(airports).toBeChecked();
});

test("aircraft context deep link shows weather and preserves SKYLINE navigation", async ({
  page,
}) => {
  await openStorm(page, "?aircraft=6334db");
  const panel = page.getByRole("region", { name: "Aircraft weather context" });
  await expect(panel).toBeVisible({ timeout: 20_000 });
  await expect(panel.getByRole("heading", { name: "N3054T" })).toBeVisible({
    timeout: 20_000,
  });
  await expect(panel.getByText("Recent stored track")).toBeVisible();
  await expect(panel.getByText("Nearby airport weather")).toBeVisible();
  await expect(panel.getByText("Surface observation")).toBeVisible();
  await expect(panel.getByText("Altitude limitation")).toBeVisible();
  await expect(panel.getByText(/Map overlap does not establish/)).toBeVisible();
  await page.getByRole("button", { name: "Open SKYLINE inspector" }).click();
  await expect(page).toHaveURL(/\/skyline\?aircraft=6334db$/);
  await expect(page.getByRole("heading", { name: "Skyline" })).toBeVisible();
});

test("airport context deep link separates official aviation weather", async ({
  page,
}) => {
  await openStorm(page, "?airport=KDCA");
  const panel = page.getByRole("region", { name: "Airport weather context" });
  await expect(panel).toBeVisible({ timeout: 20_000 });
  await expect(
    panel.getByRole("heading", { name: "Official aviation weather" }),
  ).toBeVisible();
  await expect(panel.getByText("General surface forecast")).toBeVisible();
  await expect(panel.getByText("Radar archive context")).toBeVisible();
  await expect(panel.getByText(/not official aviation weather/)).toBeVisible();
  await page
    .getByRole("button", { name: "Open SKYLINE airport inspection" })
    .click();
  await expect(page).toHaveURL(/\/skyline\/airports\/KDCA$/);
});

test("SKYLINE aircraft and airport inspectors link back to STORM", async ({
  page,
}) => {
  await page.goto("/skyline?aircraft=6334db");
  const inspector = page.getByRole("region", { name: "Aircraft inspector" });
  await expect(inspector).toBeVisible({ timeout: 20_000 });
  await expect(
    inspector
      .getByRole("heading", { name: "N3054T", exact: true, level: 3 })
      .first(),
  ).toBeVisible({ timeout: 20_000 });
  await inspector.getByRole("button", { name: "Open in STORM" }).click();
  await expect(page).toHaveURL(/\/storm\?aircraft=6334db$/);
  await expect(
    page.getByRole("region", { name: "Aircraft weather context" }),
  ).toBeVisible({ timeout: 20_000 });

  await page.goto("/skyline/airports/KDCA");
  await page.getByRole("tab", { name: "STORM" }).click();
  const airport = page.getByRole("region", { name: "Airport weather context" });
  await expect(airport).toBeVisible({ timeout: 20_000 });
  await expect(
    airport.getByRole("heading", { name: "Official aviation weather" }),
  ).toBeVisible();
  await airport.getByRole("button", { name: "Open in STORM" }).click();
  await expect(page).toHaveURL(/\/storm\?airport=KDCA$/);
});

test("SKYLINE weather overlays show their own timestamps beside aviation freshness", async ({
  page,
}) => {
  await page.goto("/skyline");
  const controls = page.getByRole("region", { name: "Weather overlays" });
  await expect(controls).toBeVisible({ timeout: 20_000 });
  await controls.getByLabel("Radar", { exact: true }).check();
  await controls.getByLabel("Satellite", { exact: true }).check();
  const times = controls.getByLabel("Weather layer timestamps");
  await expect(times).toBeVisible();
  await expect(times).toContainText("Aircraft collection");
  await expect(times).toContainText("Radar frame");
  await expect(times).toContainText("Satellite");
  await expect(times).toContainText("UTC");
  await expect(controls.getByLabel("Radar", { exact: true })).toBeChecked();
});

test("weather failure leaves SKYLINE aviation usable", async ({ page }) => {
  await page.route("**/api/storm/radar/frames?**", (route) =>
    route.fulfill({ status: 503, json: { detail: "unavailable" } }),
  );
  await page.goto("/skyline");
  await expect(page.getByText(/Observed aircraft · \d+/)).toBeVisible({
    timeout: 20_000,
  });
  const controls = page.getByRole("region", { name: "Weather overlays" });
  await controls.getByLabel("Radar", { exact: true }).check();
  const times = controls.getByLabel("Weather layer timestamps");
  await expect(times).toContainText("Aircraft collection");
  await expect(times).toContainText("No archived frame");
  await expect(page.getByText(/Observed aircraft · \d+/)).toBeVisible();
});

test("regional analytics expose station-based scope and stored alerts", async ({
  page,
}) => {
  await openStorm(page);
  await page
    .getByRole("button", { name: "Toggle forecast and analysis" })
    .click();
  await page.getByRole("tab", { name: "Region" }).click();
  const region = page.getByRole("region", { name: "Regional analytics" });
  await expect(region).toBeVisible();
  await expect(
    region.getByText("Regional analytics · station-based"),
  ).toBeVisible();
  await expect(region.getByText("Reporting stations")).toBeVisible();
  await expect(region.getByText("Station temperature")).toBeVisible();
  await expect(region.getByText("Wind speed")).toBeVisible();
  await expect(
    region.getByText(
      /Regional statistics are station-based, not area-weighted/,
    ),
  ).toBeVisible();
  await expect(
    region.getByText(/No regional precipitation coverage/),
  ).toBeVisible();
});
