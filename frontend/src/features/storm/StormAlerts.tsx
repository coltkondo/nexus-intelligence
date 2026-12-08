import {
  AlertTriangle,
  ExternalLink,
  MapPin,
  Radar,
  Search,
  ShieldAlert,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useStormAlertDetail, useStormAlerts } from "./api";
import type { StormAlert, StormAlertDetail, StormAlertVersion } from "./api";
import {
  alertCounts,
  alertFamilyLabel,
  alertExpiresSoon,
  alertIsCurrent,
  alertKind,
  alertRegions,
  alertStateLabel,
  boundsFromGeometry,
  defaultAlertFilters,
  matchesAlertFilters,
  type AlertFilterState,
} from "./alerts";
import { formatUtc } from "./timeline";
import { localStamp } from "./intel";
import { useStorm } from "./store";

const severityOptions = ["Extreme", "Severe", "Moderate", "Minor", "Unknown"];
const statusOptions = [
  ["", "Any status"],
  ["active", "Active"],
  ["scheduled", "Scheduled"],
  ["expired", "Expired"],
  ["cancelled", "Cancelled"],
  ["withdrawn", "Ended"],
] as const;
const timeOptions = [
  [6, "Last 6 hours"],
  [24, "Last 24 hours"],
  [72, "Last 3 days"],
  [168, "Last 7 days"],
  [720, "Last 30 days"],
] as const;

function AlertBadge({ alert }: { alert: StormAlert }) {
  return (
    <span className={`storm-alert-badge ${alertKind(alert.event)}`}>
      {alertFamilyLabel(alertKind(alert.event))}
    </span>
  );
}

function AlertTime({
  value,
  timezone,
  fallback = "—",
}: {
  value: string | null;
  timezone: string;
  fallback?: string;
}) {
  return <>{value ? localStamp(value, timezone) : fallback}</>;
}

function HistoryRow({
  version,
  timezone,
}: {
  version: StormAlertVersion;
  timezone: string;
}) {
  return (
    <li>
      <b>{version.message_type ?? "Update"}</b>
      <span>
        {version.sent_at
          ? localStamp(version.sent_at, timezone)
          : localStamp(version.received_at, timezone)}
      </span>
      <small>
        {version.status ?? "Official message"}
        {version.headline ? ` · ${version.headline}` : ""}
      </small>
    </li>
  );
}

function AlertDetailPanel({
  alert,
  loading,
  error,
  timezone,
  onShowMap,
}: {
  alert: StormAlertDetail | undefined;
  loading: boolean;
  error: string | null;
  timezone: string;
  onShowMap: () => void;
}) {
  if (loading && !alert) {
    return <p className="storm-note">Loading official alert detail…</p>;
  }
  if (error && !alert) {
    return (
      <p className="storm-warning-note" role="alert">
        {error}
      </p>
    );
  }
  if (!alert) {
    return (
      <div className="storm-alert-empty">
        <ShieldAlert size={22} aria-hidden="true" />
        <p>Select an alert to inspect its official message.</p>
      </div>
    );
  }
  const geometryLabel =
    alert.geometry_quality === "direct"
      ? "Direct provider polygon"
      : alert.geometry_quality === "zone_derived"
        ? "Official NWS zone boundaries"
        : alert.geometry_quality === "zone_partial"
          ? "Partial official NWS zone boundaries"
          : "No mapped geometry";
  const start = alert.onset_at ?? alert.effective_at;
  const finish = alert.expires_at ?? alert.ends_at;
  const activePeriod = `${start ? localStamp(start, timezone) : "Not stated"} to ${finish ? localStamp(finish, timezone) : "Not stated"}`;
  return (
    <article className="storm-alert-detail" aria-label="Selected alert">
      <header className="storm-alert-detail-head">
        <div className="storm-alert-title">
          <div className="storm-alert-eyebrow">
            {alert.issuing_office ?? "Issuing office not stated"} ·{" "}
            {alertStateLabel(alert.state)}
          </div>
          <h3>{alert.event}</h3>
          <p>{alert.headline ?? "No official headline supplied."}</p>
        </div>
        <AlertBadge alert={alert} />
      </header>
      <div className="storm-alert-actions">
        <button type="button" className="storm-text-button" onClick={onShowMap}>
          <MapPin size={13} aria-hidden="true" /> Show affected area on map
        </button>
        {alert.source_url && (
          <a
            className="storm-text-link"
            href={alert.source_url}
            target="_blank"
            rel="noreferrer"
          >
            Official NWS message <ExternalLink size={12} aria-hidden="true" />
          </a>
        )}
      </div>
      <dl className="storm-alert-facts">
        <div>
          <dt>Severity</dt>
          <dd>{alert.severity ?? "Not stated"}</dd>
        </div>
        <div>
          <dt>Urgency</dt>
          <dd>{alert.urgency ?? "Not stated"}</dd>
        </div>
        <div>
          <dt>Certainty</dt>
          <dd>{alert.certainty ?? "Not stated"}</dd>
        </div>
        <div>
          <dt>Source</dt>
          <dd>{alert.provider.toUpperCase()}</dd>
        </div>
        <div>
          <dt>Active period</dt>
          <dd>{activePeriod}</dd>
        </div>
        <div>
          <dt>Area</dt>
          <dd>{alert.area_desc ?? "No area description supplied"}</dd>
        </div>
        {alert.zones.length > 0 && (
          <div>
            <dt>Official zones</dt>
            <dd>{alert.zones.join(", ")}</dd>
          </div>
        )}
        <div>
          <dt>Geometry</dt>
          <dd>
            {geometryLabel}
            {alert.geometry_quality === "zone_partial" &&
              " — some official zone boundaries could not be resolved"}
          </dd>
        </div>
      </dl>

      <section className="storm-alert-official">
        <h4>Official description</h4>
        <p>{alert.description ?? "No description supplied by the provider."}</p>
        <h4>Official instructions</h4>
        <p>
          {alert.instruction ??
            "No instructions were supplied in the official alert message."}
        </p>
      </section>

      {alert.saved_locations.length > 0 && (
        <section className="storm-alert-subsection">
          <h4>Monitoring locations inside the mapped area</h4>
          <ul className="storm-alert-locations">
            {alert.saved_locations.map((location) => (
              <li key={location.slug}>
                <MapPin size={12} aria-hidden="true" />
                <b>{location.name}</b>
                <span>
                  {location.timezone} ·{" "}
                  {location.geometry_quality === "direct"
                    ? "direct area"
                    : location.geometry_quality === "zone_partial"
                      ? "partial zone area"
                      : "zone-derived area"}
                </span>
              </li>
            ))}
          </ul>
          {alert.geometry_quality === "zone_partial" && (
            <p className="storm-note">
              Some zone boundaries were unavailable. Treat these intersections
              as approximate area coverage, not a precise location forecast.
            </p>
          )}
        </section>
      )}

      {alert.geometry === null && (
        <p className="storm-note storm-warning-note">
          This alert has no usable geometry, so NEXUS does not draw it on the
          map or claim a location intersection.
        </p>
      )}

      <section className="storm-alert-subsection">
        <h4>
          <Radar size={13} aria-hidden="true" /> Relevant radar context
        </h4>
        {alert.radar.length ? (
          <ul className="storm-alert-radar">
            {alert.radar.map((item) => (
              <li key={`${item.provider}-${item.product}`}>
                <b>{item.title}</b>
                <span>
                  Archived frame {formatUtc(item.frame_time)} ·{" "}
                  {item.attribution}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="storm-note">
            No archived radar frame covers this alert area.
          </p>
        )}
        <button type="button" className="storm-text-button" onClick={onShowMap}>
          Open radar map at this area
        </button>
      </section>

      <section className="storm-alert-subsection">
        <h4>Stored update history</h4>
        {alert.history.length ? (
          <ul className="storm-alert-history">
            {alert.history.map((version) => (
              <HistoryRow
                key={version.id}
                version={version}
                timezone={timezone}
              />
            ))}
          </ul>
        ) : (
          <p className="storm-note">
            This is the first version stored by NEXUS. Updates will appear here.
          </p>
        )}
        {alert.references.length > 0 && (
          <>
            <h4 className="storm-alert-subhead">Official related messages</h4>
            <ul className="storm-alert-references">
              {alert.references.map((reference) => (
                <li
                  key={reference.identifier ?? reference.id ?? reference.sent}
                >
                  <span>
                    {reference.identifier ?? reference.id ?? "Reference"}
                  </span>
                  {reference.sent && <small>{reference.sent}</small>}
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <p className="storm-alert-safety">
        <AlertTriangle size={13} aria-hidden="true" /> {alert.safety_notice}
      </p>
    </article>
  );
}

export default function StormAlerts({
  timezone,
  compact = false,
  onClose,
}: {
  timezone: string;
  compact?: boolean;
  onClose: () => void;
}) {
  const query = useStormAlerts();
  const selectedAlertId = useStorm((state) => state.selectedAlertId);
  const store = useStorm.getState;
  const [filters, setFilters] = useState<AlertFilterState>(defaultAlertFilters);
  const [sort, setSort] = useState<"priority" | "issued" | "expires">(
    "priority",
  );
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  const alerts = useMemo(() => query.data?.items ?? [], [query.data]);
  const filtered = useMemo(() => {
    const result = alerts.filter((alert) =>
      matchesAlertFilters(alert, filters, now),
    );
    return [...result].sort((left, right) => {
      if (sort === "issued") {
        return (right.sent_at ?? "").localeCompare(left.sent_at ?? "");
      }
      if (sort === "expires") {
        return (left.expires_at ?? "9999").localeCompare(
          right.expires_at ?? "9999",
        );
      }
      return (
        (right.display_priority ?? 0) - (left.display_priority ?? 0) ||
        (right.sent_at ?? "").localeCompare(left.sent_at ?? "")
      );
    });
  }, [alerts, filters, now, sort]);

  useEffect(() => {
    if (!filtered.length) {
      if (selectedAlertId !== null) store().set({ selectedAlertId: null });
      return;
    }
    if (filtered.some((alert) => alert.id === selectedAlertId)) return;
    store().set({ selectedAlertId: filtered[0].id });
  }, [filtered, selectedAlertId, store]);

  const detailQuery = useStormAlertDetail(selectedAlertId);
  const counts = useMemo(() => alertCounts(alerts, now), [alerts, now]);
  const events = useMemo(
    () => [...new Set(alerts.map((alert) => alert.event))].sort(),
    [alerts],
  );
  const offices = useMemo(
    () =>
      [
        ...new Set(alerts.map((alert) => alert.issuing_office).filter(Boolean)),
      ].sort() as string[],
    [alerts],
  );
  const regions = useMemo(
    () => [...new Set(alerts.flatMap(alertRegions))].sort(),
    [alerts],
  );
  const activeCount = alerts.filter(alertIsCurrent).length;
  const feedProblem =
    query.isError || (query.data && query.data.state !== "ok");

  const updateFilter = <K extends keyof AlertFilterState>(
    key: K,
    value: AlertFilterState[K],
  ) => setFilters((current) => ({ ...current, [key]: value }));

  function showOnMap() {
    const geometry = detailQuery.data?.geometry;
    const bounds = boundsFromGeometry(geometry);
    if (detailQuery.data) {
      store().selectAlert(detailQuery.data.id, bounds);
    }
    onClose();
  }

  return (
    <div className={`storm-alert-console${compact ? " compact" : ""}`}>
      <header className="storm-alert-console-head">
        <div>
          <span className="storm-analysis-eyebrow">
            STORM · event intelligence
          </span>
          <h2>Severe weather console</h2>
          <p className="storm-note">
            Official NWS alerts · {activeCount} active or scheduled ·{" "}
            {alerts.length} stored in the selected history window
          </p>
        </div>
        <button
          type="button"
          className="icon-button"
          aria-label="Close severe weather console"
          onClick={onClose}
        >
          <X size={16} />
        </button>
      </header>

      <div className="storm-alert-summary" aria-label="Alert summary">
        <div>
          <b>{counts.activeWarnings}</b>
          <span>Active warnings</span>
        </div>
        <div>
          <b>{counts.watchesAdvisories}</b>
          <span>Watches or advisories</span>
        </div>
        <div>
          <b>{counts.recent}</b>
          <span>Issued in 24 h</span>
        </div>
        <div>
          <b>{counts.ended}</b>
          <span>Ended in 24 h</span>
        </div>
        <div>
          <b>{counts.savedIntersections}</b>
          <span>Saved-location intersections</span>
        </div>
      </div>

      {(feedProblem || query.data?.truncated) && (
        <div className="storm-alert-feed-warning" role="alert">
          <AlertTriangle size={14} aria-hidden="true" />
          {query.isError ? (
            <span>
              Alert feed unavailable. Stored alerts may be incomplete; this is
              not an all-clear.
            </span>
          ) : query.data?.state !== "ok" ? (
            <span>
              Alert feed is {query.data?.state}. Stored alerts are shown, but
              the absence of an alert is not an all-clear.
            </span>
          ) : (
            <span>
              Showing the newest {alerts.length} of {query.data?.total}. Refine
              the filters for older events.
            </span>
          )}
        </div>
      )}

      <div className="storm-alert-tabs" role="tablist" aria-label="Alert views">
        {(
          [
            ["active", "Active", activeCount],
            ["warnings", "Warnings", counts.activeWarnings],
            ["watches", "Watches & advisories", counts.watchesAdvisories],
            ["recent", "Recent", counts.recent],
            ["ended", "Ended", counts.ended],
            ["all", "All stored", alerts.length],
          ] as const
        ).map(([category, label, count]) => (
          <button
            key={category}
            type="button"
            role="tab"
            aria-selected={filters.category === category}
            onClick={() => updateFilter("category", category)}
          >
            {label} <span>{count}</span>
          </button>
        ))}
      </div>

      <div className="storm-alert-filters">
        <label className="storm-alert-search">
          <Search size={13} aria-hidden="true" />
          <input
            type="search"
            placeholder="Search headline or affected area"
            value={filters.search}
            onChange={(event) => updateFilter("search", event.target.value)}
          />
        </label>
        <select
          aria-label="Filter by region"
          value={filters.region}
          onChange={(event) => updateFilter("region", event.target.value)}
        >
          <option value="">All regions</option>
          {regions.map((region) => (
            <option key={region} value={region}>
              {region}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by event type"
          value={filters.event}
          onChange={(event) => updateFilter("event", event.target.value)}
        >
          <option value="">All event types</option>
          {events.map((event) => (
            <option key={event} value={event}>
              {event}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by severity"
          value={filters.severity}
          onChange={(event) => updateFilter("severity", event.target.value)}
        >
          <option value="">All severities</option>
          {severityOptions.map((severity) => (
            <option key={severity} value={severity}>
              {severity}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by issuing office"
          value={filters.office}
          onChange={(event) => updateFilter("office", event.target.value)}
        >
          <option value="">All issuing offices</option>
          {offices.map((office) => (
            <option key={office} value={office}>
              {office}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by status"
          value={filters.status}
          onChange={(event) => updateFilter("status", event.target.value)}
        >
          {statusOptions.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by time"
          value={filters.hours}
          onChange={(event) =>
            updateFilter("hours", Number(event.target.value))
          }
        >
          {timeOptions.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <select
          aria-label="Sort alerts"
          value={sort}
          onChange={(event) =>
            setSort(event.target.value as "priority" | "issued" | "expires")
          }
        >
          <option value="priority">Severity priority</option>
          <option value="issued">Newest issued</option>
          <option value="expires">Expiring soonest</option>
        </select>
        <label className="storm-toggle storm-alert-significant">
          <span>Severe / Extreme only</span>
          <input
            type="checkbox"
            checked={filters.significantOnly}
            onChange={(event) =>
              updateFilter("significantOnly", event.target.checked)
            }
          />
        </label>
      </div>

      <div className="storm-alert-console-body">
        <section className="storm-alert-list" aria-label="Official alerts">
          {query.isPending ? (
            <p className="storm-note">Loading stored NWS alerts…</p>
          ) : query.isError ? (
            <div className="storm-alert-empty" role="alert">
              <AlertTriangle size={20} aria-hidden="true" />
              <p>Alert feed unavailable. There is no all-clear signal.</p>
            </div>
          ) : filtered.length ? (
            <ul>
              {filtered.map((alert) => {
                const selected = alert.id === selectedAlertId;
                return (
                  <li key={alert.id}>
                    <button
                      type="button"
                      aria-pressed={selected}
                      className={selected ? "selected" : ""}
                      onClick={() => store().selectAlert(alert.id)}
                    >
                      <span className="storm-alert-list-head">
                        <AlertBadge alert={alert} />
                        <strong>{alert.event}</strong>
                        <span className={`storm-alert-state ${alert.state}`}>
                          {alertStateLabel(alert.state)}
                        </span>
                        {alertExpiresSoon(alert, now) && (
                          <span className="storm-alert-expiring">expiring</span>
                        )}
                      </span>
                      <span className="storm-alert-list-area">
                        {alert.area_desc ?? "Area not supplied"}
                      </span>
                      <span className="storm-alert-list-meta">
                        <span>
                          {alert.issuing_office ?? "Office not stated"}
                        </span>
                        <span>
                          <AlertTime
                            value={alert.expires_at ?? alert.ends_at}
                            timezone={timezone}
                            fallback="No expiry"
                          />
                        </span>
                      </span>
                      {alert.saved_locations.length > 0 && (
                        <span className="storm-alert-list-location">
                          <MapPin size={11} aria-hidden="true" />
                          {alert.saved_locations
                            .map((location) => location.name)
                            .join(", ")}
                        </span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <div className="storm-alert-empty">
              <ShieldAlert size={22} aria-hidden="true" />
              <p>No stored alerts match these filters.</p>
              <small>
                {feedProblem
                  ? "Check the feed warning above before treating this as clear."
                  : "Adjust the filters or time window to search the archive."}
              </small>
            </div>
          )}
        </section>
        <section className="storm-alert-detail-column" aria-live="polite">
          <AlertDetailPanel
            alert={detailQuery.data}
            loading={detailQuery.isPending}
            error={
              detailQuery.error
                ? "The selected alert detail could not be loaded. Stored list data may still be available."
                : null
            }
            timezone={timezone}
            onShowMap={showOnMap}
          />
        </section>
      </div>
      <footer className="storm-alert-console-foot">
        <span>
          Feed timestamps are UTC from NOAA/NWS · displayed in {timezone}
        </span>
        <span>
          {query.data?.generated_at
            ? `Updated ${formatUtc(query.data.generated_at)}`
            : "Feed status unavailable"}
        </span>
      </footer>
    </div>
  );
}
