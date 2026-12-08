import {
  CloudLightning,
  ExternalLink,
  Plane,
  TriangleAlert,
  X,
} from "lucide-react";
import { navigate } from "../../navigation";
import { categoryColor, categoryLabel } from "../skyline/airportData";
import {
  useAircraftWeatherContext,
  useAirportWeatherContext,
  type AircraftContext,
  type AirportContext,
  type RadarSection,
} from "./integration";
import { formatAge, formatUtc } from "./timeline";

function when(value: string | null | undefined) {
  return value
    ? `${formatUtc(value, false).replace(/Z$/, "")} UTC`
    : "Unavailable";
}

function temperature(value: number | null | undefined) {
  return value == null ? "Unavailable" : `${value.toFixed(1)} °C`;
}

function speed(value: number | null | undefined, unit = "km/h") {
  return value == null ? "Unavailable" : `${value.toFixed(1)} ${unit}`;
}

function categorySource(value: string | null | undefined) {
  return value === "provider"
    ? "provider-reported"
    : value === "derived"
      ? "locally derived"
      : value === "insufficient"
        ? "insufficient data"
        : "not reported";
}

function RadarBlock({ radar }: { radar: RadarSection }) {
  return (
    <section className="storm-context-section">
      <h4>Radar archive context</h4>
      {radar.available ? (
        <>
          <dl className="storm-facts">
            <div>
              <dt>Latest archived frame</dt>
              <dd>{when(radar.latest_frame_at)}</dd>
            </div>
            {radar.products.map((product) => (
              <div key={`${product.provider}/${product.product}`}>
                <dt>{product.title}</dt>
                <dd>
                  {when(product.frame_time)} · {product.provider}
                </dd>
              </div>
            ))}
          </dl>
          <p className="storm-note">{radar.note}</p>
        </>
      ) : (
        <p className="storm-note">
          No archived radar frame is available. This does not mean clear
          weather.
        </p>
      )}
    </section>
  );
}

function AlertBlock({
  alerts,
  empty,
}: {
  alerts: AircraftContext["alerts"];
  empty: string;
}) {
  return (
    <section className="storm-context-section">
      <h4>
        <TriangleAlert size={13} aria-hidden="true" /> Official alert context
      </h4>
      <p className="storm-note">
        {alerts.intersecting_count} intersecting · {alerts.nearby_count} nearby
        within {alerts.radius_km} km · {alerts.geometry_unavailable_count}{" "}
        active alert
        {alerts.geometry_unavailable_count === 1 ? "" : "s"} without usable
        geometry
      </p>
      {alerts.items.length ? (
        <ul className="storm-context-list">
          {alerts.items.map((alert) => (
            <li key={alert.id}>
              <strong>{alert.event}</strong>
              <span>
                {alert.severity ?? "Severity not stated"} ·{" "}
                {alert.geometry_quality?.replaceAll("_", " ") ?? "geometry"}
              </span>
              <small>
                {alert.expires_at
                  ? `Expires ${when(alert.expires_at)}`
                  : "No stated expiry"}
              </small>
              {alert.source_url && (
                <a href={alert.source_url} target="_blank" rel="noreferrer">
                  Official alert <ExternalLink size={11} aria-hidden="true" />
                </a>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="storm-note">{empty}</p>
      )}
      <p className="storm-note">{alerts.method}</p>
    </section>
  );
}

export function AircraftWeatherPanel({
  identifier,
  onClose,
  onLocate,
  showSkylineLink = true,
}: {
  identifier: string;
  onClose?: () => void;
  onLocate?: (latitude: number, longitude: number, label: string) => void;
  showSkylineLink?: boolean;
}) {
  const query = useAircraftWeatherContext(identifier);
  const data = query.data;
  const aircraft = data?.aircraft;
  return (
    <section
      className="storm-context-panel"
      aria-label="Aircraft weather context"
    >
      <header className="storm-context-head">
        <div>
          <span className="storm-analysis-eyebrow">
            Aircraft weather context
          </span>
          <h2>
            <Plane size={16} aria-hidden="true" />{" "}
            {aircraft?.callsign || identifier}
          </h2>
          <p className="storm-note">
            {data?.state ? `Weather context ${data.state}` : "Loading context"}{" "}
            ·{" "}
            {aircraft
              ? `confirmed fix ${when(aircraft.observed_at)} · ${formatAge(aircraft.age_seconds)}`
              : identifier}
          </p>
        </div>
        <div className="storm-context-actions">
          {showSkylineLink ? (
            <button
              type="button"
              className="storm-link-button"
              onClick={() =>
                navigate(`/skyline?aircraft=${encodeURIComponent(identifier)}`)
              }
            >
              Open SKYLINE inspector
            </button>
          ) : (
            <button
              type="button"
              className="storm-link-button"
              onClick={() =>
                navigate(`/storm?aircraft=${encodeURIComponent(identifier)}`)
              }
            >
              Open in STORM
            </button>
          )}
          {onClose && (
            <button
              type="button"
              className="icon-button"
              aria-label="Close aircraft weather context"
              onClick={onClose}
            >
              <X size={14} />
            </button>
          )}
        </div>
      </header>

      {query.isPending && (
        <p className="storm-note" role="status">
          Loading stored aircraft, airport and weather records…
        </p>
      )}
      {query.isError && (
        <p className="storm-note storm-warning-note" role="alert">
          Weather context is unavailable. Aircraft radar and selection still
          work; the aviation observation was not removed.
        </p>
      )}

      {aircraft && (
        <>
          <dl className="storm-facts">
            <div>
              <dt>Type</dt>
              <dd>{aircraft.aircraft_type || "Unavailable"}</dd>
            </div>
            <div>
              <dt>Barometric altitude</dt>
              <dd>
                {aircraft.barometric_altitude_m == null
                  ? "Unavailable"
                  : `${aircraft.barometric_altitude_m.toFixed(0)} m`}
              </dd>
            </div>
            <div>
              <dt>Ground speed</dt>
              <dd>{speed(aircraft.ground_speed_mps, "m/s")}</dd>
            </div>
            <div>
              <dt>Ground state</dt>
              <dd>
                {aircraft.on_ground == null
                  ? "Unknown"
                  : aircraft.on_ground
                    ? "Ground"
                    : "Airborne"}
              </dd>
            </div>
          </dl>
          {onLocate && (
            <button
              type="button"
              className="storm-secondary-button full"
              onClick={() =>
                onLocate(
                  aircraft.latitude,
                  aircraft.longitude,
                  aircraft.callsign || identifier,
                )
              }
            >
              Center map on confirmed position
            </button>
          )}

          <section className="storm-context-section">
            <h4>Recent stored track</h4>
            <p className="storm-note">
              {data?.trail.count ?? 0} confirmed fixes in the past{" "}
              {data?.trail.hours ?? 3} hours
              {data?.trail.truncated ? " · limited to 300" : ""}. Estimated
              motion is never stored as history.
            </p>
            {data?.trail.points.length ? (
              <div className="aircraft-context-track" aria-hidden="true">
                {data.trail.points.map((point, index) => (
                  <span
                    key={`${point.observed_at}-${index}`}
                    style={{
                      left: `${(index / Math.max(1, data.trail.points.length - 1)) * 100}%`,
                      bottom: `${Math.max(0, Math.min(100, ((point.ground_speed_mps ?? 0) / 250) * 100))}%`,
                    }}
                    title={`${when(point.observed_at)} · ${speed(point.ground_speed_mps, "m/s")}`}
                  />
                ))}
              </div>
            ) : (
              <p className="storm-note">
                No retained track points in the window.
              </p>
            )}
          </section>

          <AlertBlock
            alerts={data!.alerts}
            empty="No active official alert area intersects or lies within the selected radius. This is not an all-clear."
          />

          <section className="storm-context-section">
            <h4>Nearby airport weather</h4>
            {data?.airports.items.length ? (
              <ul className="storm-context-list airport-context-list">
                {data.airports.items.map((airport) => (
                  <li key={airport.icao}>
                    <div>
                      <strong>{airport.icao}</strong>{" "}
                      <span>
                        {airport.name} · {airport.distance_km.toFixed(1)} km
                      </span>
                    </div>
                    <div>
                      <span
                        className="airport-category"
                        style={{
                          color: categoryColor(
                            airport.weather?.flight_category ?? null,
                          ),
                          borderColor: categoryColor(
                            airport.weather?.flight_category ?? null,
                          ),
                          background:
                            categoryColor(
                              airport.weather?.flight_category ?? null,
                            ) + "18",
                        }}
                      >
                        {categoryLabel(
                          airport.weather?.flight_category ?? null,
                        )}
                      </span>{" "}
                      <small>
                        {categorySource(
                          airport.weather?.flight_category_source,
                        )}
                      </small>
                    </div>
                    <small>
                      METAR {when(airport.weather?.observation_time)} · wind{" "}
                      {airport.weather?.wind_speed_kt == null
                        ? "unavailable"
                        : `${airport.weather.wind_speed_kt.toFixed(0)} kt`}{" "}
                      · visibility{" "}
                      {airport.weather?.visibility_sm == null
                        ? "unavailable"
                        : `${airport.weather.visibility_sm} sm`}{" "}
                      · ceiling{" "}
                      {airport.weather?.ceiling_ft_agl == null
                        ? "unavailable"
                        : `${airport.weather.ceiling_ft_agl} ft`}
                    </small>
                    <button
                      type="button"
                      className="storm-link-button"
                      onClick={() =>
                        navigate(`/skyline/airports/${airport.icao}`)
                      }
                    >
                      Open SKYLINE airport
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="storm-note">
                No stored airport weather within{" "}
                {data?.airports.radius_km ?? 80} km. Geometry proximity does not
                imply an aircraft relationship.
              </p>
            )}
            <p className="storm-note">{data?.airports.attribution}</p>
          </section>

          <section className="storm-context-section">
            <h4>Surface observation</h4>
            {data?.surface_observation.station?.latest_observation ? (
              <>
                <p>
                  <strong>
                    {data.surface_observation.station.station_identifier}
                  </strong>{" "}
                  {data.surface_observation.station.name} ·{" "}
                  {data.surface_observation.station.distance_km?.toFixed(1)} km
                </p>
                <dl className="storm-facts">
                  <div>
                    <dt>Temperature</dt>
                    <dd>
                      {temperature(
                        data.surface_observation.station.latest_observation
                          .temperature_c,
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>Wind</dt>
                    <dd>
                      {speed(
                        data.surface_observation.station.latest_observation
                          .wind_speed_kmh,
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>Pressure</dt>
                    <dd>
                      {data.surface_observation.station.latest_observation
                        .barometric_pressure_hpa == null
                        ? "Unavailable"
                        : `${data.surface_observation.station.latest_observation.barometric_pressure_hpa.toFixed(1)} hPa`}
                    </dd>
                  </div>
                  <div>
                    <dt>Observed</dt>
                    <dd>
                      {when(
                        data.surface_observation.station.latest_observation
                          .observed_at,
                      )}
                    </dd>
                  </div>
                </dl>
              </>
            ) : (
              <p className="storm-note">
                No stored surface station observation within 100 km.
              </p>
            )}
            <p className="storm-note">{data?.surface_observation.note}</p>
          </section>

          <section className="storm-context-section">
            <h4>Stored surface forecast</h4>
            {data?.surface_forecast.location_name ? (
              <>
                <p>
                  {data.surface_forecast.location_name} ·{" "}
                  {data.surface_forecast.distance_km?.toFixed(1)} km ·{" "}
                  {data.surface_forecast.provider ?? "provider unavailable"}
                </p>
                <dl className="storm-facts">
                  <div>
                    <dt>Temperature</dt>
                    <dd>{temperature(data.surface_forecast.temperature_c)}</dd>
                  </div>
                  <div>
                    <dt>Wind</dt>
                    <dd>{speed(data.surface_forecast.wind_speed_kmh)}</dd>
                  </div>
                  <div>
                    <dt>Precipitation</dt>
                    <dd>
                      {data.surface_forecast.precipitation_mm == null
                        ? "Unavailable"
                        : `${data.surface_forecast.precipitation_mm.toFixed(1)} mm`}
                    </dd>
                  </div>
                  <div>
                    <dt>Valid</dt>
                    <dd>{when(data.surface_forecast.valid_at)}</dd>
                  </div>
                </dl>
              </>
            ) : (
              <p className="storm-note">
                No saved location forecast is stored within 150 km.
              </p>
            )}
            <p className="storm-note">{data?.surface_forecast.note}</p>
          </section>

          <RadarBlock radar={data!.radar} />

          <section className="storm-context-section">
            <h4>Altitude limitation</h4>
            <p className="storm-note">{data?.altitude_note}</p>
            <p className="storm-note">
              Surface conditions, radar products and aircraft altitude are
              separate. Map overlap does not establish an encounter, turbulence,
              route deviation or weather avoidance.
            </p>
          </section>
        </>
      )}
    </section>
  );
}

function MetarBlock({ context }: { context: AirportContext }) {
  const weather = context.official_aviation.metar;
  return (
    <section className="storm-context-section">
      <h4>Official aviation weather</h4>
      {weather ? (
        <>
          <dl className="storm-facts">
            <div>
              <dt>Report</dt>
              <dd>
                {weather.report_type}
                {weather.is_correction ? " COR" : ""} ·{" "}
                {when(weather.observation_time)}
              </dd>
            </div>
            <div>
              <dt>Flight category</dt>
              <dd>
                <span
                  className="airport-category"
                  style={{
                    color: categoryColor(weather.flight_category),
                    borderColor: categoryColor(weather.flight_category),
                    background: categoryColor(weather.flight_category) + "18",
                  }}
                >
                  {categoryLabel(weather.flight_category)}
                </span>{" "}
                <small>{categorySource(weather.flight_category_source)}</small>
              </dd>
            </div>
            <div>
              <dt>Wind</dt>
              <dd>
                {weather.wind_direction_deg == null
                  ? "Unavailable"
                  : `${weather.wind_direction_deg}° `}
                {weather.wind_speed_kt == null
                  ? ""
                  : `${weather.wind_speed_kt.toFixed(0)} kt`}
                {weather.wind_gust_kt == null
                  ? ""
                  : ` gust ${weather.wind_gust_kt.toFixed(0)} kt`}
              </dd>
            </div>
            <div>
              <dt>Visibility</dt>
              <dd>
                {weather.visibility_sm == null
                  ? "Unavailable"
                  : `${weather.visibility_sm} sm`}
              </dd>
            </div>
            <div>
              <dt>Ceiling</dt>
              <dd>
                {weather.ceiling_ft_agl == null
                  ? "Unavailable"
                  : `${weather.ceiling_ft_agl} ft AGL`}
              </dd>
            </div>
            <div>
              <dt>Temperature</dt>
              <dd>{temperature(weather.temperature_c)}</dd>
            </div>
          </dl>
          <pre className="airport-raw-metar">{weather.raw_text}</pre>
        </>
      ) : (
        <p className="storm-note">No stored METAR for this airport.</p>
      )}
      {context.official_aviation.taf ? (
        <p className="storm-note">
          TAF {context.official_aviation.taf.status} · issued{" "}
          {when(context.official_aviation.taf.issued_at)} · valid to{" "}
          {when(context.official_aviation.taf.valid_to)}
        </p>
      ) : (
        <p className="storm-note">No stored TAF for this airport.</p>
      )}
      <p className="storm-note">{context.official_aviation.note}</p>
      <button
        type="button"
        className="storm-link-button"
        onClick={() => navigate(context.skyline_href)}
      >
        Open SKYLINE airport inspection
      </button>
    </section>
  );
}

export function AirportWeatherPanel({
  icao,
  onClose,
  showStormLink = true,
}: {
  icao: string;
  onClose?: () => void;
  showStormLink?: boolean;
}) {
  const query = useAirportWeatherContext(icao);
  const data = query.data;
  return (
    <section
      className="storm-context-panel"
      aria-label="Airport weather context"
    >
      <header className="storm-context-head">
        <div>
          <span className="storm-analysis-eyebrow">STORM airport context</span>
          <h2>
            <CloudLightning size={16} aria-hidden="true" /> {icao}
          </h2>
          <p className="storm-note">
            {data
              ? `${data.airport.name} · ${data.state}`
              : "Loading stored airport and weather records"}
          </p>
        </div>
        <div className="storm-context-actions">
          {showStormLink && (
            <button
              type="button"
              className="storm-link-button"
              onClick={() => navigate(`/storm?airport=${icao}`)}
            >
              Open in STORM
            </button>
          )}
          {onClose && (
            <button
              type="button"
              className="icon-button"
              aria-label="Close airport weather context"
              onClick={onClose}
            >
              <X size={14} />
            </button>
          )}
        </div>
      </header>
      {query.isPending && (
        <p className="storm-note">Loading airport context…</p>
      )}
      {query.isError && (
        <p className="storm-note storm-warning-note" role="alert">
          Airport weather context is unavailable. Stored SKYLINE airport weather
          remains readable.
        </p>
      )}
      {data && (
        <>
          <MetarBlock context={data} />
          <AlertBlock
            alerts={data.alerts}
            empty="No active official alert area intersects or lies within 40 km of the airport. This is not an all-clear."
          />
          <section className="storm-context-section">
            <h4>Nearby STORM station observation</h4>
            {data.station.station?.latest_observation ? (
              <>
                <p>
                  <strong>{data.station.station.station_identifier}</strong>{" "}
                  {data.station.station.name} ·{" "}
                  {data.station.station.distance_km?.toFixed(1)} km
                </p>
                <dl className="storm-facts">
                  <div>
                    <dt>Temperature</dt>
                    <dd>
                      {temperature(
                        data.station.station.latest_observation.temperature_c,
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>Wind</dt>
                    <dd>
                      {speed(
                        data.station.station.latest_observation.wind_speed_kmh,
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>Observed</dt>
                    <dd>
                      {when(
                        data.station.station.latest_observation.observed_at,
                      )}
                    </dd>
                  </div>
                </dl>
              </>
            ) : (
              <p className="storm-note">
                No STORM station observation is stored nearby.
              </p>
            )}
            <p className="storm-note">{data.station.note}</p>
          </section>
          <section className="storm-context-section">
            <h4>General surface forecast</h4>
            {data.forecast.location_name ? (
              <>
                <p>
                  {data.forecast.location_name} ·{" "}
                  {data.forecast.distance_km?.toFixed(1)} km ·{" "}
                  {data.forecast.provider}
                </p>
                <dl className="storm-facts">
                  <div>
                    <dt>Temperature</dt>
                    <dd>{temperature(data.forecast.temperature_c)}</dd>
                  </div>
                  <div>
                    <dt>Wind</dt>
                    <dd>{speed(data.forecast.wind_speed_kmh)}</dd>
                  </div>
                  <div>
                    <dt>Valid</dt>
                    <dd>{when(data.forecast.valid_at)}</dd>
                  </div>
                </dl>
              </>
            ) : (
              <p className="storm-note">
                No saved location forecast is stored within 150 km.
              </p>
            )}
            <p className="storm-note">{data.forecast.note}</p>
          </section>
          <RadarBlock radar={data.radar} />
          <section className="storm-context-section">
            <h4>Caveats</h4>
            <ul className="storm-caveats">
              {data.caveats.map((caveat) => (
                <li key={caveat}>{caveat}</li>
              ))}
            </ul>
          </section>
        </>
      )}
    </section>
  );
}
