import { describe, expect, it } from "vitest";
import type { Map as MapLibreMap } from "maplibre-gl";
import { regionBoundary, syncAircraft } from "./map";
import type { Position, Region } from "./api";
function mapHarness() {
  const sources = new Map<
    string,
    { data?: unknown; setData(data: unknown): void }
  >();
  const layers = new Map<string, Record<string, unknown>>([["nexus-grid", {}]]);
  const map = {
    getLayer: (id: string) => layers.get(id),
    hasImage: () => true,
    getSource: (id: string) => sources.get(id),
    addSource: (id: string) =>
      sources.set(id, {
        setData(data) {
          this.data = data;
        },
      }),
    addLayer: (layer: { id: string }) => layers.set(layer.id, layer),
    setLayoutProperty: () => {},
  } as unknown as MapLibreMap;
  return { map, sources, layers };
}
describe("aircraft map contract", () => {
  it("uses longitude first, reported track, ground colors and a selection outside clustering", () => {
    const { map, sources, layers } = mapHarness();
    const p = {
      identifier: "a00001",
      longitude: -77.04,
      latitude: 38.9,
      ground_track_deg: 90,
      on_ground: false,
      barometric_altitude_m: 9000,
      stale: true,
    } as Position;
    const preferences = {
      selected: p.identifier,
      labels: true,
      airports: true,
      colored: true,
      trails: false,
    };
    syncAircraft(
      map,
      [p, { ...p, identifier: "a00002", on_ground: true }],
      [],
      [],
      preferences,
    );
    const data = sources.get("skyline-aircraft")!.data as {
      features: {
        properties: Record<string, unknown>;
        geometry: { coordinates: number[] };
      }[];
    };
    expect(data.features[0].geometry.coordinates).toEqual([-77.04, 38.9]);
    expect(data.features[0].properties).toMatchObject({
      color: "#c6a2ec",
      ground_track_deg: 90,
      stale: true,
    });
    expect(data.features[1].properties.color).toBe("#f4bd72");
    expect(layers.get("skyline-selected")!.source).toBe("skyline-selection");
    expect(layers.has("skyline-labels")).toBe(true);
    expect(layers.has("skyline-airport-labels")).toBe(true);
    const count = layers.size;
    syncAircraft(map, [], [], [], preferences);
    expect(layers.size).toBe(count);
    expect(sources.get("skyline-selection")!.data).toEqual({
      type: "FeatureCollection",
      features: [],
    });
  });
  it("uses geodesic nautical-mile circles including at polar latitudes", () => {
    const region = {
      latitude: 38.9,
      longitude: -77.04,
      radius_nm: 45,
    } as Region;
    const boundary = regionBoundary(region);
    expect(boundary).toHaveLength(73);
    expect(boundary[0][0]).toBeCloseTo(region.longitude, 5);
    expect(boundary[0][1] - region.latitude).toBeCloseTo(
      (((45 * 1852) / 6371008.8) * 180) / Math.PI,
      5,
    );
    expect(
      regionBoundary({ ...region, latitude: 90 })
        .flat()
        .every(Number.isFinite),
    ).toBe(true);
  });
});
