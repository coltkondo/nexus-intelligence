interface SystemStatus {
  api: boolean;
  database: boolean;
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
