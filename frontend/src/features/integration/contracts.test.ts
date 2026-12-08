import { describe, expect, it } from "vitest";
import { weatherLayerRegistry, type WeatherLayerId } from "./contracts";

describe("weather layer registry", () => {
  it("exposes one identity per shared weather layer", () => {
    const ids = weatherLayerRegistry.map((layer) => layer.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids).toEqual(["radar", "alerts", "satellite", "temperature"]);
  });

  it("names the timestamp kind each layer must display", () => {
    const expected: Record<WeatherLayerId, string> = {
      radar: "observed_at",
      alerts: "issued_at",
      satellite: "observed_at",
      temperature: "valid_at",
    };
    for (const layer of weatherLayerRegistry)
      expect(layer.timestamp).toBe(expected[layer.id]);
  });

  it("keeps every layer attributable to a source", () => {
    for (const layer of weatherLayerRegistry) {
      expect(layer.source.length).toBeGreaterThan(0);
      expect(layer.module).toBe("storm");
      expect(["raster", "alert", "satellite"]).toContain(layer.kind);
    }
  });
});
