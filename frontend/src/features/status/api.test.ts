import { afterEach, describe, expect, it, vi } from "vitest";
import { readRelease, readSystemStatus } from "./api";

const releasePayload = {
  version: "0.1.0",
  commit: "a".repeat(40),
  build_date: "2026-12-08T12:34:56Z",
  migration: "0008_storm_alert_intelligence",
  modules: ["ATLAS", "SKYLINE", "Airport Intelligence", "STORM"],
  required_env: ["NEXUS_DB_APP_PASSWORD"],
  recommended_env: ["NEXUS_STORM_ENABLED"],
  known_limitations: ["Private network only."],
  source: "image",
};

afterEach(() => vi.unstubAllGlobals());

describe("readRelease", () => {
  it("reads the same-origin release route without caching", async () => {
    const fetch = vi.fn(() => Promise.resolve(Response.json(releasePayload)));
    vi.stubGlobal("fetch", fetch);
    await expect(readRelease()).resolves.toEqual(releasePayload);
    expect(fetch).toHaveBeenCalledWith(
      "/api/release",
      expect.objectContaining({ cache: "no-store" }),
    );
  });

  it("rejects an unexpected release payload", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json({ version: 1 }))),
    );
    await expect(readRelease()).rejects.toThrow("unexpected shape");
  });
});

describe("readSystemStatus", () => {
  it("reads the two same-origin status routes", async () => {
    const fetch = vi.fn((path: string) =>
      Promise.resolve(
        Response.json({ status: path === "/api/health" ? "ok" : "ready" }),
      ),
    );
    vi.stubGlobal("fetch", fetch);
    await expect(readSystemStatus()).resolves.toEqual({
      api: true,
      database: true,
    });
    expect(fetch.mock.calls.map(([path]) => path)).toEqual([
      "/api/health",
      "/api/ready",
    ]);
  });

  it("keeps a healthy API distinct from database unavailability", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) =>
        Promise.resolve(
          path === "/api/health"
            ? Response.json({ status: "ok" })
            : new Response(null, { status: 503 }),
        ),
      ),
    );
    await expect(readSystemStatus()).resolves.toEqual({
      api: true,
      database: false,
    });
  });

  it("handles a network error and unexpected content", async () => {
    const fetch = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("network unavailable"));
    fetch.mockResolvedValueOnce(new Response("<html></html>"));
    vi.stubGlobal("fetch", fetch);
    await expect(readSystemStatus()).resolves.toEqual({
      api: false,
      database: false,
    });
  });

  it("propagates caller cancellation to TanStack Query", async () => {
    const abort = new AbortController();
    abort.abort();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(abort.signal.reason));
    await expect(readSystemStatus(abort.signal)).rejects.toMatchObject({
      name: "AbortError",
    });
  });
});
