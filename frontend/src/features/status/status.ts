import { useQuery } from "@tanstack/react-query";
import { useEffect, useState, useSyncExternalStore } from "react";
import { readRelease, readSystemStatus } from "./api";

function subscribe(listener: () => void) {
  window.addEventListener("online", listener);
  window.addEventListener("offline", listener);
  return () => {
    window.removeEventListener("online", listener);
    window.removeEventListener("offline", listener);
  };
}

export function useRelease() {
  return useQuery({
    queryKey: ["release"],
    queryFn: ({ signal }) => readRelease(signal),
    staleTime: Infinity,
    retry: false,
  });
}

export function useSystemStatus() {
  const online = useSyncExternalStore(subscribe, () => navigator.onLine);
  const query = useQuery({
    queryKey: ["system-status"],
    queryFn: ({ signal }) => readSystemStatus(signal),
    refetchInterval: 15_000,
    retry: false,
  });
  const status =
    !online || query.isError || query.data?.api === false
      ? "Disconnected"
      : !query.data
        ? "Checking"
        : query.data.database
          ? "Services ready"
          : "Database unavailable";
  return { ...query, online, status };
}

const utc = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
  timeZone: "UTC",
});

export function formatUtc(value: number) {
  return utc.format(value);
}

export function useUtcClock() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1_000);
    return () => clearInterval(timer);
  }, []);
  return formatUtc(now);
}
