import { afterEach, describe, expect, it, vi } from "vitest";
import { readSystemStatus } from "./api";

afterEach(() => vi.unstubAllGlobals());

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
