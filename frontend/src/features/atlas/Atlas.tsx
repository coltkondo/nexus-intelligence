import {
  Activity,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  RefreshCw,
} from "lucide-react";
import { useState, type FormEvent } from "react";
import { formatCoordinate } from "../map/geography";
import { useWorkspace } from "../map/store";
import {
  defaultFilters,
  eventItem,
  observedTime,
  pageSize,
  ranges,
  usgsEventLink,
  useAtlas,
  useEarthquakeDetails,
  useEarthquakeSource,
  useEarthquakes,
  type AtlasFilters,
  type EarthquakeItem,
} from "./api";
import { earthquakeColors } from "./map";

const dimensions = [
  ["min_magnitude", "Minimum magnitude", -10, 15],
  ["max_magnitude", "Maximum magnitude", -10, 15],
  ["min_depth", "Minimum depth (km)", -20, 1000],
  ["max_depth", "Maximum depth (km)", -20, 1000],
] as const;

export function EarthquakeFilters({ onApply }: { onApply: () => void }) {
  const applied = useAtlas((state) => state.filters);
  const [draft, setDraft] = useState(applied);
  const [error, setError] = useState("");
  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    for (const [minimum, maximum, name] of [
      [draft.min_magnitude, draft.max_magnitude, "magnitude"],
      [draft.min_depth, draft.max_depth, "depth"],
    ]) {
      if (minimum && maximum && Number(minimum) > Number(maximum)) {
        setError(`Minimum ${name} must not exceed its maximum.`);
        return;
      }
    }
    useAtlas.getState().apply(draft);
    if (useWorkspace.getState().selection?.kind === "earthquake")
      useWorkspace.getState().selectItem(null);
    onApply();
  }

  return (
    <form className="atlas-filters" onSubmit={apply}>
      <label>
        Search earthquakes
        <input
          type="search"
          maxLength={100}
          value={draft.q}
          onChange={(event) => setDraft({ ...draft, q: event.target.value })}
          placeholder="Place, title, or USGS event ID"
        />
      </label>
      <label>
        Observation period
        <select
          value={draft.range}
          onChange={(event) =>
            setDraft({
              ...draft,
              range: event.target.value as AtlasFilters["range"],
            })
          }
        >
          {Object.entries(ranges).map(([key, title]) => (
            <option key={key} value={key}>
              {title}
            </option>
          ))}
        </select>
      </label>
      <div className="atlas-filter-dimensions">
        {dimensions.map(([key, label, min, max]) => (
          <label key={key}>
            {label}
            <input
              type="number"
              min={min}
              max={max}
              step="any"
              value={draft[key]}
              onChange={(event) => {
                setDraft({ ...draft, [key]: event.target.value });
                setError("");
              }}
            />
          </label>
        ))}
      </div>
      {error && (
        <p role="alert" className="warning">
          {error}
        </p>
      )}
      <div className="detail-actions">
        <button type="submit" className="tool-button">
          Apply filters
        </button>
        <button
          type="button"
          className="tool-button"
          onClick={() => {
            setDraft(defaultFilters);
            setError("");
          }}
        >
          Reset fields
        </button>
      </div>
    </form>
  );
}

function QueryError({ retry }: { retry: () => void }) {
  return (
    <div className="atlas-query-error" role="status">
      <span>Earthquake data is unavailable.</span>
      <button type="button" className="tool-button" onClick={retry}>
        <RefreshCw size={14} /> Retry data
      </button>
    </div>
  );
}

export function EarthquakeList({
  onSelect,
}: {
  onSelect: (item: EarthquakeItem) => void;
}) {
  const selection = useWorkspace((state) => state.selection);
  const page = useAtlas((state) => state.page);
  const range = useAtlas((state) => state.filters.range);
  const { data, isPending, isError, refetch } = useEarthquakes();
  if (!data && isError) return <QueryError retry={() => void refetch()} />;
  if (isPending || !data)
    return (
      <p className="empty-copy atlas-message" role="status">
        Loading earthquake observations…
      </p>
    );
  const { list } = data;
  const hasNext =
    (page + 1) * pageSize < list.total && (page + 1) * pageSize <= 10_000;
  return (
    <div className="atlas-stream">
      {isError && <QueryError retry={() => void refetch()} />}
      <div className="atlas-list-title">
        <span>
          {list.total.toLocaleString()} matching · {ranges[range]}
        </span>
        {(page > 0 || hasNext) && (
          <div className="atlas-pages">
            <button
              type="button"
              className="icon-button"
              aria-label="Previous earthquake page"
              disabled={page === 0}
              onClick={() => useAtlas.getState().setPage(page - 1)}
            >
              <ChevronLeft size={16} />
            </button>
            <span>Page {page + 1}</span>
            <button
              type="button"
              className="icon-button"
              aria-label="Next earthquake page"
              disabled={!hasNext}
              onClick={() => useAtlas.getState().setPage(page + 1)}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        )}
      </div>
      {list.items.length === 0 ? (
        <p className="empty-copy atlas-message">
          No stored earthquakes match this window and filters.
        </p>
      ) : (
        <ul className="event-list" aria-label="USGS earthquake observations">
          {list.items.map((record) => {
            const item = eventItem(record);
            return (
              <li key={item.id}>
                <button
                  type="button"
                  aria-pressed={selection?.id === item.id}
                  onClick={() => onSelect(item)}
                >
                  <Activity size={15} aria-hidden="true" />
                  <strong>{record.place || record.title}</strong>
                  <span className="tabular">
                    {record.magnitude === null
                      ? "Unknown M"
                      : `M ${record.magnitude.toFixed(1)}`}
                  </span>
                  <span>{observedTime(record.occurred_at)}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

const bins = [
  ["below_2", "Below 2"],
  ["2_to_4", "2 to <4"],
  ["4_to_6", "4 to <6"],
  ["6_and_above", "6 and up"],
  ["unknown", "Unknown"],
] as const;
const depth = (value: number | null) =>
  value === null ? "—" : `${value.toFixed(1)} km`;

export function AtlasSummary() {
  const demo = useWorkspace((state) => state.demo);
  const { data, isError, refetch } = useEarthquakes(!demo);
  if (demo)
    return (
      <p className="atlas-message empty-copy">
        Statistics apply to stored USGS observations. Leave demo mode to view
        them.
      </p>
    );
  if (!data)
    return isError ? (
      <QueryError retry={() => void refetch()} />
    ) : (
      <p className="atlas-message empty-copy" role="status">
        Loading statistics…
      </p>
    );
  const { summary } = data;
  return (
    <section className="atlas-summary" aria-label="Earthquake statistics">
      {isError && <QueryError retry={() => void refetch()} />}
      <div className="atlas-summary-title">
        <strong className="tabular">{summary.total.toLocaleString()}</strong>
        <h3>Matching earthquakes</h3>
      </div>
      <p>Stored USGS observations · filtered</p>
      <p className="tabular">
        {observedTime(summary.window.start)} –{" "}
        {observedTime(summary.window.end)}
      </p>
      {summary.first_matching_at && (
        <p>
          Observation span: {observedTime(summary.first_matching_at)} –{" "}
          {observedTime(summary.last_matching_at)}
        </p>
      )}
      {data.truncated && (
        <p className="warning">
          Map shows the newest {data.markers.length.toLocaleString()} matches.
          Statistics cover all matches.
        </p>
      )}
      <h4>Magnitude distribution</h4>
      <ul className="atlas-distribution">
        {bins.map(([key, label]) => (
          <li key={key}>
            <span>{label}</span>
            <div className="atlas-bar" aria-hidden="true">
              <span
                style={{
                  width: `${summary.total ? (summary.magnitude_bins[key] / summary.total) * 100 : 0}%`,
                  backgroundColor: earthquakeColors[key],
                }}
              />
            </div>
            <strong className="tabular">
              {summary.magnitude_bins[key].toLocaleString()}
            </strong>
          </li>
        ))}
      </ul>
      <h4>Depth statistics · {summary.depth_count.toLocaleString()} known</h4>
      <dl className="atlas-depth">
        <div>
          <dt>Min</dt>
          <dd>{depth(summary.depth_min_km)}</dd>
        </div>
        <div>
          <dt>Mean</dt>
          <dd>{depth(summary.depth_mean_km)}</dd>
        </div>
        <div>
          <dt>Max</dt>
          <dd>{depth(summary.depth_max_km)}</dd>
        </div>
      </dl>
    </section>
  );
}

export function SourceNotice() {
  const demo = useWorkspace((state) => state.demo);
  const { data, isError } = useEarthquakeSource();
  if (demo || (!isError && data?.state === "fresh")) return null;
  const warning = isError || data?.state === "stale";
  return (
    <p
      className={`atlas-source-notice${warning ? " warning" : ""}`}
      role="status"
    >
      {isError
        ? "USGS collection status unavailable."
        : data?.state === "stale"
          ? "USGS observations may be stale."
          : data?.state === "paused"
            ? "USGS collection paused."
            : "Awaiting first USGS collection."}
      {data?.last_success_at &&
        ` Last successful sync ${observedTime(data.last_success_at)}.`}
    </p>
  );
}

export function EarthquakeDetails({ item }: { item: EarthquakeItem }) {
  const { data, isError, refetch } = useEarthquakeDetails(item.eventId);
  const url = data ? usgsEventLink(data.source_url) : undefined;
  const magnitude = data ? data.magnitude : item.magnitude;
  const [longitude, latitude] = data
    ? [data.longitude, data.latitude]
    : item.coordinates;
  return (
    <>
      <h3>{data?.title ?? item.title}</h3>
      {isError && <QueryError retry={() => void refetch()} />}
      {!data && !isError && <p role="status">Loading USGS details…</p>}
      <dl>
        <div>
          <dt>Magnitude</dt>
          <dd className="tabular">{magnitude?.toFixed(2) ?? "Unknown"}</dd>
        </div>
        <div>
          <dt>Depth</dt>
          <dd className="tabular">{data ? depth(data.depth_km) : "—"}</dd>
        </div>
        <div>
          <dt>Occurred</dt>
          <dd>{observedTime(data?.occurred_at ?? item.occurredAt)}</dd>
        </div>
        <div>
          <dt>Position</dt>
          <dd className="tabular">
            {formatCoordinate(latitude, "N", "S")} /{" "}
            {formatCoordinate(longitude, "E", "W")}
          </dd>
        </div>
        {data && (
          <>
            <div>
              <dt>USGS ID</dt>
              <dd>{data.source_event_id}</dd>
            </div>
            <div>
              <dt>Location</dt>
              <dd>{data.place ?? "Unspecified"}</dd>
            </div>
            <div>
              <dt>Source updated</dt>
              <dd>{observedTime(data.source_updated_at)}</dd>
            </div>
            <div>
              <dt>Last observed</dt>
              <dd>{observedTime(data.last_observed_at)}</dd>
            </div>
          </>
        )}
      </dl>
      {url && (
        <a
          className="tool-button"
          href={url}
          target="_blank"
          rel="noopener noreferrer"
        >
          Original USGS event <ExternalLink size={14} />
        </a>
      )}
    </>
  );
}
