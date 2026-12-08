import { afterEach, describe, expect, it, vi } from "vitest";
import type { Map as MapLibreMap } from "maplibre-gl";
import { startAircraftAnimation } from "./animation";
import { useSkyline, type Position } from "./api";
import { motionDefaults } from "./motion";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});
describe("shared motion scheduler", () => {
  it("pauses hidden tabs, follows without zoom changes, honors reduced motion and cancels on cleanup", async () => {
    vi.useFakeTimers({ now: new Date("2026-12-07T12:00:10Z") });
    const documentEvents = Object.assign(new EventTarget(), { hidden: false });
    const media = Object.assign(new EventTarget(), { matches: false });
    vi.stubGlobal("document", documentEvents);
    vi.stubGlobal("window", { matchMedia: () => media });
    const frames = new Map<number, FrameRequestCallback>();
    let id = 0;
    vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
      frames.set(++id, callback);
      return id;
    });
    vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
    useSkyline.setState({
      ...motionDefaults,
      estimatedMotion: true,
      selected: "a00001",
      follow: true,
    });
    const data = vi.fn();
    const source = { setData: data };
    const camera = vi.fn();
    const map = {
      getSource: () => source,
      getLayer: () => ({}),
      getBounds: () => ({ contains: () => true }),
      getCenter: () => ({ lng: 0, lat: 0 }),
      easeTo: camera,
    } as unknown as MapLibreMap;
    const p = {
      identifier: "a00001",
      longitude: 0,
      latitude: 0,
      observed_at: "2026-12-07T12:00:00Z",
      ground_speed_mps: 100,
      ground_track_deg: 90,
      barometric_altitude_m: 9000,
      geometric_altitude_m: 9000,
      on_ground: false,
      stale: false,
    } as Position;
    const stop = startAircraftAnimation(map, () => [p]);
    const frame = async () => {
      const entry = frames.entries().next().value!;
      frames.delete(entry[0]);
      entry[1](performance.now());
      await vi.advanceTimersByTimeAsync(0);
    };
    vi.advanceTimersByTime(200);
    await frame();
    expect(data).toHaveBeenCalled();
    expect(camera).toHaveBeenCalled();
    expect(camera.mock.calls[0][0]).not.toHaveProperty("zoom");
    const estimated = data.mock.calls[0][0].features[0];
    expect(estimated.properties.positionState).toBe("estimated");
    documentEvents.hidden = true;
    documentEvents.dispatchEvent(new Event("visibilitychange"));
    expect(frames.size).toBe(0);
    const calls = data.mock.calls.length;
    vi.advanceTimersByTime(10000);
    expect(data.mock.calls.length).toBe(calls);
    documentEvents.hidden = false;
    documentEvents.dispatchEvent(new Event("visibilitychange"));
    await frame();
    media.matches = true;
    media.dispatchEvent(new Event("change"));
    await frame();
    const confirmed = data.mock.calls.at(-4)![0].features[0];
    expect(confirmed.geometry.coordinates).toEqual([0, 0]);
    stop();
    vi.advanceTimersByTime(10000);
    expect(frames.size).toBe(0);
    const stopped = data.mock.calls.length;
    useSkyline.setState({ labels: false });
    documentEvents.dispatchEvent(new Event("visibilitychange"));
    media.dispatchEvent(new Event("change"));
    expect(frames.size).toBe(0);
    expect(data.mock.calls.length).toBe(stopped);
  });
});
