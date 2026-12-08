import { useState } from "react";
import {
  ArrowRight,
  ChevronDown,
  ChevronUp,
  CloudLightning,
  Radar,
  TriangleAlert,
} from "lucide-react";
import { useStormOverview } from "../features/storm/integration";
import { formatUtc } from "../features/storm/timeline";
import { navigate } from "../navigation";
import { RouteLink } from "./RouteLink";

function time(value: string | null | undefined) {
  return value
    ? `${formatUtc(value, false).replace(/Z$/, "")} UTC`
    : "Unavailable";
}

function temperature(value: number | null) {
  return value == null ? "—" : `${value.toFixed(0)} °C`;
}

/**
 * Compact STORM summary for the existing Overview. The collapsed bar keeps
 * the map height; details are overlaid rather than added as another grid row.
 * It reads one stored-data response and never fabricates zeroes for an outage.
 */
export default function StormOverview() {
  const query = useStormOverview();
  const data = query.data;
  const [open, setOpen] = useState(false);

  if (query.isPending) {
    return (
      <section
        className="storm-overview compact"
        aria-label="Storm weather overview"
      >
        <header>
          <h2>
            <CloudLightning size={15} aria-hidden="true" /> Storm
          </h2>
          <span className="storm-overview-muted">
            Loading stored weather status…
          </span>
        </header>
      </section>
    );
  }
  if (query.isError || !data) {
    return (
      <section
        className="storm-overview compact"
        aria-label="Storm weather overview"
      >
        <header>
          <h2>
            <CloudLightning size={15} aria-hidden="true" /> Storm
          </h2>
          <span className="storm-overview-warning">
            STORM status unavailable. Aviation and earthquake data are
            unaffected.
          </span>
          <RouteLink className="storm-link-button" href="/storm">
            Open STORM <ArrowRight size={12} aria-hidden="true" />
          </RouteLink>
        </header>
      </section>
    );
  }

  const significant = data.significant_alerts[0];
  return (
    <section
      className={`storm-overview compact state-${data.state}`}
      aria-label="Storm weather overview"
    >
      <header>
        <h2 title={data.coverage_label}>
          <CloudLightning size={15} aria-hidden="true" /> Storm
          <span className={`storm-chip ${data.state}`}>{data.state}</span>
        </h2>
        <dl className="storm-overview-inline">
          <div>
            <dt>
              <TriangleAlert size={11} aria-hidden="true" /> Active warnings
            </dt>
            <dd>{data.counts.warnings_active ?? 0}</dd>
          </div>
          <div>
            <dt>
              <Radar size={11} aria-hidden="true" /> Latest radar
            </dt>
            <dd>{time(data.latest_radar_at)}</dd>
          </div>
          <div>
            <dt>Saved locations</dt>
            <dd>{data.counts.saved_locations ?? 0}</dd>
          </div>
        </dl>
        <div className="storm-overview-actions">
          <button
            type="button"
            className="storm-link-button"
            aria-expanded={open}
            aria-controls="storm-overview-details"
            onClick={() => setOpen((value) => !value)}
          >
            Details
            {open ? (
              <ChevronUp size={12} aria-hidden="true" />
            ) : (
              <ChevronDown size={12} aria-hidden="true" />
            )}
          </button>
          <RouteLink className="storm-link-button" href="/storm">
            Open STORM <ArrowRight size={12} aria-hidden="true" />
          </RouteLink>
        </div>
      </header>

      <p className="storm-overview-latest">
        {significant ? (
          <button
            type="button"
            onClick={() => navigate(`/storm?alert=${significant.id}`)}
          >
            <TriangleAlert size={11} aria-hidden="true" /> Newest significant:{" "}
            <strong>{significant.event}</strong>
            <span>
              {" "}
              · {significant.severity ?? "severity not stated"} ·{" "}
              {time(significant.sent_at)}
            </span>
          </button>
        ) : (
          <span>
            No active stored alert area is available. This is not an all-clear.
          </span>
        )}
        {data.latest_alert_sent_at ? (
          <span className="storm-overview-muted">
            {" "}
            · Newest alert issued {time(data.latest_alert_sent_at)}
          </span>
        ) : null}
      </p>

      {open && (
        <div className="storm-overview-details" id="storm-overview-details">
          <div className="storm-overview-grid">
            <section aria-labelledby="storm-overview-alerts">
              <h3 id="storm-overview-alerts">Significant official alerts</h3>
              {data.significant_alerts.length ? (
                <ul className="storm-overview-alerts">
                  {data.significant_alerts.map((alert) => (
                    <li key={alert.id}>
                      <button
                        type="button"
                        onClick={() => navigate(`/storm?alert=${alert.id}`)}
                      >
                        <strong>{alert.event}</strong>
                        <span>
                          {alert.severity ?? "Severity not stated"} ·{" "}
                          {time(alert.sent_at)}
                        </span>
                        {alert.headline && <small>{alert.headline}</small>}
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="storm-note">
                  No active stored alert area is available. This is not an
                  all-clear.
                </p>
              )}
            </section>
            <section aria-labelledby="storm-overview-locations">
              <h3 id="storm-overview-locations">Saved location weather</h3>
              {data.saved_locations.length ? (
                <ul className="storm-overview-locations">
                  {data.saved_locations.map((location) => (
                    <li key={location.slug}>
                      <div>
                        <strong>{location.name}</strong>
                        <small>
                          {location.modeled_temperature_c == null
                            ? "Forecast unavailable"
                            : `Model ${temperature(location.modeled_temperature_c)}`}{" "}
                          ·{" "}
                          {location.observed_temperature_c == null
                            ? "No station"
                            : `Station ${temperature(location.observed_temperature_c)}`}
                        </small>
                      </div>
                      <span
                        className={
                          location.observed_stale ? "warning" : "storm-note"
                        }
                      >
                        {location.observed_at
                          ? `Observed ${time(location.observed_at)}`
                          : "No observation"}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="storm-note">No enabled saved locations.</p>
              )}
            </section>
          </div>

          <section aria-labelledby="storm-overview-providers">
            <h3 id="storm-overview-providers">STORM provider status</h3>
            {data.providers.length ? (
              <ul className="storm-overview-providers">
                {data.providers.map((provider) => (
                  <li key={`${provider.provider}/${provider.product}`}>
                    <span>
                      <strong>{provider.name}</strong> · {provider.product}
                    </span>
                    <span className={`storm-chip ${provider.state}`}>
                      {provider.state}
                    </span>
                    <small>
                      {provider.last_success_at
                        ? `Last success ${time(provider.last_success_at)}`
                        : "No successful collection"}
                    </small>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="storm-note">No provider status is available.</p>
            )}
          </section>

          {data.issues.length > 0 && (
            <p className="storm-note storm-warning-note" role="status">
              {data.issues.length} STORM provider issue
              {data.issues.length === 1 ? "" : "s"}:{" "}
              {data.issues.map((issue) => issue.code).join(", ")}. Stored data
              remains visible.
            </p>
          )}
          <p className="storm-note">
            Forecast and model values are not observations. Official alerts
            remain authoritative in the STORM console. {data.safety_notice}
          </p>
        </div>
      )}
    </section>
  );
}
