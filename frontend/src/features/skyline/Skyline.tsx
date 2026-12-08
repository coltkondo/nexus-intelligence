import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { MapPin, Plane, RefreshCw, Maximize, Minimize } from "lucide-react";
import MotionControls from "./MotionControls";
import TrafficHistory from "./TrafficHistory";
import { SkylineWeatherControls } from "./WeatherLayers";
import { AircraftWeatherPanel } from "../storm/AviationContext";
import { positionAt } from "./motion";
import { useMotionClock, useReducedMotion } from "./motionHooks";
import { useSynchronization } from "./api";
import { useQuery } from "@tanstack/react-query";
import { useWorkspace } from "../map/store";
import { RouteLink } from "../../workspace/RouteLink";
import { observedTime } from "../atlas/api";
import {
  airports,
  defaults,
  read,
  useAircraft,
  useHealth,
  useSkyline,
  useTrail,
  type Position,
} from "./api";
const MapPanel = lazy(() => import("../map/MapPanel"));
const value = (n: number | null | undefined, unit: string) =>
  n == null ? "Unavailable" : n.toFixed(1) + " " + unit;
function focusPosition(
  p: { longitude: number; latitude: number },
  title: string,
  zoom = 9,
) {
  useWorkspace.getState().focusItem(
    {
      kind: "place",
      id: "aviation-focus",
      title,
      region: "Aviation",
      coordinates: [p.longitude, p.latitude],
    },
    zoom,
  );
  useWorkspace.getState().selectItem(null);
}
function Chart({
  points,
  field,
  title,
}: {
  points: Position[];
  field: "barometric_altitude_m" | "ground_speed_mps";
  title: string;
}) {
  const known = points.filter((p) => p[field] !== null);
  const values = known.map((p) => p[field]!);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const first = known.length ? Date.parse(known[0].observed_at) : 0;
  const last = known.length ? Date.parse(known.at(-1)!.observed_at) : 0;
  return (
    <section className="aviation-chart">
      <h4>{title}</h4>
      {known.length < 2 ? (
        <p>Insufficient observations</p>
      ) : (
        <>
          <svg
            viewBox="0 0 260 90"
            role="img"
            aria-label={
              title +
              ", " +
              known.length +
              " observations, range " +
              low.toFixed(1) +
              " to " +
              high.toFixed(1)
            }
          >
            <path d="M 10 5 V 75 H 250" fill="none" stroke="#466073" />
            {known.map((p) => (
              <circle
                key={p.observed_at}
                cx={
                  10 +
                  ((Date.parse(p.observed_at) - first) /
                    Math.max(1, last - first)) *
                    240
                }
                cy={70 - ((p[field]! - low) / Math.max(1, high - low)) * 60}
                r="2.5"
                fill="#83d7e4"
              >
                <title>
                  {observedTime(p.observed_at)} · {p[field]}
                </title>
              </circle>
            ))}
          </svg>
          <p>
            {low.toFixed(1)}–{high.toFixed(1)} · {known.length} measured fixes
          </p>
          <p>
            {observedTime(known[0].observed_at)} –{" "}
            {observedTime(known.at(-1)!.observed_at)}
          </p>
        </>
      )}
    </section>
  );
}

export function AircraftInspector() {
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    panel.current?.focus({ preventScroll: true });
  }, []);

  const state = useSkyline();
  const trail = useTrail();
  const [copied, setCopied] = useState("");
  const synchronization = useSynchronization();
  const health = useHealth();
  const now = useMotionClock();
  const reduced = useReducedMotion();
  const aircraft = useAircraft();
  const detail = useQuery({
    ...synchronization,
    queryKey: ["aircraft-detail", state.selected],
    enabled: !!state.selected,
    queryFn: ({ signal }) =>
      read<{ latest_position: Position; stale: boolean }>(
        "/aircraft/" + encodeURIComponent(state.selected!),
        signal,
      ),
    retry: false,
  });
  const p = detail.data?.latest_position;
  const rendered = p
    ? positionAt(
        { ...p, stale: detail.data?.stale ?? true },
        now,
        state,
        reduced,
      )
    : undefined;
  // Follow must use the snapshot fix the animation loop consumes; the detail
  // endpoint's freshness flag can differ from its region's snapshot.
  const snapshotPosition = aircraft.data?.positions.find(
    (p) => p.identifier === state.selected,
  );
  const snapshotRendered = snapshotPosition
    ? positionAt(snapshotPosition, now, state, reduced)
    : undefined;
  const snapshot = aircraft.data
    ? snapshotPosition
      ? "inside"
      : "outside"
    : aircraft.isPending
      ? "loading"
      : "unavailable";
  const followable =
    !!snapshotRendered &&
    snapshotRendered.positionState !== "stale" &&
    snapshotRendered.positionState !== "unavailable";
  const followHint =
    snapshot === "outside"
      ? "Follow unavailable while the aircraft is outside the filtered snapshot."
      : snapshot === "loading"
        ? "Follow unavailable while aircraft observations are loading."
        : snapshot === "unavailable"
          ? "Follow unavailable while aircraft observations are unavailable."
          : "Follow unavailable while the observation is stale or unavailable.";
  async function copyDetails() {
    try {
      if (!navigator.clipboard || !p) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(
        JSON.stringify(
          { ...p, source: "adsb.lol", license: "ODbL 1.0" },
          null,
          2,
        ),
      );
      setCopied("Copied details");
    } catch {
      setCopied("Clipboard unavailable");
    }
  }
  return (
    <section
      ref={panel}
      tabIndex={-1}
      aria-label="Aircraft inspector"
      className="selection-details aviation-inspector"
      onKeyDown={(event) => {
        if (event.key === "Escape")
          state.set({ selected: null, follow: false });
      }}
    >
      <h3>Aircraft inspector</h3>
      <button
        className="tool-button"
        onClick={() => state.set({ selected: null, follow: false })}
      >
        Close aircraft
      </button>
      {detail.isError && (
        <button className="tool-button" onClick={() => void detail.refetch()}>
          Retry aircraft details
        </button>
      )}
      {!p ? (
        <p role="status">
          {detail.isError
            ? "Aircraft details unavailable"
            : "Loading aircraft details…"}
        </p>
      ) : (
        <>
          <h3>{p.callsign || p.identifier}</h3>
          <p className={detail.data?.stale ? "warning" : ""}>
            {rendered?.positionState === "estimated"
              ? "Estimated position"
              : rendered?.positionState === "stale"
                ? "Stale observation"
                : rendered?.positionState === "aging"
                  ? "Aging observation"
                  : "Confirmed observation"}{" "}
            · adsb.lol
          </p>
          <dl>
            {[
              ["Identifier", p.identifier],
              ["Type", p.aircraft_type || "Unavailable"],
              ["Barometric altitude", value(p.barometric_altitude_m, "m")],
              ["Geometric altitude", value(p.geometric_altitude_m, "m")],
              ["Ground speed", value(p.ground_speed_mps, "m/s")],
              ["Ground track", value(p.ground_track_deg, "°")],
              ["Vertical rate", value(p.vertical_rate_mps, "m/s")],
              [
                "Last confirmed coordinates",
                p.latitude.toFixed(4) + ", " + p.longitude.toFixed(4),
              ],
              [
                "Ground status",
                p.on_ground === null
                  ? "Unavailable"
                  : p.on_ground
                    ? "Ground"
                    : "Airborne",
              ],
              ["Observed", observedTime(p.observed_at)],
              ["Position state", rendered?.positionState ?? "unavailable"],
              [
                "Observation age",
                rendered && Number.isFinite(rendered.ageSeconds)
                  ? Math.floor(rendered.ageSeconds) + " s"
                  : "Unavailable",
              ],
              [
                "Estimated coordinates",
                rendered?.positionState === "estimated"
                  ? rendered.latitude.toFixed(5) +
                    ", " +
                    rendered.longitude.toFixed(5)
                  : "Not estimated",
              ],
              [
                "Estimation duration",
                rendered?.positionState === "estimated"
                  ? rendered.estimationSeconds.toFixed(1) + " s"
                  : "Not estimated",
              ],
              [
                "Provider collection",
                observedTime(health.data?.last_success_at ?? null),
              ],
            ].map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
          <button
            className="tool-button"
            aria-pressed={state.follow}
            aria-describedby={followable ? undefined : "follow-unavailable"}
            disabled={!followable}
            onClick={() => {
              state.set({ follow: !state.follow });
            }}
          >
            {state.follow ? "Stop following aircraft" : "Follow aircraft"}
          </button>
          {!followable && (
            <p className="warning" id="follow-unavailable">
              {followHint}
            </p>
          )}
          <button className="tool-button" onClick={() => void copyDetails()}>
            Copy details
          </button>
          <p role="status">{copied}</p>
          {snapshot === "outside" && (
            <p className="warning">
              Aircraft is outside the current filtered snapshot. Showing
              retained details.
            </p>
          )}
          {rendered && ["aging", "stale"].includes(rendered.positionState) && (
            <p className="warning">
              Newer observations unavailable. Displaying the last confirmed
              position.
            </p>
          )}
          {trail.isPending ? (
            <p role="status">Loading stored history…</p>
          ) : trail.isError ? (
            <p>History unavailable</p>
          ) : (
            <>
              <Chart
                points={trail.data?.points ?? []}
                field="barometric_altitude_m"
                title="Observed altitude · m"
              />
              <Chart
                points={trail.data?.points ?? []}
                field="ground_speed_mps"
                title="Observed speed · m/s"
              />
              <p>
                Past 6 hours · {trail.data?.points.length ?? 0} stored fixes
                {trail.data?.truncated ? " · limited to newest 1,000" : ""}.
                Gaps over 20 minutes break the trail.
              </p>
            </>
          )}
          <AircraftWeatherPanel
            identifier={p.identifier}
            showSkylineLink={false}
          />
        </>
      )}
    </section>
  );
}
export default function Skyline() {
  const stage = useRef<HTMLDivElement>(null);
  const [fullscreen, setFullscreen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    const sync = () =>
      setFullscreen(document.fullscreenElement === stage.current);
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExpanded(false);
    };
    document.addEventListener("fullscreenchange", sync);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("fullscreenchange", sync);
      document.removeEventListener("keydown", escape);
    };
  }, []);
  async function toggleFullscreen() {
    if (expanded) {
      setExpanded(false);
      return;
    }
    if (fullscreen) {
      await document.exitFullscreen();
      return;
    }
    try {
      if (!stage.current?.requestFullscreen) throw new Error();
      await stage.current.requestFullscreen();
    } catch {
      setExpanded(true);
    }
  }
  const state = useSkyline();
  const aircraft = useAircraft();
  const health = useHealth();
  const synchronization = useSynchronization();
  const displayTime = useMotionClock();
  const reducedMotion = useReducedMotion();
  const deepLink = useRef<string | null>(null);
  useEffect(() => {
    const identifier = new URLSearchParams(window.location.search).get(
      "aircraft",
    );
    if (!identifier) return;
    deepLink.current = identifier.toLowerCase();
    useSkyline.getState().set({
      selected: identifier.toLowerCase(),
      follow: false,
      filters: defaults,
    });
  }, []);
  useEffect(() => {
    if (!deepLink.current) return;
    const position = aircraft.data?.positions.find(
      (item) => item.identifier === deepLink.current,
    );
    if (!position) return;
    deepLink.current = null;
    focusPosition(position, position.callsign || position.identifier);
  }, [aircraft.data]);
  const summary = useQuery({
    ...synchronization,
    queryKey: ["aircraft-summary", state.filters.region],
    queryFn: ({ signal }) =>
      read<{ total: number; airborne: number; on_ground: number }>(
        "/summary" +
          (state.filters.region
            ? "?region=" + encodeURIComponent(state.filters.region)
            : ""),
        signal,
      ),
    retry: false,
  });
  const [sort, setSort] = useState("callsign");
  const [page, setPage] = useState(0);
  const rows = [...(aircraft.data?.positions ?? [])].sort((a, b) =>
    sort === "altitude"
      ? (b.barometric_altitude_m ?? -Infinity) -
        (a.barometric_altitude_m ?? -Infinity)
      : sort === "speed"
        ? (b.ground_speed_mps ?? -Infinity) - (a.ground_speed_mps ?? -Infinity)
        : (a.callsign || a.identifier).localeCompare(
            b.callsign || b.identifier,
          ),
  );
  const safePage = Math.min(page, Math.max(0, Math.ceil(rows.length / 30) - 1));
  function filter(key: keyof typeof defaults, v: string) {
    state.set({ filters: { ...state.filters, [key]: v } });
    setPage(0);
  }
  return (
    <div
      ref={stage}
      className={"aviation-workspace" + (expanded ? " map-expanded" : "")}
    >
      <div className="aviation-main">
        <header className="map-toolbar">
          <h1>
            <Plane size={18} /> SKYLINE
          </h1>
          <div className="map-toolbar-actions">
            <RouteLink className="tool-button" href="/skyline/airports">
              <MapPin size={14} /> Airports
            </RouteLink>
            <button
              className="tool-button"
              onClick={() => void toggleFullscreen()}
            >
              {fullscreen || expanded ? (
                <Minimize size={14} />
              ) : (
                <Maximize size={14} />
              )}
              {fullscreen || expanded ? "Exit fullscreen" : "Fullscreen radar"}
            </button>
            <button
              className="tool-button"
              onClick={() => {
                void aircraft.refetch();
                void health.refetch();
                void summary.refetch();
              }}
            >
              <RefreshCw size={14} /> Refresh cache
            </button>
          </div>
        </header>
        <div className="aviation-controls">
          <label>
            Region
            <select
              value={state.filters.region}
              onChange={(e) => {
                filter("region", e.target.value);
                state.set({ selected: null, follow: false });
                const r = health.data?.regions.find(
                  (r) => r.slug === e.target.value,
                );
                if (r) focusPosition(r, r.name);
                else useWorkspace.getState().choosePreset("northAmerica");
              }}
            >
              <option value="">All monitored regions</option>
              {health.data?.regions.map((r) => (
                <option key={r.slug} value={r.slug}>
                  {r.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Airport preset
            <select
              defaultValue=""
              onChange={(e) => {
                const p = airports.find((p) => p.id === e.target.value);
                state.set({ follow: false });
                if (p)
                  focusPosition(
                    { longitude: p.coordinates[0], latitude: p.coordinates[1] },
                    p.id,
                    11,
                  );
              }}
            >
              <option value="">Choose airport</option>
              {airports.map((p) => (
                <option key={p.id}>{p.id}</option>
              ))}
            </select>
          </label>
          {(
            ["visible", "labels", "trails", "colored", "airports"] as const
          ).map((key) => (
            <label key={key}>
              <input
                type="checkbox"
                checked={state[key]}
                onChange={(e) => state.set({ [key]: e.target.checked })}
              />
              {key === "colored"
                ? "Altitude trail colors"
                : key === "visible"
                  ? "Aircraft layer"
                  : key}
            </label>
          ))}
        </div>
        <MotionControls />
        <SkylineWeatherControls />
        <p
          className={
            "atlas-source-notice" +
            (health.data?.state !== "fresh" ? " warning" : "")
          }
          role="status"
        >
          {health.isError
            ? "Collection status unavailable"
            : health.data
              ? health.data.state +
                " · Last sync " +
                observedTime(health.data.last_success_at) +
                " · quota " +
                health.data.quota_used +
                "/" +
                health.data.quota_limit +
                " · " +
                health.data.poll_interval_seconds +
                " s collection interval"
              : "Loading collection status…"}
        </p>
        <div className="map-stage">
          <Suspense fallback={<p>Loading radar…</p>}>
            <MapPanel onSelect={() => {}} earthquakes={[]} />
          </Suspense>
          <div className="map-legend">
            Aircraft altitude · m<br />
            Cyan &lt;3,000 · Blue &lt;9,000 · Violet ≥9,000
            <br />
            Amber ground · Slate unknown altitude · Faded aging/stale
            <br />
            Circle marker · Track unavailable
            <br />
            Amber halo / EST label · Estimated position
            <br />
            Hollow amber point · Last confirmed fix
          </div>
        </div>
        <details className="aviation-data" open>
          <summary>
            Observed aircraft · {rows.length}
            {aircraft.data?.truncated
              ? " of " + aircraft.data.total + " (map limit)"
              : ""}
          </summary>
          <p>
            {(health.data?.regions ?? [])
              .filter(
                (r) => !state.filters.region || r.slug === state.filters.region,
              )
              .map((r) => r.name + " (" + r.radius_nm + " NM) · " + r.freshness)
              .join(" / ") || "Monitoring region information unavailable"}
          </p>
          <p>
            {summary.data
              ? "Regional snapshot · " +
                summary.data.total +
                " observed · " +
                summary.data.airborne +
                " airborne · " +
                summary.data.on_ground +
                " ground"
              : summary.isError
                ? "Regional summary unavailable"
                : "Loading regional summary…"}
          </p>

          <div className="aviation-controls">
            <label>
              Search
              <input
                type="search"
                value={state.filters.q}
                maxLength={32}
                onChange={(e) => filter("q", e.target.value)}
              />
            </label>
            {(
              [
                "min_altitude_m",
                "max_altitude_m",
                "min_speed_mps",
                "max_speed_mps",
              ] as const
            ).map((k) => (
              <label key={k}>
                {
                  {
                    min_altitude_m: "Minimum altitude (m)",
                    max_altitude_m: "Maximum altitude (m)",
                    min_speed_mps: "Minimum speed (m/s)",
                    max_speed_mps: "Maximum speed (m/s)",
                  }[k]
                }
                <input
                  type="number"
                  step="any"
                  min={k.includes("altitude") ? -2000 : 0}
                  max={k.includes("altitude") ? 50000 : 800}
                  value={state.filters[k]}
                  onChange={(e) => filter(k, e.target.value)}
                />
              </label>
            ))}
            <label>
              Ground status
              <select
                value={state.filters.ground}
                onChange={(e) => filter("ground", e.target.value)}
              >
                <option value="">All</option>
                <option value="true">Ground</option>
                <option value="false">Airborne</option>
                <option value="null">Unknown</option>
              </select>
            </label>
            <label>
              Freshness
              <select
                value={state.filters.freshness}
                onChange={(e) => filter("freshness", e.target.value)}
              >
                <option value="">All</option>
                <option value="false">Recent</option>
                <option value="true">Stale</option>
              </select>
            </label>
            <label>
              Aircraft type
              <input
                value={state.filters.type}
                onChange={(e) => filter("type", e.target.value.toUpperCase())}
              />
            </label>
            <label>
              Sort
              <select value={sort} onChange={(e) => setSort(e.target.value)}>
                <option value="callsign">Callsign</option>
                <option value="altitude">Altitude descending</option>
                <option value="speed">Speed descending</option>
              </select>
            </label>
            <button
              className="tool-button"
              onClick={() => {
                state.set({ filters: defaults });
                setPage(0);
              }}
            >
              Reset filters
            </button>
          </div>
          {aircraft.isError && (
            <p role="alert">
              Aircraft cache unavailable. Check your connection and refresh.
            </p>
          )}
          {aircraft.isPending && <p role="status">Loading observations…</p>}
          {!aircraft.isPending && rows.length === 0 && (
            <p>No stored aircraft match these filters.</p>
          )}
          <div className="aviation-table">
            <table>
              <thead>
                <tr>
                  <th>Aircraft</th>
                  <th>Type</th>
                  <th>Altitude · m</th>
                  <th>Speed · m/s</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.slice(safePage * 30, safePage * 30 + 30).map((p) => (
                  <tr
                    key={p.identifier}
                    aria-selected={state.selected === p.identifier}
                  >
                    <td>
                      <button
                        onClick={() => {
                          state.set({ selected: p.identifier });
                          focusPosition(p, p.callsign || p.identifier);
                        }}
                      >
                        {p.callsign || p.identifier}
                      </button>
                    </td>
                    <td>{p.aircraft_type || "Unavailable"}</td>
                    <td>{value(p.barometric_altitude_m, "")}</td>
                    <td>{value(p.ground_speed_mps, "")}</td>
                    <td>
                      {
                        positionAt(p, displayTime, state, reducedMotion)
                          .positionState
                      }{" "}
                      ·{" "}
                      {p.on_ground === null
                        ? "Unknown"
                        : p.on_ground
                          ? "Ground"
                          : "Airborne"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button
            className="tool-button"
            disabled={safePage === 0}
            onClick={() => setPage(safePage - 1)}
          >
            Previous
          </button>
          <span> Page {safePage + 1} </span>
          <button
            className="tool-button"
            disabled={(safePage + 1) * 30 >= rows.length}
            onClick={() => setPage(safePage + 1)}
          >
            Next
          </button>
          <p>
            Filtered displayed snapshot · {rows.length} observed ·{" "}
            {rows.filter((p) => p.on_ground === false).length} airborne ·{" "}
            {rows.filter((p) => p.on_ground === true).length} ground
          </p>
          <p>
            Altitude distribution · &lt;3,000 m{" "}
            {
              rows.filter(
                (p) =>
                  p.barometric_altitude_m !== null &&
                  p.barometric_altitude_m < 3000,
              ).length
            }{" "}
            · 3,000–9,000 m{" "}
            {
              rows.filter(
                (p) =>
                  p.barometric_altitude_m !== null &&
                  p.barometric_altitude_m >= 3000 &&
                  p.barometric_altitude_m < 9000,
              ).length
            }{" "}
            · ≥9,000 m{" "}
            {
              rows.filter(
                (p) =>
                  p.barometric_altitude_m !== null &&
                  p.barometric_altitude_m >= 9000,
              ).length
            }{" "}
            · unknown{" "}
            {rows.filter((p) => p.barometric_altitude_m === null).length}
          </p>
          <p>
            Speed distribution · &lt;100 m/s{" "}
            {
              rows.filter(
                (p) => p.ground_speed_mps !== null && p.ground_speed_mps < 100,
              ).length
            }{" "}
            · ≥100 m/s{" "}
            {
              rows.filter(
                (p) => p.ground_speed_mps !== null && p.ground_speed_mps >= 100,
              ).length
            }{" "}
            · unknown {rows.filter((p) => p.ground_speed_mps === null).length}
          </p>
          <TrafficHistory />
          <p>
            Receiver coverage varies. Informational use only. Unsuitable for
            flight navigation.
          </p>
          <p>
            <a href="https://www.adsb.lol/">Aircraft data from adsb.lol</a> ·{" "}
            <a href="https://opendatacommons.org/licenses/odbl/1-0/">
              ODbL 1.0
            </a>
          </p>
        </details>
      </div>
      {state.selected && <AircraftInspector key={state.selected} />}
    </div>
  );
}
