import { useSyncExternalStore } from "react";
let now = Date.now();
const listeners = new Set<() => void>();
let timer: ReturnType<typeof setInterval> | undefined;
function publish() {
  now = Date.now();
  for (const listener of listeners) listener();
}
function visibility() {
  clearInterval(timer);
  if (!document.hidden && listeners.size) {
    publish();
    timer = setInterval(publish, 1000);
  }
}
function subscribe(listener: () => void) {
  listeners.add(listener);
  if (listeners.size === 1) {
    document.addEventListener("visibilitychange", visibility);
    visibility();
  }
  return () => {
    listeners.delete(listener);
    if (!listeners.size) {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", visibility);
    }
  };
}
export function useMotionClock() {
  return useSyncExternalStore(subscribe, () => now);
}
function subscribeMotion(listener: () => void) {
  const media = window.matchMedia("(prefers-reduced-motion: reduce)");
  media.addEventListener("change", listener);
  return () => media.removeEventListener("change", listener);
}
export function useReducedMotion() {
  return useSyncExternalStore(
    subscribeMotion,
    () => window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
}
function subscribeOnline(listener: () => void) {
  window.addEventListener("online", listener);
  window.addEventListener("offline", listener);
  return () => {
    window.removeEventListener("online", listener);
    window.removeEventListener("offline", listener);
  };
}
export function useBrowserOnline() {
  return useSyncExternalStore(subscribeOnline, () => navigator.onLine);
}
