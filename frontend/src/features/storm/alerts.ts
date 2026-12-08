import type {
  GeoJSONGeometry,
  StormAlert,
  StormAlertFeature,
  StormAlertFeatureCollection,
} from "./api";

export type AlertKind =
  "warning" | "watch" | "advisory" | "statement" | "other";

export interface AlertFilterState {
  category: "active" | "warnings" | "watches" | "recent" | "ended" | "all";
  event: string;
  severity: string;
  office: string;
  region: string;
  status: string;
  hours: number;
  search: string;
  significantOnly: boolean;
}

export const defaultAlertFilters: AlertFilterState = {
  category: "active",
  event: "",
  severity: "",
  office: "",
  region: "",
  status: "",
  hours: 168,
  search: "",
  significantOnly: false,
};

export function alertKind(event: string | null | undefined): AlertKind {
  const value = (event ?? "").toLowerCase();
  if (value.includes("warning")) return "warning";
  if (value.includes("watch")) return "watch";
  if (value.includes("advisory")) return "advisory";
  if (value.includes("statement")) return "statement";
  return "other";
}

export function alertFamilyLabel(kind: AlertKind): string {
  if (kind === "warning") return "Warning";
  if (kind === "watch") return "Watch";
  if (kind === "advisory") return "Advisory";
  if (kind === "statement") return "Statement";
  return "Other";
}

export function severityRank(severity: string | null | undefined): number {
  switch ((severity ?? "").toLowerCase()) {
    case "extreme":
      return 4;
    case "severe":
      return 3;
    case "moderate":
      return 2;
    case "minor":
      return 1;
    default:
      return 0;
  }
}

export function alertStateLabel(state: string | null | undefined): string {
  switch (state) {
    case "active":
      return "Active";
    case "scheduled":
      return "Scheduled";
    case "expired":
      return "Expired";
    case "cancelled":
      return "Cancelled";
    case "withdrawn":
      return "Ended";
    default:
      return "Unknown";
  }
}

export function alertIsCurrent(alert: StormAlert): boolean {
  return alert.state === "active" || alert.state === "scheduled";
}

export function alertExpiresSoon(
  alert: StormAlert,
  nowMs = Date.now(),
  minutes = 60,
): boolean {
  if (!alertIsCurrent(alert)) return false;
  const expiry = alert.expires_at ?? alert.ends_at;
  if (!expiry) return false;
  const remaining = new Date(expiry).getTime() - nowMs;
  return remaining > 0 && remaining <= minutes * 60_000;
}

export function alertRegion(alert: StormAlert): string | null {
  const zone = alert.zones[0];
  if (!zone || zone.length < 2) return null;
  return zone.slice(0, 2);
}

export function alertRegions(alert: StormAlert): string[] {
  return [
    ...new Set(
      alert.zones
        .map((zone) => zone.slice(0, 2))
        .filter((region) => region.length === 2),
    ),
  ];
}

export function withinHours(
  value: string | null,
  nowMs: number,
  hours: number,
): boolean {
  if (!value) return false;
  const timestamp = new Date(value).getTime();
  if (!Number.isFinite(timestamp)) return false;
  return timestamp >= nowMs - hours * 3_600_000;
}

export function matchesAlertFilters(
  alert: StormAlert,
  filters: AlertFilterState,
  nowMs = Date.now(),
): boolean {
  if (
    filters.category === "active" ||
    filters.category === "warnings" ||
    filters.category === "watches" ||
    filters.category === "recent"
  ) {
    if (!alertIsCurrent(alert)) return false;
  }
  if (filters.category === "warnings" && alertKind(alert.event) !== "warning") {
    return false;
  }
  if (
    filters.category === "watches" &&
    alertKind(alert.event) !== "watch" &&
    alertKind(alert.event) !== "advisory"
  ) {
    return false;
  }
  if (filters.category === "recent" && !withinHours(alert.sent_at, nowMs, 24)) {
    return false;
  }
  if (filters.category === "ended" && alertIsCurrent(alert)) return false;
  if (filters.event && alert.event !== filters.event) return false;
  if (filters.severity && alert.severity !== filters.severity) return false;
  if (filters.office && alert.issuing_office !== filters.office) return false;
  if (filters.region && !alertRegions(alert).includes(filters.region))
    return false;
  if (filters.status && alert.state !== filters.status) return false;
  if (filters.significantOnly && severityRank(alert.severity) < 3) {
    return false;
  }
  if (filters.hours && !withinHours(alert.sent_at, nowMs, filters.hours)) {
    return false;
  }
  const query = filters.search.trim().toLowerCase();
  if (query) {
    const text = [
      alert.event,
      alert.headline,
      alert.area_desc,
      alert.issuing_office,
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    if (!text.includes(query)) return false;
  }
  return true;
}

export function alertCounts(alerts: StormAlert[], nowMs = Date.now()) {
  const current = alerts.filter(alertIsCurrent);
  return {
    activeWarnings: current.filter(
      (alert) => alertKind(alert.event) === "warning",
    ).length,
    watchesAdvisories: current.filter((alert) => {
      const kind = alertKind(alert.event);
      return kind === "watch" || kind === "advisory";
    }).length,
    recent: current.filter((alert) => withinHours(alert.sent_at, nowMs, 24))
      .length,
    ended: alerts.filter(
      (alert) =>
        !alertIsCurrent(alert) && withinHours(alert.sent_at, nowMs, 24),
    ).length,
    savedIntersections: alerts.reduce(
      (total, alert) => total + alert.saved_locations.length,
      0,
    ),
  };
}

export function boundsFromGeometry(
  geometry: GeoJSONGeometry | null | undefined,
): [number, number, number, number] | null {
  if (!geometry) return null;
  const positions: [number, number][] = [];
  const walk = (value: unknown) => {
    if (!Array.isArray(value)) return;
    if (
      value.length >= 2 &&
      typeof value[0] === "number" &&
      typeof value[1] === "number"
    ) {
      positions.push([value[0], value[1]]);
      return;
    }
    for (const child of value) walk(child);
  };
  walk(geometry.coordinates);
  if (!positions.length) return null;
  let west = positions[0][0];
  let east = west;
  let south = positions[0][1];
  let north = south;
  for (const [longitude, latitude] of positions) {
    west = Math.min(west, longitude);
    east = Math.max(east, longitude);
    south = Math.min(south, latitude);
    north = Math.max(north, latitude);
  }
  return [west, south, east, north];
}

export function alertFeatureCollection(
  data: StormAlertFeatureCollection | undefined,
): StormAlertFeature[] {
  return data?.features ?? [];
}

export function alertDateLabel(value: string | null, timezone: string): string {
  if (!value) return "No expiry stated";
  try {
    return new Intl.DateTimeFormat("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
      timeZone: timezone,
      timeZoneName: "short",
    }).format(new Date(value));
  } catch {
    return value;
  }
}
