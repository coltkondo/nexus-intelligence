import { describe, expect, it } from "vitest";
import {
  clampIndex,
  coverageContains,
  coverageLabel,
  distanceKm,
  formatAge,
  formatUtc,
  frameAgeSeconds,
  frameGaps,
  legendFor,
  medianIntervalSeconds,
  nearest,
  orderFrames,
  playbackDelayMs,
  staleAfterSeconds,
  stepIndex,
  tileUrl,
  type StormFrame,
} from "./timeline";

function frame(minutes: number, product = "n0q"): StormFrame {
  return {
    provider: "iem",
    product,
    frame_time: new Date(Date.UTC(2026, 11, 7, 22, minutes, 0)).toISOString(),
    frame_time_source: "provider",
    crs: "EPSG:3857",
    image_format: "image/png",
    url: `https://example.test/${minutes}/{z}/{x}/{y}.png`,
    attribution: "IEM",
    age_seconds: 0,
  };
}

describe("radar frame ordering", () => {
  it("sorts provider frames oldest first and drops repeated timestamps", () => {
    const ordered = orderFrames([frame(10), frame(0), frame(10), frame(5)]);
    expect(ordered.map((f) => f.frame_time)).toEqual([
      frame(0).frame_time,
      frame(5).frame_time,
      frame(10).frame_time,
    ]);
  });

  it("derives cadence from provider timestamps, not wall clock", () => {
    expect(medianIntervalSeconds([frame(0), frame(5), frame(10)])).toBe(300);
    expect(medianIntervalSeconds([frame(0)])).toBeNull();
  });

  it("reports a missing interval instead of inventing a frame", () => {
    const gaps = frameGaps([frame(0), frame(5), frame(40), frame(45)]);
    expect(gaps).toHaveLength(1);
    expect(gaps[0].afterIndex).toBe(1);
    expect(gaps[0].seconds).toBe(2100);
    expect(gaps[0].missing).toBeGreaterThan(1);
  });

  it("treats an equal cadence as continuous", () => {
    expect(frameGaps([frame(0), frame(5), frame(10), frame(15)])).toEqual([]);
  });
});

describe("playback index", () => {
  it("clamps and steps without leaving the stored range", () => {
    expect(clampIndex(-4, 10)).toBe(0);
    expect(clampIndex(99, 10)).toBe(9);
    expect(clampIndex(Number.NaN, 10)).toBe(0);
    expect(stepIndex(0, -1, 10, false)).toBe(0);
    expect(stepIndex(9, 1, 10, false)).toBe(9);
    expect(stepIndex(9, 1, 10, true)).toBe(0);
    expect(stepIndex(0, -1, 10, true)).toBe(9);
  });

  it("maps speed to a bounded frame delay", () => {
    expect(playbackDelayMs(0.5)).toBe(2400);
    expect(playbackDelayMs(1)).toBe(1200);
    expect(playbackDelayMs(4)).toBe(500);
    expect(playbackDelayMs(0)).toBe(1200);
  });
});

describe("frame state", () => {
  it("computes age from the provider timestamp", () => {
    const f = frame(0);
    const now = Date.parse(f.frame_time) + 6 * 60_000;
    expect(frameAgeSeconds(f, now)).toBe(360);
    expect(formatAge(360)).toBe("6 min old");
    expect(formatUtc(f.frame_time)).toBe("22:00:00Z");
  });

  it("marks stale frames relative to the provider cadence", () => {
    expect(staleAfterSeconds(300)).toBe(900);
    expect(staleAfterSeconds(120)).toBe(900);
    expect(staleAfterSeconds(900)).toBe(2700);
  });
});

describe("coverage", () => {
  const conus = { west: -126, south: 23, east: -66, north: 50 };

  it("contains points inside the published box only", () => {
    expect(coverageContains(conus, -77, 38.9)).toBe(true);
    expect(coverageContains(conus, -140, 38.9)).toBe(false);
    expect(coverageContains(conus, -77, 55)).toBe(false);
    expect(coverageContains(null, -77, 38.9)).toBe(false);
  });

  it("handles an antimeridian coverage box", () => {
    const pacific = { west: 170, south: -20, east: -170, north: 20 };
    expect(coverageContains(pacific, 179, 0)).toBe(true);
    expect(coverageContains(pacific, -179, 0)).toBe(true);
    expect(coverageContains(pacific, 0, 0)).toBe(false);
  });

  it("labels coverage without implying measured precipitation", () => {
    expect(coverageLabel(conus)).toContain("126°–66°W");
    expect(coverageLabel(null)).toBe("Coverage not published");
  });
});

describe("locations and imagery requests", () => {
  it("finds the nearest saved location and distance", () => {
    const found = nearest(
      [
        { name: "DC", latitude: 38.9, longitude: -77.03 },
        { name: "Atlanta", latitude: 33.75, longitude: -84.39 },
      ],
      { latitude: 38.8, longitude: -77.1 },
    );
    expect(found?.item.name).toBe("DC");
    expect(found?.distanceKm).toBeLessThan(30);
    expect(
      distanceKm({ latitude: 0, longitude: 0 }, { latitude: 0, longitude: 1 }),
    ).toBeGreaterThan(100);
  });

  it("pins the stored frame timestamp into the proxied tile URL", () => {
    const url = tileUrl(
      "nowcoast",
      "conus_base_reflectivity_mosaic",
      "2026-12-07T23:00:05Z",
      5,
      9,
      12,
    );
    expect(url).toBe(
      "/api/storm/radar/tiles/nowcoast/conus_base_reflectivity_mosaic/5/9/12.png?time=2026-12-07T23%3A00%3A05Z",
    );
  });

  it("only publishes a reflectivity legend for reflectivity products", () => {
    expect(legendFor("n0q")?.unit).toBe("dBZ");
    expect(legendFor("conus_base_reflectivity_mosaic")?.stops.at(0)?.dbz).toBe(
      5,
    );
    expect(legendFor("sea_surface_temp")).toBeNull();
  });
});
