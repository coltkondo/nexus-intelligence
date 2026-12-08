import { useState } from "react";
import {
  CalendarDays,
  ChartNoAxesCombined,
  Clock3,
  ListOrdered,
  Map,
  RefreshCw,
  X,
} from "lucide-react";
import type { StormIntel, StormLocation } from "./api";
import StormCharts from "./StormCharts";
import WeatherIcon from "./WeatherIcon";
import SavedLocations from "./SavedLocations";
import RegionAnalysis from "./RegionAnalysis";
import {
  ageText,
  conditionText,
  dayHeading,
  localDateKey,
  localDay,
  localTime,
  precipitationText,
  speedText,
  temperatureText,
  timezoneLabel,
  unitCaption,
  wallClock,
  weatherKind,
  type StormUnits,
} from "./intel";
import { useStorm, type StormAnalysisTab } from "./store";
import { useNow } from "./useNow";

const tabs: { id: StormAnalysisTab; label: string; icon: typeof Clock3 }[] = [
  { id: "hourly", label: "Hourly", icon: Clock3 },
  { id: "daily", label: "7 days", icon: CalendarDays },
  { id: "charts", label: "Charts", icon: ChartNoAxesCombined },
  { id: "saved", label: "Saved", icon: ListOrdered },
  { id: "region", label: "Region", icon: Map },
];

export default function StormAnalysis({
  intel,
  loading,
  error,
  stale = false,
  retrying = false,
  onRetry,
  locations,
  onSelectLocation,
  onClose,
  compact = false,
  bbox = null,
}: {
  intel: StormIntel | null;
  loading: boolean;
  error: string | null;
  stale?: boolean;
  retrying?: boolean;
  onRetry?: () => void;
  locations: StormLocation[];
  onSelectLocation: (location: StormLocation) => void;
  onClose: () => void;
  compact?: boolean;
  bbox?: [number, number, number, number] | null;
}) {
  const tab = useStorm((state) => state.analysis) ?? "hourly";
  const units = useStorm((state) => state.units);
  const [range, setRange] = useState<24 | 48>(48);
  const set = useStorm.getState;
  const now = useNow();
  const hourly = intel?.hourly?.items ?? [];
  const daily = intel?.daily?.items ?? [];
  const firstHour = hourly.findIndex(
    (item) => Date.parse(item.valid_at) >= now - 30 * 60_000,
  );
  const startIndex = firstHour < 0 ? 0 : firstHour;
  const hours = hourly.slice(startIndex, startIndex + range);
  const todayKey = localDateKey(
    new Date(now).toISOString(),
    intel?.place.timezone ?? "UTC",
  );
  const days = intel
    ? daily
        .filter(
          (item) =>
            localDateKey(item.valid_at, intel.place.timezone) >= todayKey,
        )
        .slice(0, 7)
    : [];
  const sun = days[0] ?? daily[0];

  return (
    <section
      className={`storm-analysis${compact ? " compact" : ""}`}
      aria-label="Storm forecast and analysis"
    >
      <header className="storm-analysis-head">
        <div>
          <span className="storm-analysis-eyebrow">
            Forecast &amp; analysis
          </span>
          <h2>
            {tab === "region"
              ? "Regional analytics"
              : (intel?.place.name ?? "No location selected")}
          </h2>
          {tab === "region" && (
            <p className="storm-note">
              Stored station statistics for the current map viewport.
            </p>
          )}
          {intel && (
            <p className="storm-note">
              {intel.place.timezone &&
                timezoneLabel(intel.place.timezone, intel.place.timezone_label)}
              {" · "}
              {intel.hourly?.provider === "nws"
                ? "NWS stored forecast"
                : "Open-Meteo modeled forecast"}
              {intel.hourly?.age_seconds != null
                ? ` · refreshed ${ageText(intel.hourly.age_seconds)}`
                : ""}
              {" · "}
              {unitCaption(units)}
            </p>
          )}
        </div>
        <div className="storm-analysis-actions">
          <div
            className="storm-segmented"
            role="group"
            aria-label="Temperature units"
          >
            {(["metric", "imperial"] as StormUnits[]).map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={units === value}
                onClick={() => set().set({ units: value })}
              >
                {value === "metric" ? "°C" : "°F"}
              </button>
            ))}
          </div>
          <button
            type="button"
            className="icon-button"
            aria-label="Close forecast and analysis"
            title="Close analysis"
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </div>
      </header>

      <div
        className="storm-analysis-tabs"
        role="tablist"
        aria-label="Analysis views"
      >
        {tabs.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => set().set({ analysis: id })}
          >
            <Icon size={14} aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>

      <div className="storm-analysis-body">
        {tab !== "region" && loading && (
          <p className="storm-note">
            Loading stored forecast and nearby stations…
          </p>
        )}
        {tab !== "region" && error && (
          <div className="storm-note storm-warning-note" role="alert">
            <p>{error}</p>
            {stale && (
              <p>
                Showing the last successful snapshot for this selection; the
                forecast and observation timestamps were not rewritten.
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
        {!loading && tab === "saved" && (
          <SavedLocations
            intel={intel}
            locations={locations}
            onSelectLocation={onSelectLocation}
          />
        )}
        {!loading && tab !== "saved" && tab !== "region" && !intel && (
          <p className="storm-note">
            Select a location on the map, search for a place, or choose a saved
            location to load its forecast.
          </p>
        )}
        {tab === "region" && <RegionAnalysis bbox={bbox} />}
        {intel && tab === "hourly" && (
          <>
            <div className="storm-analysis-subhead">
              <div
                className="storm-segmented"
                role="group"
                aria-label="Forecast range"
              >
                {[24, 48].map((value) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={range === value}
                    onClick={() => setRange(value as 24 | 48)}
                  >
                    Next {value} h
                  </button>
                ))}
              </div>
              <span className="storm-note">
                Provider timestamps · {intel.place.timezone}
              </span>
            </div>
            {!hours.length ? (
              <p className="storm-note">
                No stored hourly forecast for this location.
              </p>
            ) : (
              <ol className="storm-hourly" aria-label="Hourly forecast">
                {hours.map((item) => {
                  const kind = weatherKind(
                    item.weather_code,
                    item.short_forecast,
                  );
                  return (
                    <li key={item.valid_at}>
                      <span className="storm-hourly-time">
                        {localTime(item.valid_at, intel.place.timezone)}
                      </span>
                      <span className="storm-hourly-day">
                        {
                          localDay(item.valid_at, intel.place.timezone).split(
                            ",",
                          )[0]
                        }
                      </span>
                      <WeatherIcon
                        kind={kind}
                        night={false}
                        size={22}
                        className={`storm-weather-icon ${kind}`}
                      />
                      <b>{temperatureText(item.temperature_c, units)}</b>
                      <span
                        className="storm-hourly-precip"
                        title="Precipitation probability and expected amount"
                      >
                        {item.precipitation_probability_pct == null
                          ? "—"
                          : `${Math.round(item.precipitation_probability_pct)}%`}
                        {" · "}
                        {precipitationText(item.precipitation_mm, units)}
                      </span>
                      <span className="storm-hourly-wind">
                        {speedText(item.wind_speed_kmh, units)}
                      </span>
                      <small className="storm-hourly-gust">
                        Gust {speedText(item.wind_gust_kmh, units)}
                      </small>
                      <small>{conditionText(item)}</small>
                    </li>
                  );
                })}
              </ol>
            )}
          </>
        )}
        {intel && tab === "daily" && (
          <>
            <div className="storm-analysis-subhead">
              <span className="storm-note">
                Daily values{" "}
                {intel.daily?.provider === "nws"
                  ? "from NWS"
                  : "from Open-Meteo"}
                {intel.daily?.age_seconds != null
                  ? ` · ${ageText(intel.daily.age_seconds)}`
                  : ""}
              </span>
              <span className="storm-note">
                Sunrise {wallClock(sun?.sunrise_local)} · Sunset{" "}
                {wallClock(sun?.sunset_local)}
              </span>
            </div>
            {!days.length ? (
              <p className="storm-note">
                No stored daily forecast for this location.
              </p>
            ) : (
              <div
                className="storm-daily"
                role="table"
                aria-label="Seven day forecast"
              >
                {days.map((item) => {
                  const heading = dayHeading(
                    item.valid_at,
                    intel.place.timezone,
                  );
                  const kind = weatherKind(
                    item.weather_code,
                    item.short_forecast,
                  );
                  return (
                    <div
                      key={item.valid_at}
                      className={`storm-day${heading.today ? " today" : ""}`}
                      role="row"
                    >
                      <div className="storm-day-name" role="cell">
                        <b>{heading.weekday}</b>
                        <span>{heading.label}</span>
                      </div>
                      <div className="storm-day-condition" role="cell">
                        <WeatherIcon
                          kind={kind}
                          size={20}
                          className={`storm-weather-icon ${kind}`}
                        />
                        <span>{conditionText(item)}</span>
                      </div>
                      <div className="storm-day-temps" role="cell">
                        <b title="Daily high">
                          H {temperatureText(item.temperature_max_c, units)}
                        </b>
                        <span title="Daily low">
                          L {temperatureText(item.temperature_min_c, units)}
                        </span>
                      </div>
                      <div className="storm-day-precip" role="cell">
                        <span>
                          {item.precipitation_probability_pct == null
                            ? "—"
                            : `${Math.round(item.precipitation_probability_pct)}%`}
                        </span>
                        <small>
                          {precipitationText(item.precipitation_mm, units)}
                        </small>
                      </div>
                      <div className="storm-day-wind" role="cell">
                        <span>{speedText(item.wind_speed_kmh, units)}</span>
                        <small>
                          Gust {speedText(item.wind_gust_kmh, units)}
                        </small>
                      </div>
                      <div className="storm-day-sun" role="cell">
                        <span>↑ {wallClock(item.sunrise_local)}</span>
                        <small>↓ {wallClock(item.sunset_local)}</small>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )}
        {intel && tab === "charts" && (
          <StormCharts intel={intel} units={units} />
        )}
      </div>

      <footer className="storm-analysis-foot">
        <span>
          Data:{" "}
          {intel?.sources.map((source) => source.name).join(" · ") ??
            "No source loaded"}
        </span>
        <button
          type="button"
          className="storm-link-button"
          onClick={() => set().set({ analysis: "saved" })}
        >
          <RefreshCw size={12} aria-hidden="true" /> Saved monitoring
        </button>
      </footer>
    </section>
  );
}
