import { useEffect, useState } from "react";
import {
  ArrowUpRight,
  CloudSun,
  Crosshair,
  Droplets,
  Eye,
  Gauge,
  MapPin,
  RefreshCw,
  Search,
  Thermometer,
  TriangleAlert,
  Wind,
} from "lucide-react";
import {
  useStormGeocode,
  type StormGeocodeItem,
  type StormIntel,
  type StormStation,
} from "./api";
import {
  ageText,
  conditionText,
  coordinate,
  directionLabel,
  distanceText,
  localStamp,
  localTime,
  observedPressure,
  precipitationText,
  pressureText,
  speedText,
  temperatureText,
  timezoneLabel,
  unitCaption,
  visibilityText,
  wallClock,
  weatherKind,
} from "./intel";
import { useStorm, type StormAnalysisTab } from "./store";
import {
  coverageContains,
  formatAge,
  formatUtc,
  frameAgeSeconds,
  medianIntervalSeconds,
  staleAfterSeconds,
  type StormCoverage,
  type StormProduct,
} from "./timeline";
import WeatherIcon from "./WeatherIcon";

function Fact({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: "warning" | "good";
}) {
  return (
    <div>
      <dt>{label}</dt>
      <dd className={tone}>{value}</dd>
    </div>
  );
}

function CurrentSections({
  intel,
  onOpenAnalysis,
  onSelectStation,
}: {
  intel: StormIntel;
  onOpenAnalysis: (tab: StormAnalysisTab) => void;
  onSelectStation: (station: StormStation) => void;
}) {
  const units = useStorm((state) => state.units);
  const { observed, modeled, daily, hourly, alerts } = intel;
  const latest = observed.latest;
  const station = observed.station;
  const pressure = observedPressure(latest);
  const cloud = latest?.cloud_layers?.length
    ? latest.cloud_layers
        .map((layer) => {
          const cover = layer.amount ?? "Layer";
          if (/^(CLR|SKC|NSC|NCD)$/i.test(cover)) return "Clear";
          if (layer.base_m == null) return cover;
          const base =
            units === "imperial"
              ? `${Math.round(layer.base_m * 3.28084)} ft`
              : `${Math.round(layer.base_m)} m`;
          return `${cover} @ ${base}`;
        })
        .join(", ")
    : "Not reported";
  const today = daily?.items[0] ?? null;
  const next = hourly?.items[0] ?? null;
  const timezone = intel.place.timezone;

  return (
    <>
      <section className="storm-current">
        <div className="storm-section-head">
          <h3>Current conditions</h3>
          <span className="storm-note">{unitCaption(units)}</span>
        </div>

        <article className="storm-condition-card measured">
          <header>
            <div>
              <span className="storm-source-chip measured">Measured</span>
              <h4>
                {station
                  ? `${station.station_identifier} · ${station.name}`
                  : "No nearby measured station"}
              </h4>
            </div>
            {latest && (
              <span className="storm-note">
                {localStamp(latest.observed_at, timezone)}
                <br />
                {ageText(observed.station?.observation_age_seconds)}
              </span>
            )}
          </header>
          {latest ? (
            <>
              <div className="storm-current-hero">
                <b>{temperatureText(latest.temperature_c, units)}</b>
                <div>
                  <strong>
                    {latest.text_description ?? "No condition text reported"}
                  </strong>
                  <span>
                    {station?.provider ? `${station.provider} · ` : ""}
                    {station?.distance_km != null
                      ? `${distanceText(station.distance_km, units)} from point`
                      : "Distance unavailable"}
                    {observed.stale ? " · stale reading" : ""}
                    {observed.incomplete ? " · incomplete reading" : ""}
                  </span>
                </div>
                <WeatherIcon
                  kind={weatherKind(null, latest.text_description)}
                  size={30}
                  className="storm-weather-icon"
                />
              </div>
              <dl className="storm-facts two">
                <Fact
                  label="Apparent"
                  value={
                    latest.wind_chill_c != null
                      ? `${temperatureText(latest.wind_chill_c, units)} wind chill`
                      : latest.heat_index_c != null
                        ? `${temperatureText(latest.heat_index_c, units)} heat index`
                        : "Not reported"
                  }
                />
                <Fact
                  label="Humidity"
                  value={
                    latest.relative_humidity_pct == null
                      ? "—"
                      : `${Math.round(latest.relative_humidity_pct)}%`
                  }
                />
                <Fact
                  label="Dew point"
                  value={temperatureText(latest.dewpoint_c, units)}
                />
                <Fact
                  label="Wind"
                  value={`${directionLabel(latest.wind_direction_deg)} ${speedText(latest.wind_speed_kmh, units)}`}
                />
                <Fact
                  label="Gusts"
                  value={speedText(latest.wind_gust_kmh, units)}
                />
                <Fact
                  label="Pressure"
                  value={
                    pressure.value == null
                      ? "—"
                      : `${pressureText(pressure.value, units, units === "imperial" ? 2 : 0)} ${pressure.type === "station" ? "station" : "MSL"}`
                  }
                />
                <Fact
                  label="Visibility"
                  value={visibilityText(latest.visibility_m, units)}
                />
                <Fact label="Cloud" value={cloud} />
                <Fact
                  label="Precipitation"
                  value="Not reported by this station feed"
                />
              </dl>
            </>
          ) : (
            <p className="storm-note">
              This station has no stored observation. No measured values are
              substituted.
            </p>
          )}
          {observed.note && (
            <p className="storm-note storm-warning-note">{observed.note}</p>
          )}
        </article>

        <article className="storm-condition-card modeled">
          <header>
            <div>
              <span className="storm-source-chip modeled">Modeled</span>
              <h4>
                {modeled
                  ? "Open-Meteo current hour"
                  : "No modeled current hour"}
              </h4>
            </div>
            {modeled && (
              <span className="storm-note">
                {localStamp(modeled.valid_at, timezone)}
                <br />
                model output, not measured
              </span>
            )}
          </header>
          {modeled ? (
            <>
              <div className="storm-current-hero">
                <b>{temperatureText(modeled.value.temperature_c, units)}</b>
                <div>
                  <strong>{conditionText(modeled.value)}</strong>
                  <span>
                    Apparent{" "}
                    {temperatureText(
                      modeled.value.apparent_temperature_c,
                      units,
                    )}
                    {modeled.value.cloud_cover_pct != null
                      ? ` · ${Math.round(modeled.value.cloud_cover_pct)}% cloud`
                      : ""}
                  </span>
                </div>
                <WeatherIcon
                  kind={weatherKind(modeled.value.weather_code)}
                  size={30}
                  className="storm-weather-icon"
                />
              </div>
              <dl className="storm-facts two">
                <Fact
                  label="Apparent"
                  value={temperatureText(
                    modeled.value.apparent_temperature_c,
                    units,
                  )}
                />
                <Fact
                  label="Humidity"
                  value={
                    modeled.value.relative_humidity_pct == null
                      ? "—"
                      : `${Math.round(modeled.value.relative_humidity_pct)}%`
                  }
                />
                <Fact
                  label="Dew point"
                  value={temperatureText(modeled.value.dewpoint_c, units)}
                />
                <Fact
                  label="Wind"
                  value={`${directionLabel(modeled.value.wind_direction_deg)} ${speedText(modeled.value.wind_speed_kmh, units)}`}
                />
                <Fact
                  label="Gusts"
                  value={speedText(modeled.value.wind_gust_kmh, units)}
                />
                <Fact
                  label="Pressure"
                  value={`${pressureText(modeled.value.pressure_msl_hpa, units)} MSL`}
                />
                <Fact
                  label="Visibility"
                  value={visibilityText(modeled.value.visibility_m, units)}
                />
                <Fact
                  label="Precipitation"
                  value={`${precipitationText(modeled.value.precipitation_mm, units)} · ${
                    modeled.value.precipitation_probability_pct == null
                      ? "—"
                      : `${Math.round(modeled.value.precipitation_probability_pct)}%`
                  }`}
                />
              </dl>
            </>
          ) : (
            <p className="storm-note">
              No modeled current hour is available. Nothing is inferred from the
              nearest forecast value.
            </p>
          )}
        </article>
      </section>

      <section className="storm-outlook-summary">
        <div className="storm-section-head">
          <h3>Forecast summary</h3>
          <button
            type="button"
            className="storm-link-button"
            onClick={() => onOpenAnalysis("hourly")}
          >
            Hourly <ArrowUpRight size={12} />
          </button>
        </div>
        {next ? (
          <div className="storm-outlook-row">
            <WeatherIcon
              kind={weatherKind(next.weather_code, next.short_forecast)}
              size={24}
              className="storm-weather-icon"
            />
            <div>
              <b>{conditionText(next)}</b>
              <span>
                {localTime(next.valid_at, timezone)} ·{" "}
                {temperatureText(next.temperature_c, units)} ·{" "}
                {next.precipitation_probability_pct == null
                  ? "—"
                  : `${Math.round(next.precipitation_probability_pct)}% precip`}
              </span>
            </div>
            {today && (
              <span className="storm-day-range">
                H {temperatureText(today.temperature_max_c, units)}
                <br />L {temperatureText(today.temperature_min_c, units)}
              </span>
            )}
          </div>
        ) : (
          <p className="storm-note">
            No stored hourly forecast for this point.
          </p>
        )}
        {daily?.items[0]?.sunrise_local && (
          <p className="storm-note">
            Sunrise {wallClock(daily.items[0].sunrise_local)} · Sunset{" "}
            {wallClock(daily.items[0].sunset_local)} ·{" "}
            {timezoneLabel(timezone, intel.place.timezone_label)}
          </p>
        )}
      </section>

      <section>
        <div className="storm-section-head">
          <h3>
            <TriangleAlert size={14} aria-hidden="true" /> Active alerts
          </h3>
          <span className="storm-note">{alerts.length} matched</span>
        </div>
        {alerts.length ? (
          <ul className="storm-alerts">
            {alerts.slice(0, 4).map((alert) => (
              <li key={alert.id}>
                <div>
                  <b>{alert.event}</b>
                  <span>
                    {alert.severity ?? "Severity not stated"}
                    {alert.expires_at
                      ? ` · until ${localTime(alert.expires_at, timezone)}`
                      : ""}
                  </span>
                </div>
                <small>
                  {alert.headline ?? alert.area_desc ?? "No headline"}
                </small>
              </li>
            ))}
          </ul>
        ) : (
          <p className="storm-note">
            No active stored NWS alert intersects this point. Coverage is
            limited to configured U.S. areas.
          </p>
        )}
      </section>

      <section>
        <div className="storm-section-head">
          <h3>
            <MapPin size={14} aria-hidden="true" /> Nearby stations
          </h3>
          <span className="storm-note">
            {intel.nearby.length
              ? `within ${distanceText(intel.nearby.at(-1)?.distance_km, units)}`
              : "none within 100 km"}
          </span>
        </div>
        {intel.nearby.length ? (
          <ul className="storm-station-list">
            {intel.nearby.map((item) => (
              <li key={item.id}>
                <button type="button" onClick={() => onSelectStation(item)}>
                  <span>
                    <b>{item.station_identifier}</b> {item.name}
                  </span>
                  <span>
                    {temperatureText(
                      item.latest_observation?.temperature_c,
                      units,
                    )}
                    {item.stale ? " · stale" : ""}
                    {item.incomplete ? " · incomplete" : ""}
                  </span>
                  <small>
                    {distanceText(item.distance_km, units)} ·{" "}
                    {ageText(item.observation_age_seconds)}
                  </small>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="storm-note">No stored station is within 100 km.</p>
        )}
      </section>

      <details className="storm-data-notes">
        <summary>Data notes and freshness</summary>
        <ul>
          {intel.hourly && (
            <li>
              Hourly: {intel.hourly.provider} {intel.hourly.model ?? ""} ·{" "}
              {ageText(intel.hourly.age_seconds)}.
            </li>
          )}
          {intel.daily && (
            <li>
              Daily: {intel.daily.provider} · {ageText(intel.daily.age_seconds)}
              .
            </li>
          )}
          {intel.caveats.map((caveat) => (
            <li key={caveat}>{caveat}</li>
          ))}
          {intel.issues.map((issue) => (
            <li key={`${issue.provider}-${issue.product}`}>
              {issue.provider} {issue.product}: {issue.code}.
            </li>
          ))}
        </ul>
      </details>
    </>
  );
}

export default function StormInspector({
  coverage,
  product,
  intel,
  loading,
  error,
  stale = false,
  retrying = false,
  onRetry,
  onChoosePlace,
  onSelectStation,
  onOpenAnalysis,
}: {
  coverage: StormCoverage | null;
  product: StormProduct | undefined;
  intel: StormIntel | null;
  loading: boolean;
  error: string | null;
  stale?: boolean;
  retrying?: boolean;
  onRetry?: () => void;
  onChoosePlace: (item: StormGeocodeItem) => void;
  onSelectStation: (station: StormStation) => void;
  onOpenAnalysis: (tab: StormAnalysisTab) => void;
}) {
  const selected = useStorm((state) => state.selected);
  const frames = useStorm((state) => state.frames);
  const index = useStorm((state) => state.frameIndex);
  const renderedFrame = useStorm((state) => state.renderedFrame);
  const units = useStorm((state) => state.units);
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(query.trim()), 350);
    return () => clearTimeout(timer);
  }, [query]);
  const geocode = useStormGeocode(debounced);

  const frame = frames[index];
  const median = medianIntervalSeconds(frames);
  const frameStale = frame
    ? frameAgeSeconds(frame) > staleAfterSeconds(median)
    : false;
  const inside =
    selected != null
      ? coverageContains(coverage, selected.longitude, selected.latitude)
      : false;

  return (
    <div className="storm-inspector-body">
      <form
        className="storm-search"
        onSubmit={(event) => event.preventDefault()}
      >
        <label>
          <Search size={14} aria-hidden="true" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search city or place"
            aria-label="Search for a location"
            autoComplete="off"
          />
        </label>
        {query.trim().length >= 2 && (
          <div
            className="storm-search-results"
            role="listbox"
            aria-label="Location results"
          >
            {geocode.isFetching && <p className="storm-note">Searching…</p>}
            {geocode.isError && (
              <p className="storm-note storm-warning-note">
                Place search is unavailable. Map clicks still work.
              </p>
            )}
            {geocode.data?.items.map((item) => (
              <button
                key={`${item.id}-${item.latitude}-${item.longitude}`}
                type="button"
                role="option"
                aria-selected={false}
                onClick={() => {
                  onChoosePlace(item);
                  setQuery("");
                  setDebounced("");
                }}
              >
                <span>{item.name}</span>
                <small>
                  {[item.admin1, item.country].filter(Boolean).join(", ")} ·{" "}
                  {item.latitude.toFixed(2)}, {item.longitude.toFixed(2)}
                </small>
              </button>
            ))}
            {geocode.data &&
              !geocode.data.items.length &&
              !geocode.isFetching && (
                <p className="storm-note">No matching places.</p>
              )}
          </div>
        )}
      </form>

      {loading && <p className="storm-note">Loading location intelligence…</p>}
      {error && (
        <div className="storm-note storm-warning-note" role="alert">
          <p>{error}</p>
          {stale && (
            <p>
              Showing the last successful snapshot for this selection. Its
              timestamp below still reflects the stored observation or model
              valid time.
            </p>
          )}
          {onRetry && (
            <button
              type="button"
              className="storm-link-button"
              onClick={onRetry}
              disabled={retrying}
            >
              {retrying ? "Retrying…" : "Retry weather data"}
            </button>
          )}
        </div>
      )}

      {intel && (
        <>
          <section>
            <h2 className="sheet-heading">Location intelligence</h2>
            <div className="storm-place-head">
              <div>
                <h3>{intel.place.name}</h3>
                <p className="storm-note">
                  {coordinate(intel.place.latitude, "N", "S")} ·{" "}
                  {coordinate(intel.place.longitude, "E", "W")} ·{" "}
                  {timezoneLabel(
                    intel.place.timezone,
                    intel.place.timezone_label,
                  )}
                </p>
              </div>
              <span className={`storm-chip ${intel.state}`}>{intel.state}</span>
            </div>
            <div className="storm-place-actions">
              <button
                type="button"
                className="storm-link-button"
                onClick={() => onOpenAnalysis("hourly")}
              >
                <CloudSun size={13} aria-hidden="true" /> Forecast &amp; charts
              </button>
              <button
                type="button"
                className="storm-link-button"
                onClick={() => onOpenAnalysis("saved")}
              >
                <MapPin size={13} aria-hidden="true" /> Save location
              </button>
              {onRetry && (
                <button
                  type="button"
                  className="storm-link-button"
                  aria-label="Refresh location intelligence"
                  onClick={onRetry}
                  disabled={retrying}
                >
                  <RefreshCw size={13} aria-hidden="true" />
                  {retrying ? "Refreshing…" : "Refresh data"}
                </button>
              )}
            </div>
            {intel.place.kind === "location" && intel.place.slug && (
              <p className="storm-note">
                Stored monitoring location · worker-refreshed forecast
              </p>
            )}
            <p className={`storm-note${inside ? "" : " storm-warning-note"}`}>
              <Crosshair size={12} aria-hidden="true" />
              {inside
                ? "Inside published coverage for the selected radar product."
                : "Outside published coverage. No radar returns here are not evidence of clear skies."}
            </p>
          </section>
          <CurrentSections
            intel={intel}
            onOpenAnalysis={onOpenAnalysis}
            onSelectStation={onSelectStation}
          />
        </>
      )}

      {!loading && !error && !intel && (
        <>
          <section>
            <h2 className="sheet-heading">Context inspector</h2>
            <p className="storm-note">
              Click anywhere on the map, search for a place, choose a saved
              location or select a station. Measured observations and modeled
              forecasts stay separate in this panel.
            </p>
            <p className="storm-note">
              Visible units: {unitCaption(units)}. Change them in the analysis
              header.
            </p>
          </section>
          <section>
            <h3>
              <Thermometer size={14} aria-hidden="true" /> Playback
            </h3>
            <dl className="storm-facts">
              <div>
                <dt>Stored frames</dt>
                <dd>{frames.length}</dd>
              </div>
              <div>
                <dt>Cadence</dt>
                <dd>
                  {median
                    ? `${Math.round(median / 60)} min (provider)`
                    : "Unknown"}
                </dd>
              </div>
              <div>
                <dt>Rendered</dt>
                <dd>
                  {renderedFrame ? formatUtc(renderedFrame) : "No imagery"}
                </dd>
              </div>
              <div>
                <dt>Selected frame</dt>
                <dd className={frameStale ? "warning" : ""}>
                  {frame
                    ? `${formatUtc(frame.frame_time)} · ${formatAge(frameAgeSeconds(frame))}${frameStale ? " · stale" : ""}`
                    : "Unavailable"}
                </dd>
              </div>
            </dl>
            <p className="storm-note">
              {product?.title ?? "Radar"} · provider frame timestamps only.
            </p>
          </section>
          <section>
            <h3>
              <Wind size={14} aria-hidden="true" /> Weather layers
            </h3>
            <p className="storm-note">
              <Droplets size={12} aria-hidden="true" /> Forecast and observation
              data load from stored STORM routes.{" "}
              <Eye size={12} aria-hidden="true" />{" "}
              <Gauge size={12} aria-hidden="true" /> Radar imagery loads from
              the local tile proxy.
            </p>
          </section>
        </>
      )}
    </div>
  );
}
