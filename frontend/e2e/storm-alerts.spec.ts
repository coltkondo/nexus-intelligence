import { expect, test, type Page } from "@playwright/test";

const polygon = {
  type: "Polygon",
  coordinates: [
    [
      [-77.22, 38.78],
      [-76.88, 38.78],
      [-76.88, 39.08],
      [-77.22, 39.08],
      [-77.22, 38.78],
    ],
  ],
};

function alert(overrides: Record<string, unknown> = {}) {
  return {
    id: 1,
    provider: "nws",
    provider_alert_id: "urn:oid:nexus:test:1",
    event: "Winter Storm Warning",
    headline: "Winter Storm Warning issued for the District",
    area_desc: "District of Columbia; Montgomery, MD",
    severity: "Severe",
    certainty: "Likely",
    urgency: "Expected",
    status: "Actual",
    message_type: "Update",
    category: "Met",
    issuing_office: "NWS Baltimore MD/Washington DC",
    kind: "warning",
    display_priority: 700,
    source_url: "https://api.weather.gov/alerts/urn:oid:nexus:test:1",
    state: "active",
    sent_at: "2026-12-08T12:00:00Z",
    effective_at: "2026-12-08T12:00:00Z",
    onset_at: "2026-12-08T14:00:00Z",
    expires_at: "2026-12-08T22:00:00Z",
    ends_at: null,
    cancelled_at: null,
    withdrawn_at: null,
    first_seen_at: "2026-12-08T12:01:00Z",
    last_seen_at: "2026-12-08T13:55:00Z",
    zones: ["DCZ001", "MDC031"],
    geometry_quality: "direct",
    geometry_available: true,
    saved_locations: [
      {
        slug: "washington-dc",
        name: "Washington, District of Columbia",
        timezone: "America/New_York",
        origin: "saved",
        latitude: 38.9072,
        longitude: -77.0369,
        geometry_quality: "direct",
      },
    ],
    ...overrides,
  };
}

const expired = alert({
  id: 3,
  provider_alert_id: "urn:oid:nexus:test:3",
  event: "Flood Advisory",
  headline: "Flood Advisory expired",
  area_desc: "Arlington, VA",
  severity: "Minor",
  kind: "advisory",
  display_priority: 110,
  state: "expired",
  status: "Actual",
  message_type: "Alert",
  expires_at: "2026-12-08T13:00:00Z",
  zones: ["VAZ054"],
  saved_locations: [],
});

const overlapping = alert({
  id: 2,
  provider_alert_id: "urn:oid:nexus:test:2",
  headline: "Overlapping Winter Storm Warning issued for the District",
  display_priority: 695,
});

const listPayload = {
  generated_at: "2026-12-08T14:00:00Z",
  state: "ok",
  total: 3,
  truncated: false,
  items: [alert(), overlapping, expired],
  issues: [],
  safety_notice:
    "NEXUS is informational and is not a replacement for official emergency warning channels.",
};

const detailPayload = {
  ...alert(),
  description:
    "Heavy snow expected. Total snow accumulations of 5 to 8 inches.\nTravel could be very difficult.",
  instruction:
    "Travel only if necessary. Keep an emergency kit in your vehicle.",
  response: "Prepare",
  sender_name: "NWS Baltimore MD/Washington DC",
  parameters: { VTEC: ["/O.CON.KLWX.WS.W.0001.000000T0000Z-261208T2200Z/"] },
  source_metadata: { id: "urn:oid:nexus:test:1" },
  references: [
    {
      id: null,
      identifier: "urn:oid:nexus:test:0",
      sender: "NWS Baltimore MD/Washington DC",
      sent: "2026-12-08T08:00:00Z",
    },
  ],
  history: [
    {
      id: 2,
      event: "Winter Storm Warning",
      headline: "Winter Storm Warning issued for the District",
      severity: "Severe",
      status: "Actual",
      message_type: "Update",
      sent_at: "2026-12-08T12:00:00Z",
      received_at: "2026-12-08T12:01:00Z",
      source_url: "https://api.weather.gov/alerts/urn:oid:nexus:test:1",
      geometry_quality: "direct",
    },
    {
      id: 1,
      event: "Winter Storm Warning",
      headline: "Winter Storm Warning issued for the District",
      severity: "Severe",
      status: "Actual",
      message_type: "Alert",
      sent_at: "2026-12-08T08:00:00Z",
      received_at: "2026-12-08T08:01:00Z",
      source_url: "https://api.weather.gov/alerts/urn:oid:nexus:test:0",
      geometry_quality: "direct",
    },
  ],
  geometry: polygon,
  geometry_source: "provider_polygon",
  radar: [
    {
      provider: "iem",
      product: "n0q",
      title: "CONUS NEXRAD base reflectivity (N0Q, 0.5 dBZ)",
      frame_time: "2026-12-08T13:55:00Z",
      attribution: "Radar imagery from the Iowa Environmental Mesonet",
      homepage: "https://mesonet.agron.iastate.edu/",
    },
  ],
  safety_notice:
    "NEXUS is informational and is not a replacement for official emergency warning channels. Follow instructions from local emergency officials.",
  attribution: "Weather data from the NOAA National Weather Service",
};

const geojsonPayload = {
  type: "FeatureCollection",
  generated_at: "2026-12-08T14:00:00Z",
  feed_state: "ok",
  issues: [],
  features: [
    {
      type: "Feature",
      id: 1,
      geometry: polygon,
      properties: {
        id: 1,
        provider: "nws",
        provider_alert_id: "urn:oid:nexus:test:1",
        event: "Winter Storm Warning",
        kind: "warning",
        severity: "Severe",
        urgency: "Expected",
        certainty: "Likely",
        office: "NWS Baltimore MD/Washington DC",
        state: "active",
        headline: "Winter Storm Warning issued for the District",
        area_desc: "District of Columbia; Montgomery, MD",
        sent_at: "2026-12-08T12:00:00Z",
        expires_at: "2026-12-08T22:00:00Z",
        ends_at: null,
        geometry_quality: "direct",
        display_priority: 700,
        expiring_soon: false,
        source_url: "https://api.weather.gov/alerts/urn:oid:nexus:test:1",
      },
    },
    {
      type: "Feature",
      id: 2,
      geometry: polygon,
      properties: {
        id: 2,
        provider: "nws",
        provider_alert_id: "urn:oid:nexus:test:2",
        event: "Winter Storm Warning",
        kind: "warning",
        severity: "Severe",
        urgency: "Expected",
        certainty: "Likely",
        office: "NWS Baltimore MD/Washington DC",
        state: "active",
        headline: "Overlapping Winter Storm Warning issued for the District",
        area_desc: "District of Columbia; Montgomery, MD",
        sent_at: "2026-12-08T12:00:00Z",
        expires_at: "2026-12-08T22:00:00Z",
        ends_at: null,
        geometry_quality: "direct",
        display_priority: 695,
        expiring_soon: false,
        source_url: "https://api.weather.gov/alerts/urn:oid:nexus:test:2",
      },
    },
  ],
};

async function mockAlerts(page: Page) {
  await page.route("**/api/storm/alerts/geojson?**", (route) =>
    route.fulfill({ status: 200, json: geojsonPayload }),
  );
  await page.route("**/api/storm/alerts/1", (route) =>
    route.fulfill({ status: 200, json: detailPayload }),
  );
  await page.route("**/api/storm/alerts/2", (route) =>
    route.fulfill({
      status: 200,
      json: { ...detailPayload, id: 2, headline: overlapping.headline },
    }),
  );
  await page.route("**/api/storm/alerts?**", (route) =>
    route.fulfill({ status: 200, json: listPayload }),
  );
}

async function openStorm(page: Page) {
  await page.goto("/storm");
  await expect(page.getByLabel("Storm radar workspace")).toBeVisible();
  await expect(page.getByRole("slider", { name: "Radar frame" })).toBeEnabled({
    timeout: 45_000,
  });
}

test("shows official alert text, provenance and intersections in the event console", async ({
  page,
}) => {
  await mockAlerts(page);
  await openStorm(page);
  await page
    .getByRole("button", { name: "Open severe weather alert console" })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Severe weather console" }),
  ).toBeVisible();
  await expect(
    page.locator(".storm-alert-summary > div").first(),
  ).toContainText("2");
  const selected = page.getByRole("article", { name: "Selected alert" });
  await expect(selected).toContainText("Heavy snow expected");
  await expect(selected).toContainText("Travel only if necessary");
  await expect(selected).toContainText("Washington, District of Columbia");
  await expect(selected).toContainText("direct area");
  await expect(selected).toContainText(
    "not a replacement for official emergency warning channels",
  );
  await expect(
    selected.getByRole("link", { name: /Official NWS message/ }),
  ).toHaveAttribute(
    "href",
    "https://api.weather.gov/alerts/urn:oid:nexus:test:1",
  );
  await expect(selected).toContainText("Stored update history");
  await expect(page.getByText("CONUS NEXRAD base reflectivity")).toBeVisible();

  await page.getByLabel("Filter by region").selectOption("DC");
  await expect(
    page.getByRole("region", { name: "Official alerts" }),
  ).toContainText("Winter Storm Warning");
  await page.getByLabel("Filter by region").selectOption("");
  await page.getByLabel("Filter by event type").selectOption("Flood Advisory");
  await expect(
    page.getByRole("region", { name: "Official alerts" }),
  ).not.toContainText("Winter Storm Warning");
  await page.getByRole("tab", { name: /Ended/ }).click();
  await expect(
    page.getByRole("region", { name: "Official alerts" }),
  ).toContainText("Flood Advisory");
});

test("synchronizes a selected alert with the map and back from an alert area", async ({
  page,
}) => {
  await mockAlerts(page);
  await openStorm(page);
  await page
    .getByRole("button", { name: "Open severe weather alert console" })
    .first()
    .click();
  await page
    .getByRole("region", { name: "Official alerts" })
    .getByRole("button")
    .first()
    .click();
  await page.getByRole("button", { name: "Show affected area on map" }).click();
  await expect(
    page.getByRole("heading", { name: "Severe weather console" }),
  ).not.toBeVisible();
  await expect(page.getByLabel("Map position")).toContainText("38.9");

  const map = page.getByRole("region", { name: "Interactive world map" });
  const box = await map.boundingBox();
  if (!box) throw new Error("Map did not render");
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  const consoleHeading = page.getByRole("heading", {
    name: "Severe weather console",
  });
  await expect(consoleHeading).toBeVisible();
  await expect(
    page.getByRole("article", { name: "Selected alert" }),
  ).toContainText("Winter Storm Warning");
});

test("does not imply all-clear when the alert feed is unavailable", async ({
  page,
}) => {
  await page.route("**/api/storm/alerts/geojson?**", (route) =>
    route.fulfill({
      status: 503,
      json: { detail: "alert provider unavailable" },
    }),
  );
  await page.route("**/api/storm/alerts?**", (route) =>
    route.fulfill({
      status: 503,
      json: { detail: "alert provider unavailable" },
    }),
  );
  await openStorm(page);
  await expect(
    page.getByText(
      /Official alert feed unavailable\. Empty alert areas do not mean all clear/,
    ),
  ).toBeVisible({ timeout: 20_000 });
  await page
    .getByRole("button", { name: "Open severe weather alert console" })
    .first()
    .click();
  await expect(
    page.getByText(/Alert feed unavailable\. There is no all-clear signal/),
  ).toBeVisible();
});

test("keeps the severe weather console usable on a mobile viewport", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await mockAlerts(page);
  await openStorm(page);
  await page
    .getByRole("button", { name: "Open severe weather alert console" })
    .click();
  const dialog = page.getByRole("dialog", { name: "Severe weather console" });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Official NWS alerts");
  await expect(dialog).toContainText("Heavy snow expected");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    375,
  );
});
