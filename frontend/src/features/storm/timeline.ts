export interface StormFrame {
  provider: string;
  product: string;
  frame_time: string;
  frame_time_source: "provider" | "retrieval";
  crs: string;
  image_format: string;
  url: string;
  attribution: string;
  age_seconds: number;
}

export interface StormCoverage {
  west: number;
  south: number;
  east: number;
  north: number;
}

export interface StormProduct {
  provider: string;
  product: string;
  title: string;
  description: string | null;
  crs: string;
  image_format: string;
  temporal_support: string;
  attribution: string;
  license_name: string | null;
  license_url: string | null;
  homepage: string | null;
  coverage: StormCoverage | null;
  url_template: string;
  enabled: boolean;
  frame_count: number;
  newest_frame_at: string | null;
}

export interface FrameGap {
  afterIndex: number;
  beforeIndex: number;
  from: string;
  to: string;
  seconds: number;
  missing: number;
}

export const reflectivityStops: { dbz: number; color: string }[] = [
  { dbz: 5, color: "#04e9e7" },
  { dbz: 10, color: "#019ff4" },
  { dbz: 15, color: "#0300f4" },
  { dbz: 20, color: "#02fd02" },
  { dbz: 25, color: "#01c501" },
  { dbz: 30, color: "#008e00" },
  { dbz: 35, color: "#fdf802" },
  { dbz: 40, color: "#e5bc00" },
  { dbz: 45, color: "#fd9500" },
  { dbz: 50, color: "#fd0000" },
  { dbz: 55, color: "#d40000" },
  { dbz: 60, color: "#bc0000" },
  { dbz: 65, color: "#f800fd" },
  { dbz: 70, color: "#9854c6" },
];

export function legendFor(product: string) {
  if (!/reflectivity|n0q|n0r|n0b/i.test(product)) return null;
  return {
    title: "Base reflectivity",
    unit: "dBZ",
    stops: reflectivityStops,
    note: "Provider-rendered palette · approximate",
  };
}

export function orderFrames(frames: StormFrame[]): StormFrame[] {
  const seen = new Set<string>();
  return frames
    .filter((frame) => {
      if (seen.has(frame.frame_time)) return false;
      seen.add(frame.frame_time);
      return true;
    })
    .sort((a, b) => Date.parse(a.frame_time) - Date.parse(b.frame_time));
}

export function medianIntervalSeconds(frames: StormFrame[]): number | null {
  if (frames.length < 2) return null;
  const intervals: number[] = [];
  for (let index = 1; index < frames.length; index += 1) {
    const seconds =
      (Date.parse(frames[index].frame_time) -
        Date.parse(frames[index - 1].frame_time)) /
      1000;
    if (seconds > 0) intervals.push(seconds);
  }
  if (!intervals.length) return null;
  intervals.sort((a, b) => a - b);
  const middle = Math.floor(intervals.length / 2);
  return intervals.length % 2
    ? intervals[middle]
    : (intervals[middle - 1] + intervals[middle]) / 2;
}

export function frameGaps(frames: StormFrame[], factor = 1.75): FrameGap[] {
  const median = medianIntervalSeconds(frames);
  if (!median) return [];
  const gaps: FrameGap[] = [];
  for (let index = 1; index < frames.length; index += 1) {
    const seconds =
      (Date.parse(frames[index].frame_time) -
        Date.parse(frames[index - 1].frame_time)) /
      1000;
    if (seconds <= median * factor) continue;
    gaps.push({
      afterIndex: index - 1,
      beforeIndex: index,
      from: frames[index - 1].frame_time,
      to: frames[index].frame_time,
      seconds,
      missing: Math.max(1, Math.round(seconds / median) - 1),
    });
  }
  return gaps;
}

export function clampIndex(index: number, count: number): number {
  if (count <= 0) return 0;
  if (!Number.isFinite(index)) return 0;
  return Math.max(0, Math.min(count - 1, Math.round(index)));
}

export function stepIndex(
  index: number,
  delta: number,
  count: number,
  loop: boolean,
): number {
  if (count <= 0) return 0;
  const next = index + delta;
  if (loop) return ((next % count) + count) % count;
  return Math.max(0, Math.min(count - 1, next));
}

export function frameAgeSeconds(frame: StormFrame, now = Date.now()): number {
  return Math.max(0, (now - Date.parse(frame.frame_time)) / 1000);
}

export function playbackDelayMs(speed: number): number {
  if (!Number.isFinite(speed) || speed <= 0) return 1200;
  return Math.max(500, Math.round(1200 / speed));
}

export function coverageContains(
  coverage: StormCoverage | null | undefined,
  longitude: number,
  latitude: number,
): boolean {
  if (!coverage) return false;
  if (latitude < coverage.south || latitude > coverage.north) return false;
  if (coverage.west <= coverage.east)
    return longitude >= coverage.west && longitude <= coverage.east;
  return longitude >= coverage.west || longitude <= coverage.east;
}

export function coverageLabel(coverage: StormCoverage | null | undefined) {
  if (!coverage) return "Coverage not published";
  return `${Math.abs(coverage.west).toFixed(0)}°–${Math.abs(coverage.east).toFixed(0)}°${
    coverage.east < 0 ? "W" : "E"
  }, ${coverage.south.toFixed(0)}°–${coverage.north.toFixed(0)}°N`;
}

export interface Located {
  latitude: number;
  longitude: number;
}

export function distanceKm(a: Located, b: Located): number {
  const radius = 6371;
  const toRad = (value: number) => (value * Math.PI) / 180;
  const dLat = toRad(b.latitude - a.latitude);
  const dLon = toRad(b.longitude - a.longitude);
  const lat1 = toRad(a.latitude);
  const lat2 = toRad(b.latitude);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
  return 2 * radius * Math.asin(Math.min(1, Math.sqrt(h)));
}

export function nearest<T extends Located>(
  items: T[],
  point: Located,
): { item: T; distanceKm: number } | null {
  let best: { item: T; distanceKm: number } | null = null;
  for (const item of items) {
    const km = distanceKm(item, point);
    if (!best || km < best.distanceKm) best = { item, distanceKm: km };
  }
  return best;
}

export function formatUtc(iso: string, seconds = true): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  const hh = String(date.getUTCHours()).padStart(2, "0");
  const mm = String(date.getUTCMinutes()).padStart(2, "0");
  const ss = String(date.getUTCSeconds()).padStart(2, "0");
  return `${hh}:${mm}${seconds ? `:${ss}` : ""}Z`;
}

export function formatDayUtc(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

export function formatAge(seconds: number): string {
  if (!Number.isFinite(seconds)) return "—";
  if (seconds < 90) return "just now";
  if (seconds < 3600) return `${Math.round(seconds / 60)} min old`;
  return `${(seconds / 3600).toFixed(1)} h old`;
}

export function staleAfterSeconds(medianSeconds: number | null): number {
  return Math.max(900, (medianSeconds ?? 300) * 3);
}

export function tileTemplate(
  provider: string,
  product: string,
  frameTime: string,
): string {
  return `/api/storm/radar/tiles/${provider}/${encodeURIComponent(product)}/{z}/{x}/{y}.png?time=${encodeURIComponent(frameTime)}`;
}

export function tileUrl(
  provider: string,
  product: string,
  frameTime: string,
  z: number,
  x: number,
  y: number,
): string {
  return tileTemplate(provider, product, frameTime)
    .replace("{z}", String(z))
    .replace("{x}", String(x))
    .replace("{y}", String(y));
}
