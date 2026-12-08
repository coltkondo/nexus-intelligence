import { ExternalLink, Map, TriangleAlert } from "lucide-react";
import {
  useRegionAnalytics,
  type Distribution,
  type RegionAnalytics,
} from "./integration";
import { useStorm } from "./store";
import { formatUtc } from "./timeline";

type Bbox = [number, number, number, number];

function time(value: string | null | undefined) {
  return value
    ? `${formatUtc(value, false).replace(/Z$/, "")} UTC`
    : "Unavailable";
}

function DistributionBlock({
  title,
  distribution,
}: {
  title: string;
  distribution: Distribution | null;
}) {
  if (!distribution) {
    return (
      <section className="region-distribution">
        <h4>{title}</h4>
        <p className="storm-note">No usable samples in this window.</p>
      </section>
    );
  }
  const peak = Math.max(1, ...distribution.bins.map((bin) => bin.count));
  return (
    <section className="region-distribution">
      <h4>
        {title} <small>{distribution.unit}</small>
      </h4>
      <div className="region-distribution-stats">
        <span>
          p10 <b>{distribution.p10 ?? "—"}</b>
        </span>
        <span>
          median <b>{distribution.p50 ?? "—"}</b>
        </span>
        <span>
          p90 <b>{distribution.p90 ?? "—"}</b>
        </span>
        <span>
          n <b>{distribution.sample_count}</b>
        </span>
      </div>
      <div
        className="region-histogram"
        role="img"
        aria-label={`${title} distribution, ${distribution.sample_count} samples, median ${distribution.p50}, range ${distribution.minimum} to ${distribution.maximum} ${distribution.unit}`}
      >
        {distribution.bins.map((bin) => (
          <span
            key={bin.label}
            style={{ height: `${(bin.count / peak) * 100}%` }}
            title={`${bin.label}: ${bin.count}`}
          />
        ))}
      </div>
      <p className="storm-note">
        {distribution.minimum}–{distribution.maximum} {distribution.unit} · mean{" "}
        {distribution.mean}
      </p>
    </section>
  );
}

function PressureTrend({ analytics }: { analytics: RegionAnalytics }) {
  const points = analytics.stations.pressure_trend;
  if (points.length < 2) {
    return (
      <section className="region-pressure">
        <h4>Pressure trend</h4>
        <p className="storm-note">
          Insufficient hourly pressure samples in this window.
        </p>
      </section>
    );
  }
  const values = points.map((point) => point.mean_hpa);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const span = Math.max(1, high - low);
  const width = 300;
  const height = 78;
  const line = points
    .map((point, index) => {
      const x = (index / (points.length - 1)) * width;
      const y = height - ((point.mean_hpa - low) / span) * (height - 12) - 6;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  return (
    <section className="region-pressure">
      <h4>
        Pressure trend <small>hPa · hourly station mean</small>
      </h4>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`Mean pressure trend across ${points.length} hours, ${low.toFixed(1)} to ${high.toFixed(1)} hPa`}
      >
        <path
          d={`M 0 ${height - 6} H ${width}`}
          stroke="#466073"
          strokeWidth="1"
          fill="none"
        />
        <polyline
          points={line}
          fill="none"
          stroke="#83d7e4"
          strokeWidth="1.8"
        />
      </svg>
      <p className="storm-note">
        {points[0].mean_hpa.toFixed(1)} hPa at {time(points[0].hour)} →{" "}
        {points.at(-1)!.mean_hpa.toFixed(1)} hPa at {time(points.at(-1)!.hour)}{" "}
        · {points.length} hourly means
      </p>
    </section>
  );
}

export default function RegionAnalysis({ bbox }: { bbox: Bbox | null }) {
  const query = useRegionAnalytics(bbox, 24);
  const data = query.data;
  if (!bbox) {
    return (
      <section className="region-analysis" aria-label="Regional analytics">
        <p className="storm-note">
          Move the map to report a viewport before loading regional statistics.
        </p>
      </section>
    );
  }
  return (
    <section className="region-analysis" aria-label="Regional analytics">
      <header className="region-analysis-head">
        <div>
          <span className="storm-analysis-eyebrow">
            Regional analytics · station-based
          </span>
          <h2>
            <Map size={15} aria-hidden="true" /> Selected region
          </h2>
          <p className="storm-note">
            {bbox[0].toFixed(2)}° to {bbox[2].toFixed(2)}° longitude ·{" "}
            {bbox[1].toFixed(2)}° to {bbox[3].toFixed(2)}° latitude · rolling 24
            hours · source timestamps in UTC
          </p>
        </div>
      </header>
      {query.isPending && <p role="status">Loading stored regional records…</p>}
      {query.isError && (
        <p className="storm-note storm-warning-note" role="alert">
          Regional analytics are unavailable. Radar, alerts and aviation remain
          available.
        </p>
      )}
      {data && (
        <>
          <dl className="region-metrics">
            <div>
              <dt>Active official alerts</dt>
              <dd>{data.alerts.intersecting_region}</dd>
              <small>stored geometry intersects this region</small>
            </div>
            <div>
              <dt>Reporting stations</dt>
              <dd>
                {data.stations.reporting_stations} /{" "}
                {data.stations.stations_in_region}
              </dd>
              <small>latest observation in window</small>
            </div>
            <div>
              <dt>Latest observation</dt>
              <dd>{time(data.stations.latest_observation_at)}</dd>
              <small>
                {data.stations.latest_observation_at
                  ? "latest stored observation"
                  : "No observation"}
              </small>
            </div>
          </dl>

          {data.alerts.active_count === 0 &&
            data.alerts_without_geometry_in_scope > 0 && (
              <p className="storm-note storm-warning-note">
                No alert geometry intersects this region.{" "}
                {data.alerts_without_geometry_in_scope} stored active alert
                {data.alerts_without_geometry_in_scope === 1 ? "" : "s"} in
                scope lack usable geometry and cannot be assigned to it.
              </p>
            )}

          <div className="region-columns">
            <section>
              <h4>Alerts by event</h4>
              {data.alerts.by_event.length ? (
                <table className="region-counts">
                  <thead>
                    <tr>
                      <th>Event</th>
                      <th>Count</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.alerts.by_event.map((row) => (
                      <tr key={row.label}>
                        <td>{row.label}</td>
                        <td>{row.count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="storm-note">No active alert geometry.</p>
              )}
            </section>
            <section>
              <h4>Alerts by severity</h4>
              {data.alerts.by_severity.length ? (
                <table className="region-counts">
                  <thead>
                    <tr>
                      <th>Severity</th>
                      <th>Count</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.alerts.by_severity.map((row) => (
                      <tr key={row.label}>
                        <td>{row.label}</td>
                        <td>{row.count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="storm-note">No active alert geometry.</p>
              )}
            </section>
          </div>

          <div className="region-columns">
            <DistributionBlock
              title="Station temperature"
              distribution={data.stations.temperature}
            />
            <DistributionBlock
              title="Wind speed"
              distribution={data.stations.wind_speed}
            />
          </div>
          <PressureTrend analytics={data} />

          <section className="region-forecasts">
            <h4>Saved-location forecast summaries</h4>
            {data.forecasts.length ? (
              <div className="region-table-wrap">
                <table className="region-table">
                  <thead>
                    <tr>
                      <th>Location</th>
                      <th>Station</th>
                      <th>Observed</th>
                      <th>Modeled</th>
                      <th>Today</th>
                      <th>Alerts</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.forecasts.map((row) => (
                      <tr key={row.slug}>
                        <td>
                          <strong>{row.name}</strong>
                          <small>{row.timezone}</small>
                        </td>
                        <td>
                          {row.station_identifier ?? "—"}
                          {row.station_distance_km != null
                            ? ` · ${row.station_distance_km.toFixed(1)} km`
                            : ""}
                        </td>
                        <td>
                          {row.observed_temperature_c == null
                            ? "—"
                            : `${row.observed_temperature_c.toFixed(1)} °C`}
                          <small>{time(row.observed_at)}</small>
                        </td>
                        <td>
                          {row.modeled_temperature_c == null
                            ? "—"
                            : `${row.modeled_temperature_c.toFixed(1)} °C`}
                          <small>
                            {row.modeled_provider ?? "no provider"} ·{" "}
                            {time(row.modeled_at)}
                          </small>
                        </td>
                        <td>
                          {row.today_min_c == null || row.today_max_c == null
                            ? "—"
                            : `${row.today_min_c.toFixed(0)} / ${row.today_max_c.toFixed(0)} °C`}
                          <small>
                            {row.today_precipitation_probability_pct == null
                              ? "no precipitation probability"
                              : `${row.today_precipitation_probability_pct.toFixed(0)}% precipitation`}
                          </small>
                        </td>
                        <td>{row.alerts_active}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="storm-note">
                No saved location lies inside this region.
              </p>
            )}
          </section>

          <section className="region-recent">
            <h4>Recent official alert history</h4>
            {data.recent_alerts.length ? (
              <ul className="storm-context-list">
                {data.recent_alerts.map((alert) => (
                  <li key={alert.id}>
                    <button
                      type="button"
                      className="storm-link-button"
                      onClick={() => useStorm.getState().selectAlert(alert.id)}
                    >
                      <TriangleAlert size={11} aria-hidden="true" />{" "}
                      {alert.event}
                    </button>
                    <span>
                      {alert.severity ?? "Severity not stated"} · {alert.state}{" "}
                      · {time(alert.sent_at)}
                    </span>
                    {alert.headline && <small>{alert.headline}</small>}
                    {alert.source_url && (
                      <a
                        href={alert.source_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Official source{" "}
                        <ExternalLink size={10} aria-hidden="true" />
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="storm-note">
                No stored official alerts intersect this region in the window.
              </p>
            )}
          </section>

          <p className="storm-note">{data.alerts.method}</p>
          <p className="storm-note">{data.stations.note}</p>
          <ul className="storm-caveats">
            {data.caveats.map((caveat) => (
              <li key={caveat}>{caveat}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
