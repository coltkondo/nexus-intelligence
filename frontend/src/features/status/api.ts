interface SystemStatus {
  api: boolean;
  database: boolean;
}

export interface ReleaseInfo {
  version: string;
  commit: string | null;
  build_date: string | null;
  migration: string;
  modules: string[];
  required_env: string[];
  recommended_env: string[];
  known_limitations: string[];
  source: "image" | "development";
}

function isStringList(value: unknown): value is string[] {
  return (
    Array.isArray(value) && value.every((item) => typeof item === "string")
  );
}

export async function readRelease(signal?: AbortSignal): Promise<ReleaseInfo> {
  const timeout = AbortSignal.timeout(5_000);
  const requestSignal = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetch("/api/release", {
    headers: { Accept: "application/json" },
    cache: "no-store",
    signal: requestSignal,
  });
  if (!response.ok)
    throw new Error(`Release information unavailable (${response.status})`);
  const payload: unknown = await response.json();
  if (
    typeof payload !== "object" ||
    payload === null ||
    !("version" in payload) ||
    typeof payload.version !== "string" ||
    !("migration" in payload) ||
    typeof payload.migration !== "string" ||
    !("modules" in payload) ||
    !isStringList(payload.modules) ||
    !("required_env" in payload) ||
    !isStringList(payload.required_env) ||
    !("recommended_env" in payload) ||
    !isStringList(payload.recommended_env) ||
    !("known_limitations" in payload) ||
    !isStringList(payload.known_limitations) ||
    !("source" in payload) ||
    (payload.source !== "image" && payload.source !== "development")
  ) {
    throw new Error("Release information has an unexpected shape");
  }
  return payload as ReleaseInfo;
}

export async function readSystemStatus(
  signal?: AbortSignal,
): Promise<SystemStatus> {
  const timeout = AbortSignal.timeout(5_000);
  const requestSignal = signal ? AbortSignal.any([signal, timeout]) : timeout;

  async function check(path: string, expected: string): Promise<boolean> {
    try {
      const response = await fetch(path, {
        headers: { Accept: "application/json" },
        cache: "no-store",
        signal: requestSignal,
      });
      if (!response.ok) return false;
      const payload: unknown = await response.json();
      return (
        typeof payload === "object" &&
        payload !== null &&
        "status" in payload &&
        payload.status === expected
      );
    } catch (error) {
      if (signal?.aborted) throw error;
      return false;
    }
  }

  const [api, database] = await Promise.all([
    check("/api/health", "ok"),
    check("/api/ready", "ready"),
  ]);
  return { api, database };
}
