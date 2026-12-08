import { describe, expect, it } from "vitest";
import {
  distanceM,
  motionDefaults,
  MotionEngine,
  positionAt,
  project,
} from "./motion";
import type { Position } from "./api";
const observed = Date.parse("2026-12-07T12:00:00Z");
const position: Position = {
  identifier: "a00001",
  callsign: "TEST",
  aircraft_type: "TEST",
  longitude: 0,
  latitude: 0,
  observed_at: new Date(observed).toISOString(),
  collected_at: new Date(observed + 30000).toISOString(),
  barometric_altitude_m: 9000,
  geometric_altitude_m: 9000,
  ground_speed_mps: 100,
  ground_track_deg: 90,
  vertical_rate_mps: 0,
  on_ground: false,
  stale: false,
};
const settings = { ...motionDefaults, estimatedMotion: true };

describe("bounded geodesic motion", () => {
  it.each([
    [0, 0, 1000],
    [90, 1000, 0],
    [180, 0, -1000],
    [270, -1000, 0],
  ])("projects track %s in degrees with SI distance", (track, east, north) => {
    const projected = project(0, 0, track, 1000);
    expect(projected[0]).toBeCloseTo(east / 111195.08, 5);
    expect(projected[1]).toBeCloseTo(north / 111195.08, 5);
    expect(distanceM([0, 0], projected)).toBeCloseTo(1000, 5);
  });
  it("uses observed age and speed in m/s, leaving confirmed data untouched", () => {
    const rendered = positionAt(position, observed + 10000, settings);
    expect(rendered.positionState).toBe("estimated");
    expect(
      distanceM([0, 0], [rendered.longitude, rendered.latitude]),
    ).toBeCloseTo(1000, 5);
    expect(rendered.estimationSeconds).toBe(10);
    expect(rendered.confirmedLongitude).toBe(0);
    expect(position.longitude).toBe(0);
  });
  it.each([
    { on_ground: true },
    { on_ground: null },
    { ground_speed_mps: 0 },
    { ground_speed_mps: null },
    { ground_speed_mps: NaN },
    { ground_speed_mps: -1 },
    { ground_track_deg: null },
    { ground_track_deg: Infinity },
    { ground_track_deg: -1 },
    { ground_speed_mps: 801 },
  ])("does not estimate invalid or stationary telemetry %j", (patch) => {
    const rendered = positionAt(
      { ...position, ...patch },
      observed + 10000,
      settings,
    );
    expect(rendered.positionState).toBe("aging");
    expect(rendered.longitude).toBe(0);
  });
  it("marks stale and invalid observations explicitly", () => {
    expect(
      positionAt({ ...position, stale: true }, observed + 1000, settings)
        .positionState,
    ).toBe("stale");
    expect(
      positionAt(position, observed + 1201000, settings).positionState,
    ).toBe("stale");
    expect(
      positionAt({ ...position, latitude: 91 }, observed, settings)
        .positionState,
    ).toBe("unavailable");
    expect(
      positionAt({ ...position, observed_at: "invalid" }, observed, settings)
        .positionState,
    ).toBe("unavailable");
    expect(positionAt(position, observed - 1, settings).positionState).toBe(
      "unavailable",
    );
  });
  it("expires at sixty seconds and returns to the confirmed point", () => {
    expect(positionAt(position, observed + 60000, settings).positionState).toBe(
      "estimated",
    );
    const expired = positionAt(position, observed + 60001, settings);
    expect(expired.positionState).toBe("aging");
    expect(expired.longitude).toBe(0);
  });
  it.each([0, 1523.9, null])(
    "limits low or unknown altitude %s to twenty seconds",
    (altitude) => {
      const p = {
        ...position,
        barometric_altitude_m: altitude,
        geometric_altitude_m: altitude,
      };
      expect(positionAt(p, observed + 20000, settings).positionState).toBe(
        "estimated",
      );
      expect(positionAt(p, observed + 20001, settings).positionState).toBe(
        "aging",
      );
    },
  );
  it("preserves the 5,000 foot boundary and honors confirmed-only and reduced motion", () => {
    expect(
      positionAt(
        { ...position, barometric_altitude_m: 1524 },
        observed + 21000,
        settings,
      ).positionState,
    ).toBe("estimated");
    expect(
      positionAt(position, observed + 10000, motionDefaults).longitude,
    ).toBe(0);
    expect(
      positionAt(position, observed + 10000, settings, true).longitude,
    ).toBe(0);
    expect(positionAt(position, observed, motionDefaults).positionState).toBe(
      "confirmed",
    );
  });
  it("crosses the antimeridian without invalid longitude", () => {
    const p = positionAt(
      { ...position, longitude: 179.999 },
      observed + 10000,
      settings,
    );
    expect(p.longitude).toBeLessThan(-179);
    expect(p.longitude).toBeGreaterThanOrEqual(-180);
    expect(distanceM([179.999, 0], [p.longitude, p.latitude])).toBeCloseTo(
      1000,
      5,
    );
  });
});

describe("confirmed snapshot reconciliation", () => {
  it("blends small estimated corrections, then snaps large corrections", () => {
    const engine = new MotionEngine();
    engine.ingest([position], observed, false);
    const current = engine.sample(observed + 10000, settings)[0];
    const next = {
      ...position,
      longitude: current.longitude + 0.001,
      observed_at: new Date(observed + 10000).toISOString(),
    };
    engine.ingest([next], observed + 10100, true);
    expect(engine.sample(observed + 10100, settings)[0].reconciling).toBe(true);
    expect(
      engine.sample(observed + 10700, settings)[0].reconciling,
    ).toBeUndefined();
    const correction = {
      ...next,
      longitude: 10,
      observed_at: new Date(observed + 11000).toISOString(),
    };
    engine.ingest([correction], observed + 11000, true);
    const rendered = engine.sample(observed + 11000, settings)[0];
    expect(rendered.longitude).toBe(10);
    expect(rendered.reconciling).toBeUndefined();
  });
  it("removes absent aircraft, allows reappearance and rejects older revisions", () => {
    const engine = new MotionEngine();
    engine.ingest([position], observed, false);
    engine.ingest(
      [
        {
          ...position,
          longitude: 2,
          observed_at: new Date(observed + 1000).toISOString(),
        },
      ],
      observed + 1000,
      false,
    );
    engine.ingest([position], observed + 2000, false);
    expect(engine.sample(observed + 2000, motionDefaults)[0].longitude).toBe(2);
    engine.ingest([], observed + 3000, false);
    expect(engine.sample(observed + 3000, settings)).toEqual([]);
    engine.ingest([position], observed + 4000, false);
    expect(engine.sample(observed + 4000, settings)).toHaveLength(1);
    engine.clear();
    expect(engine.sample(observed + 5000, settings)).toEqual([]);
  });
  it("keeps offscreen positions confirmed and returns to confirmed data after long suspension", () => {
    const engine = new MotionEngine();
    engine.ingest([position], observed, false);
    expect(
      engine.sample(observed + 10000, settings, false, () => false)[0]
        .longitude,
    ).toBe(0);
    expect(engine.sample(observed + 61000, settings)[0].longitude).toBe(0);
  });
});
