import { describe, expect, it } from "vitest";
import type { StormAlert } from "./api";
import {
  alertCounts,
  alertExpiresSoon,
  alertKind,
  boundsFromGeometry,
  defaultAlertFilters,
  matchesAlertFilters,
  withinHours,
} from "./alerts";

const now = Date.parse("2026-12-08T18:00:00Z");

function alert(overrides: Partial<StormAlert> = {}): StormAlert {
  return {
    id: 1,
    provider: "nws",
    provider_alert_id: "urn:test:1",
    event: "Winter Storm Warning",
    headline: "Winter Storm Warning issued for the District",
    area_desc: "District of Columbia",
    severity: "Severe",
    urgency: "Expected",
    certainty: "Likely",
    status: "Actual",
    message_type: "Alert",
    category: "Met",
    issuing_office: "LWX",
    kind: "warning",
    display_priority: 700,
    source_url: "https://api.weather.gov/alerts/urn:test:1",
    state: "active",
    sent_at: "2026-12-08T16:00:00Z",
    effective_at: "2026-12-08T16:00:00Z",
    onset_at: null,
    expires_at: "2026-12-08T22:00:00Z",
    ends_at: null,
    last_seen_at: "2026-12-08T17:55:00Z",
    zones: ["DCZ001"],
    geometry_quality: "direct",
    geometry_available: true,
    saved_locations: [],
    ...overrides,
  };
}

describe("storm alert intelligence helpers", () => {
  it("classifies event families without changing official event text", () => {
    expect(alertKind("Winter Storm Warning")).toBe("warning");
    expect(alertKind("Severe Thunderstorm Watch")).toBe("watch");
    expect(alertKind("Coastal Flood Advisory")).toBe("advisory");
    expect(alertKind("Special Weather Statement")).toBe("statement");
    expect(alert().event).toBe("Winter Storm Warning");
  });

  it("filters by view, severity, office, region and headline", () => {
    const warning = alert();
    const watch = alert({
      id: 2,
      event: "Winter Storm Watch",
      severity: "Moderate",
      issuing_office: "PHI",
      zones: ["NJZ001"],
      display_priority: 420,
    });
    expect(matchesAlertFilters(warning, defaultAlertFilters, now)).toBe(true);
    expect(matchesAlertFilters(watch, defaultAlertFilters, now)).toBe(true);
    expect(
      matchesAlertFilters(
        warning,
        {
          ...defaultAlertFilters,
          category: "watches",
        },
        now,
      ),
    ).toBe(false);
    expect(
      matchesAlertFilters(
        watch,
        {
          ...defaultAlertFilters,
          category: "watches",
        },
        now,
      ),
    ).toBe(true);
    expect(
      matchesAlertFilters(
        warning,
        {
          ...defaultAlertFilters,
          severity: "Extreme",
        },
        now,
      ),
    ).toBe(false);
    expect(
      matchesAlertFilters(
        warning,
        {
          ...defaultAlertFilters,
          office: "LWX",
          region: "DC",
          search: "district",
        },
        now,
      ),
    ).toBe(true);
    expect(
      matchesAlertFilters(
        warning,
        {
          ...defaultAlertFilters,
          significantOnly: true,
        },
        now,
      ),
    ).toBe(true);
    expect(
      matchesAlertFilters(
        alert({ zones: ["FLZ001", "GAZ002"] }),
        { ...defaultAlertFilters, region: "GA" },
        now,
      ),
    ).toBe(true);
  });

  it("does not count expired alerts as active or intersect them", () => {
    const expired = alert({
      state: "expired",
      expires_at: "2026-12-08T17:00:00Z",
      saved_locations: [
        {
          slug: "washington-dc",
          name: "Washington",
          timezone: "America/New_York",
          origin: "saved",
          latitude: 38.9,
          longitude: -77.03,
          geometry_quality: "direct",
        },
      ],
    });
    expect(matchesAlertFilters(expired, defaultAlertFilters, now)).toBe(false);
    expect(alertExpiresSoon(expired, now)).toBe(false);
    expect(
      matchesAlertFilters(
        expired,
        { ...defaultAlertFilters, category: "ended" },
        now,
      ),
    ).toBe(true);
  });

  it("computes counts with intersections and recent windows", () => {
    const counts = alertCounts(
      [
        alert({
          saved_locations: [
            {
              slug: "washington-dc",
              name: "Washington",
              timezone: "America/New_York",
              origin: "saved",
              latitude: 38.9,
              longitude: -77.03,
              geometry_quality: "zone_derived",
            },
          ],
        }),
        alert({ id: 2, event: "Flood Advisory", severity: "Minor" }),
        alert({ id: 3, state: "cancelled" }),
      ],
      now,
    );
    expect(counts.activeWarnings).toBe(1);
    expect(counts.watchesAdvisories).toBe(1);
    expect(counts.savedIntersections).toBe(1);
    expect(counts.ended).toBe(1);
    expect(
      alertExpiresSoon(alert({ expires_at: "2026-12-08T18:30:00Z" }), now),
    ).toBe(true);
  });

  it("handles zone-derived and missing geometry without inventing bounds", () => {
    expect(
      boundsFromGeometry({
        type: "Polygon",
        coordinates: [
          [
            [-77.2, 38.8],
            [-76.9, 38.8],
            [-76.9, 39.1],
            [-77.2, 39.1],
            [-77.2, 38.8],
          ],
        ],
      }),
    ).toEqual([-77.2, 38.8, -76.9, 39.1]);
    expect(boundsFromGeometry(null)).toBeNull();
    expect(
      boundsFromGeometry({ type: "MultiPolygon", coordinates: [] }),
    ).toBeNull();
    expect(withinHours("2026-12-08T17:00:00Z", now, 2)).toBe(true);
    expect(withinHours("2026-12-07T17:00:00Z", now, 2)).toBe(false);
  });
});
