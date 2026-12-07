import { describe, expect, it } from "vitest";
import { styleUrl } from "./style";
import { visibleEvents } from "./overlays";

const origin = "http://127.0.0.1:8090";

describe("workspace basemap", () => {
  it("accepts an OpenFreeMap style or same-origin custom style", () => {
    expect(styleUrl("https://tiles.openfreemap.org/styles/dark", origin)).toBe(
      "https://tiles.openfreemap.org/styles/dark",
    );
    expect(styleUrl("/data/custom-dark.json", origin)).toBe(
      `${origin}/data/custom-dark.json`,
    );
  });

  it.each([
    "http://tiles.openfreemap.org/styles/dark",
    "https://other.test/styles/dark",
    "//other.test/data/dark.json",
    "/api/ready",
    "https://user:pass@tiles.openfreemap.org/styles/dark",
  ])("rejects an unsupported style URL %s", (url) => {
    expect(() => styleUrl(url, origin)).toThrow("Unsupported basemap URL");
  });
});

describe("synthetic events", () => {
  it("never exposes the exercises outside demo mode", () => {
    expect(visibleEvents(false, "All")).toEqual([]);
    expect(visibleEvents(false, "Seismic")).toEqual([]);
  });

  it("uses the same filtered collection for the map and stream", () => {
    expect(visibleEvents(true, "All")).toHaveLength(2);
    expect(visibleEvents(true, "Weather").map((event) => event.id)).toEqual([
      "demo-weather",
    ]);
  });
});
