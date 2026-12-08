import { useState } from "react";
import {
  AlertTriangle,
  Cloud,
  CloudLightning,
  CloudSun,
  ExternalLink,
  Gauge,
  Info,
  MapPin,
  Radio,
  Route,
} from "lucide-react";
import { AirportWeatherPanel } from "../storm/AviationContext";
import {
  altimeterText,
  categoryColor,
  categoryLabel,
  ceilingText,
  cloudText,
  externalLinks,
  formatAge,
  freshnessLabel,
  localDateTime,
  statusTone,
  temperatureText,
  useAirportDetail,
  useAirportWeatherHistory,
  useAviationSources,
  utcDateTime,
  visibilityText,
  windText,
  type AirportWeather,
  type WeatherHistory,
} from "./airportData";
import ForecastTimeline from "./ForecastTimeline";
import RunwayPanel from "./RunwayPanel";
import AirportTraffic from "./AirportTraffic";

type Tab =
  | "overview"
  | "weather"
  | "forecast"
  | "runways"
  | "traffic"
  | "storm"
  | "sources";
const tabs: { id: Tab; label: string; icon: typeof MapPin }[] = [
  { id: "overview", label: "Overview", icon: MapPin },
  { id: "weather", label: "Weather", icon: CloudSun },
  { id: "forecast", label: "Forecast", icon: Cloud },
  { id: "runways", label: "Runways", icon: Route },
  { id: "traffic", label: "Traffic", icon: Radio },
  { id: "storm", label: "STORM", icon: CloudLightning },
  { id: "sources", label: "Sources", icon: Info },
];

function Category({ category }: { category: string | null }) {
  return (
    <span
      className="airport-category"
      style={{
        color: categoryColor(category),
        borderColor: categoryColor(category),
        background: categoryColor(category) + "18",
      }}
    >
      {categoryLabel(category)}
    </span>
  );
}

function Field({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

function WeatherSummary({ weather }: { weather: AirportWeather }) {
  return (
    <dl className="airport-fields">
      <Field
        label="Report"
        value={weather.report_type + (weather.is_correction ? " COR" : "")}
      />
      <Field label="Observed" value={utcDateTime(weather.observation_time)} />
      <Field label="Report time" value={utcDateTime(weather.report_time)} />
      <Field label="Collected" value={utcDateTime(weather.collected_at)} />
      <Field
        label="Age"
        value={
          formatAge(weather.age_seconds) +
          " · " +
          freshnessLabel(weather.freshness)
        }
      />
      <Field
        label="Flight category"
        value={
          <span>
            <Category category={weather.flight_category} />{" "}
            <small>{weather.flight_category_source ?? "insufficient"}</small>
          </span>
        }
      />
      <Field
        label="Wind"
        value={windText(
          weather.wind_direction_deg,
          weather.wind_speed_kt,
          weather.wind_gust_kt,
          0 === weather.wind_speed_kt,
          weather.wind_variable_from_deg != null &&
            weather.wind_variable_to_deg != null,
        )}
      />
      <Field
        label="Variable wind"
        value={
          weather.wind_variable_from_deg != null &&
          weather.wind_variable_to_deg != null
            ? weather.wind_variable_from_deg +
              "°–" +
              weather.wind_variable_to_deg +
              "°"
            : "Not reported"
        }
      />
      <Field
        label="Visibility"
        value={visibilityText(
          weather.visibility_sm,
          weather.visibility_qualifier,
        )}
      />
      <Field
        label="Temperature"
        value={temperatureText(weather.temperature_c, weather.temperature_f)}
      />
      <Field
        label="Dew point"
        value={temperatureText(weather.dewpoint_c, weather.dewpoint_f)}
      />
      <Field
        label="Altimeter"
        value={altimeterText(weather.altimeter_inhg, weather.altimeter_hpa)}
      />
      <Field
        label="Sea-level pressure"
        value={
          weather.sea_level_pressure_hpa == null
            ? "Unavailable"
            : weather.sea_level_pressure_hpa.toFixed(1) + " hPa"
        }
      />
      <Field
        label="Ceiling"
        value={ceilingText(
          weather.ceiling_ft_agl,
          weather.ceiling_basis,
          weather.vertical_visibility_ft,
        )}
      />
      <Field
        label="Ceiling basis"
        value={weather.ceiling_basis.replaceAll("_", " ")}
      />
      <Field
        label="Cloud layers"
        value={
          weather.cloud_layers.length
            ? weather.cloud_layers.map(cloudText).join(" · ")
            : "No layers reported"
        }
      />
      <Field
        label="Present weather"
        value={weather.weather_phenomena || "Not reported"}
      />
      <Field
        label="Category derivation"
        value={
          weather.flight_category_source === "provider"
            ? "Provider-reported category"
            : weather.flight_category_source === "derived"
              ? "Locally derived from ceiling and visibility"
              : "Insufficient measurements"
        }
      />
    </dl>
  );
}

function WeatherChart({ history }: { history: WeatherHistory }) {
  const points = history.points;
  if (points.length === 0)
    return (
      <p>
        No stored observations in the last {history.hours} h. A retry will keep
        the last valid observation rather than overwrite it with an empty
        response.
      </p>
    );
  const width = 420;
  const height = 120;
  const values = points
    .flatMap((point) => [point.temperature_c, point.wind_speed_kt])
    .filter((value): value is number => value != null);
  const low = Math.min(...values, 0);
  const high = Math.max(...values, 10);
  const times = points.map((point) => Date.parse(point.observation_time));
  const start = Math.min(...times);
  const end = Math.max(...times);
  const x = (value: number) =>
    6 + ((value - start) / Math.max(1, end - start)) * (width - 12);
  const y = (value: number) =>
    height - 16 - ((value - low) / Math.max(1, high - low)) * (height - 26);
  const line = (key: "temperature_c" | "wind_speed_kt") =>
    points
      .filter((point) => point[key] != null)
      .map(
        (point, index) =>
          (index ? "L" : "M") +
          x(Date.parse(point.observation_time)).toFixed(1) +
          " " +
          y(point[key]!).toFixed(1),
      )
      .join(" ");
  return (
    <>
      <svg
        className="airport-chart"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={
          "Weather history for " +
          history.icao +
          ", " +
          points.length +
          " observations, low " +
          low.toFixed(1) +
          " high " +
          high.toFixed(1)
        }
      >
        <line
          x1="6"
          y1={height - 16}
          x2={width - 6}
          y2={height - 16}
          stroke="#466073"
        />
        {points.map((point) => (
          <rect
            key={point.observation_time}
            x={x(Date.parse(point.observation_time)) - 2}
            y={6}
            width="4"
            height={height - 22}
            fill={categoryColor(point.flight_category)}
            opacity="0.12"
          />
        ))}
        <path
          d={line("temperature_c")}
          fill="none"
          stroke="#83d7e4"
          strokeWidth="2"
        />
        <path
          d={line("wind_speed_kt")}
          fill="none"
          stroke="#f4bd72"
          strokeWidth="1.6"
        />
      </svg>
      <p className="history-legend">
        <span className="history-key" style={{ color: "#83d7e4" }}>
          Temperature °C
        </span>
        <span className="history-key" style={{ color: "#f4bd72" }}>
          Sustained wind kt
        </span>
        <span>
          {points.length} observations · {history.hours} h
        </span>
        <span>Category bands behind the series</span>
      </p>
      <p>
        {utcDateTime(points[0].observation_time)} –{" "}
        {utcDateTime(points.at(-1)!.observation_time)} UTC
        {history.truncated ? " · newest observations only" : ""}
      </p>
    </>
  );
}

function Overview({
  icao,
  airport,
}: {
  icao: string;
  airport: ReturnType<typeof useAirportDetail>["data"];
}) {
  if (!airport) return null;
  const weather = airport.weather;
  return (
    <div className="airport-panel">
      <h3>Airport reference</h3>
      <dl className="airport-fields">
        <Field
          label="ICAO / IATA"
          value={icao + " / " + (airport.iata ?? "—")}
        />
        <Field label="Name" value={airport.name} />
        <Field label="Type" value={airport.airport_type.replaceAll("_", " ")} />
        <Field
          label="Municipality"
          value={airport.municipality ?? "Unavailable"}
        />
        <Field
          label="Region / country"
          value={(airport.iso_region ?? "—") + " · " + airport.country}
        />
        <Field
          label="Elevation"
          value={
            airport.elevation_m == null
              ? "Unavailable"
              : airport.elevation_m.toFixed(1) + " m MSL"
          }
        />
        <Field
          label="Coordinates"
          value={
            airport.latitude.toFixed(4) + ", " + airport.longitude.toFixed(4)
          }
        />
        <Field label="Time zone" value={airport.timezone ?? "Unavailable"} />
        <Field
          label="Local time"
          value={
            localDateTime(new Date().toISOString(), airport.timezone) ??
            "Unavailable"
          }
        />
        <Field
          label="Scheduled service"
          value={airport.scheduled_service ? "Yes" : "No"}
        />
        <Field
          label="Published runways"
          value={
            airport.runway_count +
            " (" +
            airport.runways_with_geometry +
            " with geometry)"
          }
        />
        <Field label="Reference dataset" value={airport.dataset_version} />
        <Field
          label="Reference retrieved"
          value={utcDateTime(airport.retrieved_at)}
        />
      </dl>
      {weather ? (
        <>
          <h3>Current conditions</h3>
          <WeatherSummary weather={weather} />
        </>
      ) : (
        <p className="airport-empty">
          No stored METAR for this airport yet. Collection runs in the
          background worker; this page never calls the provider.
        </p>
      )}
      <h3>External references</h3>
      <ul className="airport-links">
        {externalLinks(airport).map((link) => (
          <li key={link.href}>
            <a href={link.href} target="_blank" rel="noreferrer noopener">
              <ExternalLink size={13} aria-hidden="true" /> {link.label}
            </a>
            <small>{link.note}</small>
          </li>
        ))}
      </ul>
      <p className="airport-footnote">
        LiveATC audio is not embedded, proxied or recorded. Feed availability is
        not verified by NEXUS.
      </p>
      <h3>Source health</h3>
      <dl className="airport-fields">
        <Field
          label="METAR provider"
          value={
            <span
              className={
                "source-state " + statusTone(airport.weather_provider.state)
              }
            >
              {airport.weather_provider.state}
            </span>
          }
        />
        <Field
          label="Last successful collection"
          value={utcDateTime(airport.weather_provider.last_success_at)}
        />
        <Field
          label="Last valid observation"
          value={utcDateTime(airport.weather_provider.last_valid_at)}
        />
        <Field
          label="Collection interval"
          value={airport.weather_provider.interval_seconds + " s"}
        />
        <Field
          label="Missing stations"
          value={
            airport.weather_provider.missing_stations.length
              ? airport.weather_provider.missing_stations.join(", ")
              : "None"
          }
        />
      </dl>
    </div>
  );
}

function WeatherPanel({ icao }: { icao: string }) {
  const detail = useAirportDetail(icao);
  const history = useAirportWeatherHistory(icao);
  return (
    <div className="airport-panel">
      {detail.data?.weather ? (
        <>
          <WeatherSummary weather={detail.data.weather} />
          {detail.data.weather.flight_category_limitation ? (
            <p className="airport-warning">
              <AlertTriangle size={14} />{" "}
              {detail.data.weather.flight_category_limitation}
            </p>
          ) : null}
          <h3>Raw METAR</h3>
          <pre className="airport-raw">{detail.data.weather.raw_text}</pre>
        </>
      ) : detail.isError ? (
        <p>Weather unavailable for this airport.</p>
      ) : (
        <p role="status">Loading stored observation…</p>
      )}
      <h3>Weather history</h3>
      {history.isError ? (
        <p>Weather history unavailable.</p>
      ) : history.isPending ? (
        <p role="status">Loading weather history…</p>
      ) : (
        <WeatherChart history={history.data} />
      )}
      <p className="airport-footnote">
        Cloud bases and ceilings are heights above ground level, never above
        mean sea level. Freshness thresholds are dashboard conventions, not
        operational validity.
      </p>
    </div>
  );
}

function ForecastPanel({ icao }: { icao: string }) {
  return (
    <div className="airport-panel">
      <ForecastTimeline icao={icao} />
      <p className="airport-footnote">
        Prevailing, temporary, becoming and probabilistic groups are shown
        separately. No hourly values are invented between forecast groups.
      </p>
    </div>
  );
}

function TrafficPanel({ icao }: { icao: string }) {
  return (
    <div className="airport-panel">
      <AirportTraffic icao={icao} />
    </div>
  );
}

function SourcesPanel({ icao }: { icao: string }) {
  const detail = useAirportDetail(icao);
  const sources = useAviationSources();
  return (
    <div className="airport-panel">
      <h3>Reference data</h3>
      <dl className="airport-fields">
        <Field
          label="Source"
          value={
            sources.data?.reference?.source ??
            detail.data?.source ??
            "OurAirports"
          }
        />
        <Field
          label="Dataset version"
          value={
            sources.data?.reference?.version ??
            detail.data?.dataset_version ??
            "Unavailable"
          }
        />
        <Field
          label="Retrieved"
          value={utcDateTime(sources.data?.reference?.retrieved_at)}
        />
        <Field
          label="Airports / runways"
          value={
            (sources.data?.reference?.airport_count ?? "—") +
            " / " +
            (sources.data?.reference?.runway_count ?? "—")
          }
        />
        <Field
          label="License"
          value={sources.data?.reference?.license ?? "Public domain"}
        />
        <Field
          label="Reference age"
          value={utcDateTime(sources.data?.reference?.updated_at)}
        />
      </dl>
      <p className="airport-footnote">
        Historical reference data is not live operational airport status. Runway
        closure, lighting and geometry reflect the retrieved dataset.
      </p>
      <h3>Aviation weather provider</h3>
      {sources.isError ? (
        <p>Provider status unavailable.</p>
      ) : sources.isPending ? (
        <p role="status">Loading provider status…</p>
      ) : (
        <dl className="airport-fields">
          <Field label="Provider" value={sources.data.metar.provider} />
          <Field
            label="METAR state"
            value={
              <span
                className={
                  "source-state " + statusTone(sources.data.metar.state)
                }
              >
                {sources.data.metar.state}
              </span>
            }
          />
          <Field
            label="TAF state"
            value={
              <span
                className={"source-state " + statusTone(sources.data.taf.state)}
              >
                {sources.data.taf.state}
              </span>
            }
          />
          <Field
            label="METAR interval"
            value={sources.data.metar.interval_seconds + " s"}
          />
          <Field
            label="TAF interval"
            value={sources.data.taf.interval_seconds + " s"}
          />
          <Field
            label="METAR retention"
            value={sources.data.metar.retention_days + " days"}
          />
          <Field
            label="TAF retention"
            value={sources.data.taf.retention_days + " days"}
          />
          <Field
            label="Last METAR attempt"
            value={utcDateTime(sources.data.metar.last_attempt_at)}
          />
          <Field
            label="Last METAR success"
            value={utcDateTime(sources.data.metar.last_success_at)}
          />
          <Field
            label="Cooldown until"
            value={utcDateTime(sources.data.metar.cooldown_until)}
          />
          <Field
            label="Last error"
            value={sources.data.metar.last_error ?? "None"}
          />
        </dl>
      )}
      <h3>Aircraft provider</h3>
      {sources.data ? (
        <dl className="airport-fields">
          <Field label="Provider" value={sources.data.aircraft.provider} />
          <Field
            label="Last success"
            value={utcDateTime(sources.data.aircraft.last_success_at)}
          />
          <Field
            label="Latest observation"
            value={utcDateTime(sources.data.aircraft.latest_observation_at)}
          />
          <Field
            label="Monitored regions"
            value={String(sources.data.aircraft.monitored_regions)}
          />
          <Field
            label="Poll interval"
            value={sources.data.aircraft.poll_interval_seconds + " s"}
          />
          <Field
            label="Daily quota"
            value={
              sources.data.aircraft.quota_used +
              " / " +
              sources.data.aircraft.quota_limit
            }
          />
        </dl>
      ) : (
        <p>Loading aircraft provider status…</p>
      )}
      <h3>Freshness conventions</h3>
      <ul>
        <li>
          METAR recent ≤ {sources.data?.recent_minutes ?? 75} min; aging up to{" "}
          {sources.data?.stale_minutes ?? 120} min; stale after.
        </li>
        <li>
          TAF status uses the actual validity start and end, not collection
          time.
        </li>
        <li>
          Provider connection health, collection time, report time and forecast
          validity are distinct measurements.
        </li>
        <li>
          Aircraft freshness reuses SKYLINE confirmed-versus-estimated
          semantics. Estimated motion is never treated as an observation.
        </li>
      </ul>
      {sources.data?.notes.length ? (
        <>
          <h3>Methodology notes</h3>
          <ul>
            {sources.data.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </>
      ) : null}
      <h3>Attribution</h3>
      <p>
        Aviation weather from the NOAA Aviation Weather Center. Reference data
        from OurAirports (public domain). Aircraft observations from adsb.lol
        under ODbL 1.0.
      </p>
    </div>
  );
}

export default function AirportDetail({
  icao,
  onClose,
}: {
  icao: string;
  onClose: () => void;
}) {
  const detail = useAirportDetail(icao);
  const [tab, setTab] = useState<Tab>("overview");
  const airport = detail.data;
  const weather = airport?.weather;
  return (
    <>
      <header className="airport-summary">
        <div className="airport-summary-head">
          <div>
            <p className="airport-summary-code">
              {icao}
              {airport?.iata ? <span>{airport.iata}</span> : null}
              {airport ? (
                <Category category={weather?.flight_category ?? null} />
              ) : null}
            </p>
            <h2>{airport?.name ?? "Airport intelligence"}</h2>
            <p className="airport-summary-sub">
              {airport
                ? (airport.municipality ?? "Municipality unavailable") +
                  " · " +
                  airport.country +
                  " · " +
                  (airport.elevation_m == null
                    ? "elevation unavailable"
                    : airport.elevation_m.toFixed(0) + " m MSL")
                : "Loading reference…"}
            </p>
          </div>
          <button className="tool-button" onClick={onClose}>
            Close airport
          </button>
        </div>
        {airport ? (
          <>
            <p className="airport-summary-local">
              Local time{" "}
              {localDateTime(new Date().toISOString(), airport.timezone) ??
                "unavailable"}{" "}
              · Reference retrieved {utcDateTime(airport.retrieved_at)}
            </p>
            <div className="airport-summary-stats">
              <span>
                <b>Wind</b>
                {weather
                  ? windText(
                      weather.wind_direction_deg,
                      weather.wind_speed_kt,
                      weather.wind_gust_kt,
                      0 === weather.wind_speed_kt,
                      weather.wind_variable_from_deg != null &&
                        weather.wind_variable_to_deg != null,
                    )
                  : "Unavailable"}
              </span>
              <span>
                <b>Visibility</b>
                {weather
                  ? visibilityText(
                      weather.visibility_sm,
                      weather.visibility_qualifier,
                    )
                  : "Unavailable"}
              </span>
              <span>
                <b>Temp.</b>
                {weather
                  ? temperatureText(
                      weather.temperature_c,
                      weather.temperature_f,
                    )
                  : "Unavailable"}
              </span>
              <span>
                <b>Altimeter</b>
                {weather
                  ? altimeterText(weather.altimeter_inhg, weather.altimeter_hpa)
                  : "Unavailable"}
              </span>
              <span>
                <b>Observed nearby</b>
                {airport.nearby_aircraft ?? "—"} aircraft ·{" "}
                {airport.nearby_radius_nm} NM
              </span>
              <span>
                <b>Freshness</b>
                {weather
                  ? freshnessLabel(airport.freshness) +
                    " · " +
                    formatAge(airport.age_seconds)
                  : "No observation"}
              </span>
            </div>
          </>
        ) : detail.isError ? (
          <p className="airport-error" role="alert">
            Airport details unavailable. Reference records may not be installed
            yet.
          </p>
        ) : (
          <p role="status">Loading airport details…</p>
        )}
      </header>
      <div
        className="airport-tabs"
        role="tablist"
        aria-label="Airport sections"
      >
        {tabs.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            role="tab"
            aria-selected={tab === id}
            className={tab === id ? "active" : ""}
            onClick={() => setTab(id)}
          >
            <Icon size={13} /> {label}
            {id === "forecast" && airport ? (
              <small>
                {airport.forecast
                  ? airport.forecast.status === "expired"
                    ? "expired"
                    : "available"
                  : "none"}
              </small>
            ) : null}
          </button>
        ))}
      </div>
      <div className="airport-tab-panel" role="tabpanel">
        {tab === "overview" ? <Overview icao={icao} airport={airport} /> : null}
        {tab === "weather" ? <WeatherPanel icao={icao} /> : null}
        {tab === "forecast" ? <ForecastPanel icao={icao} /> : null}
        {tab === "runways" ? <RunwayPanel icao={icao} /> : null}
        {tab === "traffic" ? <TrafficPanel icao={icao} /> : null}
        {tab === "storm" ? <AirportWeatherPanel icao={icao} /> : null}
        {tab === "sources" ? <SourcesPanel icao={icao} /> : null}
      </div>
      <footer className="airport-disclaimer">
        <Gauge size={13} /> Informational and experimental. Not for flight
        planning, navigation or operational decisions.
      </footer>
    </>
  );
}
