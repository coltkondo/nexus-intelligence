import { afterEach, expect, test, vi } from "vitest";
import { read, StormApiError } from "./api";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("a stalled STORM request rejects with a bounded timeout error", async () => {
  vi.useFakeTimers();
  vi.stubGlobal(
    "fetch",
    vi.fn((_url: string, options: RequestInit) => {
      return new Promise((_resolve, reject) => {
        options.signal?.addEventListener("abort", () => {
          reject(new DOMException("Aborted", "AbortError"));
        });
      });
    }),
  );

  const pending = read("/point");
  const assertion = expect(pending).rejects.toMatchObject({
    name: "StormApiError",
    code: "timeout",
  });
  await vi.advanceTimersByTimeAsync(15_000);
  await assertion;
});

test("HTTP 503 is classified as retryable and does not expose a generic Error", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      return new Response(JSON.stringify({ detail: "provider down" }), {
        status: 503,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );

  await expect(read("/point")).rejects.toMatchObject({
    name: "StormApiError",
    status: 503,
    code: "http",
  } satisfies Partial<StormApiError>);
});

test("a malformed success body is rejected explicitly", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      return new Response("{", {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );

  await expect(read("/point")).rejects.toMatchObject({
    name: "StormApiError",
    code: "invalid_response",
  } satisfies Partial<StormApiError>);
});
