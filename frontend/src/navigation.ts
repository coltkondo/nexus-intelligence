import {
  Bell,
  CloudLightning,
  Compass,
  Globe2,
  History,
  Newspaper,
  Plane,
  Server,
  TrendingUp,
} from "lucide-react";
import { useSyncExternalStore } from "react";

export const routes = [
  {
    path: "/",
    name: "Overview",
    icon: Compass,
    description: "Map and system overview",
  },
  {
    path: "/skyline",
    name: "Skyline",
    icon: Plane,
    description: "Aviation intelligence",
  },
  {
    path: "/atlas",
    name: "Atlas",
    icon: Globe2,
    description: "Earthquakes and natural events",
  },
  {
    path: "/storm",
    name: "Storm",
    icon: CloudLightning,
    description: "Weather intelligence",
  },
  {
    path: "/signal",
    name: "Signal",
    icon: Newspaper,
    description: "News and public information",
  },
  {
    path: "/quant",
    name: "Quant",
    icon: TrendingUp,
    description: "Financial and economic analytics",
  },
  {
    path: "/sentinel",
    name: "Sentinel",
    icon: Server,
    description: "Personal infrastructure monitoring",
  },
  {
    path: "/archive",
    name: "Archive",
    icon: History,
    description: "Historical playback and research",
  },
  {
    path: "/watchtower",
    name: "Watchtower",
    icon: Bell,
    description: "Alerts and notifications",
  },
] as const;

function subscribe(listener: () => void) {
  window.addEventListener("popstate", listener);
  return () => window.removeEventListener("popstate", listener);
}

export function usePath() {
  return useSyncExternalStore(
    subscribe,
    () => window.location.pathname.replace(/\/+$/, "") || "/",
  );
}

export function navigate(path: string) {
  if (window.location.pathname === path) return;
  window.history.pushState(null, "", path);
  window.dispatchEvent(new PopStateEvent("popstate"));
  requestAnimationFrame(() =>
    document.getElementById("workspace")?.focus({ preventScroll: true }),
  );
}

export function navigateToMap() {
  const current = window.location.pathname.replace(/\/+$/, "");
  if (
    current !== "/atlas" &&
    current !== "/storm" &&
    !current.startsWith("/skyline")
  )
    navigate("/");
}
