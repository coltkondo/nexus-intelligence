import { useEffect, useState } from "react";

/**
 * A shared clock for "now" markers. React's purity rules forbid reading
 * Date.now() during render, and charts should not shift on unrelated renders.
 */
export function useNow(intervalMs = 60_000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}
