import { observedTime } from "../atlas/api";
import { useAircraft, useHealth, useSkyline } from "./api";
import { positionAt } from "./motion";
import {
  useBrowserOnline,
  useMotionClock,
  useReducedMotion,
} from "./motionHooks";

export default function MotionControls() {
  const state = useSkyline();
  const aircraft = useAircraft();
  const health = useHealth();
  const now = useMotionClock();
  const reduced = useReducedMotion();
  const online = useBrowserOnline();
  const positions = aircraft.data?.positions ?? [];
  const rendered = positions.map((p) => positionAt(p, now, state, reduced));
  return (
    <details className="motion-controls">
      <summary>
        Synchronization and motion ·{" "}
        {state.autoSync
          ? state.refreshSeconds + " s cache refresh"
          : "Refresh paused"}{" "}
        ·{" "}
        {state.estimatedMotion && !reduced
          ? "Estimates enabled"
          : "Confirmed only"}
      </summary>
      <div className="aviation-controls">
        <label>
          <input
            type="checkbox"
            checked={state.autoSync}
            onChange={(e) => state.set({ autoSync: e.target.checked })}
          />
          Automatic synchronization
        </label>
        <label>
          Backend refresh (s)
          <input
            type="number"
            min={5}
            max={120}
            value={state.refreshSeconds}
            onChange={(e) => {
              const value = e.target.valueAsNumber;
              if (value >= 5 && value <= 120)
                state.set({ refreshSeconds: value });
            }}
          />
        </label>
        <button
          className="tool-button"
          aria-pressed={!state.estimatedMotion}
          onClick={() => state.set({ estimatedMotion: false })}
        >
          Confirmed positions only
        </button>
        <label>
          <input
            type="checkbox"
            checked={state.estimatedMotion}
            onChange={(e) => state.set({ estimatedMotion: e.target.checked })}
          />
          Estimated motion
        </label>
        <label>
          <input
            type="checkbox"
            checked={state.showConfirmed}
            onChange={(e) => state.set({ showConfirmed: e.target.checked })}
          />
          Last confirmed position
        </label>
        <label>
          <input
            type="checkbox"
            checked={state.showIndicators}
            onChange={(e) => state.set({ showIndicators: e.target.checked })}
          />
          Extrapolation indicators
        </label>
        <label>
          Animation quality
          <select
            value={state.quality}
            onChange={(e) =>
              state.set({ quality: e.target.value as typeof state.quality })
            }
          >
            <option value="low">Low · up to 5 fps</option>
            <option value="balanced">Balanced · up to 15 fps</option>
            <option value="high">High · up to 30 fps</option>
          </select>
        </label>
        <button
          className="tool-button"
          disabled={!state.selected}
          aria-pressed={state.follow}
          onClick={() => state.set({ follow: !state.follow })}
        >
          {state.follow ? "Stop following" : "Follow selected aircraft"}
        </button>
        <label>
          Airborne estimate limit (s)
          <input
            type="number"
            min={1}
            max={120}
            value={state.maxAirborneSeconds}
            onChange={(e) => {
              const v = e.target.valueAsNumber;
              if (v >= 1 && v <= 120) state.set({ maxAirborneSeconds: v });
            }}
          />
        </label>
        <label>
          Low altitude limit (s)
          <input
            type="number"
            min={1}
            max={60}
            value={state.maxLowSeconds}
            onChange={(e) => {
              const v = e.target.valueAsNumber;
              if (v >= 1 && v <= 60) state.set({ maxLowSeconds: v });
            }}
          />
        </label>
        <label>
          Low altitude threshold (ft)
          <input
            type="number"
            min={0}
            max={20000}
            step={100}
            value={Math.round(state.lowAltitudeM / 0.3048)}
            onChange={(e) => {
              const v = e.target.valueAsNumber;
              if (v >= 0 && v <= 20000) state.set({ lowAltitudeM: v * 0.3048 });
            }}
          />
        </label>
      </div>
      <p className="motion-status" role="status">
        Backend ·{" "}
        {!online || aircraft.isPaused
          ? "Disconnected"
          : aircraft.isError
            ? "Unavailable"
            : aircraft.isPending
              ? "Connecting"
              : "Connected"}
        {" · "}Frontend synced{" "}
        {aircraft.dataUpdatedAt
          ? new Date(aircraft.dataUpdatedAt)
              .toISOString()
              .replace("T", " ")
              .replace(/\.\d+Z$/, " UTC")
          : "Unavailable"}
        {" · "}
        {state.autoSync
          ? "Local refresh every " + state.refreshSeconds + " s"
          : "Automatic refresh paused"}
        {" · "}
        {positions.length} observed /{" "}
        {rendered.filter((p) => p.positionState === "estimated").length}{" "}
        estimated / {rendered.filter((p) => p.positionState === "stale").length}{" "}
        stale
      </p>
      <p className="motion-status">
        {state.follow
          ? "Following selected aircraft. Pan or zoom to exit follow mode."
          : "Follow mode off."}{" "}
        {reduced
          ? "Reduced motion preference is active. Estimates and animated reconciliation are disabled."
          : state.estimatedMotion
            ? "Estimated motion is a bounded visual projection. Dashed amber segments are estimates."
            : "Displaying confirmed coordinates."}{" "}
        Newer observations may be unavailable after the estimate window expires.
      </p>
      <p className="motion-status">
        Provider collection{" "}
        {health.data?.last_success_at
          ? observedTime(health.data.last_success_at)
          : "Unavailable"}{" "}
        · Provider interval{" "}
        {health.data?.poll_interval_seconds ?? "Unavailable"} s · Next scheduled
        provider collection unavailable through the API
        {health.data?.next_request_at
          ? " · Requests blocked until " +
            observedTime(health.data.next_request_at)
          : ""}
        . Ground aircraft remain at confirmed coordinates.
      </p>
    </details>
  );
}
