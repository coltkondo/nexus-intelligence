import { describe, expect, it } from "vitest";
import {
  altitudeColor,
  defaults,
  serverFilters,
  trailSegments,
  normalizeTrail,
  type Position,
} from "./api";
describe("aviation observations", () => {
  it("breaks sparse trails and antimeridian crossings", () => {
    const point = {
      longitude: 0,
      latitude: 0,
      barometric_altitude_m: null,
      observed_at: "2026-12-06T12:00:00Z",
    } as Position;
    expect(
      trailSegments([point, { ...point, observed_at: "2026-12-06T12:10:00Z" }]),
    ).toHaveLength(1);
    expect(
      trailSegments([point, { ...point, observed_at: "2026-12-06T12:30:00Z" }]),
    ).toHaveLength(0);
    expect(
      trailSegments([
        { ...point, longitude: 179 },
        { ...point, longitude: -179 },
      ]),
    ).toHaveLength(0);
  });
  it("preserves unknown altitude and exact band boundaries", () => {
    expect(altitudeColor(null)).toBe("#a0b0c1");
    expect(altitudeColor(2999)).toBe("#83d7e4");
    expect(altitudeColor(3000)).toBe("#80b8f2");
    expect(altitudeColor(9000)).toBe("#c6a2ec");
  });
});

it("keeps client-only aircraft filters out of the backend request", () => {
  const base = { ...defaults };
  expect(
    serverFilters({ ...base, type: "B738", ground: "true", freshness: "true" }),
  ).toEqual(serverFilters(base));
  expect(serverFilters({ ...base, q: "DAL" })).not.toEqual(serverFilters(base));
  expect(serverFilters({ ...base, region: "atlanta" })).not.toEqual(
    serverFilters(base),
  );
});

it("deduplicates, orders and bounds confirmed trail observations", () => {
  const points = Array.from(
    { length: 1002 },
    (_, index) =>
      ({ observed_at: new Date(index * 1000).toISOString() }) as Position,
  ).reverse();
  const normalized = normalizeTrail({
    points: [...points, points[0], { observed_at: "invalid" } as Position],
    truncated: true,
  });
  expect(normalized.points).toHaveLength(1000);
  expect(normalized.points[0].observed_at).toBe(new Date(2000).toISOString());
  expect(normalized.points.at(-1)!.observed_at).toBe(
    new Date(1001000).toISOString(),
  );
  expect(normalized.truncated).toBe(true);
});
