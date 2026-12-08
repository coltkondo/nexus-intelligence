import { useEffect, useMemo, useState } from "react";
import { Clock3, Cloud, Wind } from "lucide-react";
import {
  categoryColor,
  categoryLabel,
  ceilingText,
  cloudText,
  formatAge,
  localDateTime,
  useAirportDetail,
  useAirportForecast,
  utcDateTime,
  utcTime,
  visibilityText,
  windText,
  type Forecast,
  type ForecastPeriod,
} from "./airportData";

const PIXELS_PER_HOUR = 46;
const MIN_PIXELS = 92;

function periodLabel(period: ForecastPeriod) {
  if (period.kind === "tempo") return "TEMPO";
  if (period.kind === "becmg") return "BECMG";
  if (period.kind === "prob") return "PROB" + (period.probability ?? "") + "%";
  return period.change ?? "Initial";
}

function SegmentDetail({
  period,
  timezone,
  local,
}: {
  period: ForecastPeriod;
  timezone: string | null;
  local: boolean;
}) {
  const time = (value: string) =>
    local && timezone
      ? (localDateTime(value, timezone) ?? utcDateTime(value))
      : utcDateTime(value);
  return (
    <div className="forecast-detail" aria-label="Selected forecast group">
      <h4>
        {periodLabel(period)} · {period.kind}
      </h4>
      <dl className="airport-fields">
        <div>
          <dt>Validity</dt>
          <dd>
            {time(period.from)} – {time(period.to)}{" "}
            <small>{local && timezone ? timezone : "UTC"}</small>
          </dd>
        </div>
        <div>
          <dt>Flight category</dt>
          <dd>
            <span
              className="airport-category"
              style={{
                color: categoryColor(period.flight_category),
                borderColor: categoryColor(period.flight_category),
              }}
            >
              {categoryLabel(period.flight_category)}
            </span>{" "}
            <small>{period.flight_category_source ?? "insufficient"}</small>
          </dd>
        </div>
        <div>
          <dt>Wind</dt>
          <dd>
            {windText(
              period.wind_direction_deg,
              period.wind_speed_kt,
              period.wind_gust_kt,
              false,
              period.wind_direction_deg == null &&
                (period.wind_speed_kt ?? 0) > 0,
            )}
          </dd>
        </div>
        <div>
          <dt>Visibility</dt>
          <dd>
            {visibilityText(period.visibility_sm, period.visibility_qualifier)}
          </dd>
        </div>
        <div>
          <dt>Ceiling</dt>
          <dd>
            {ceilingText(
              period.ceiling_ft_agl,
              period.clouds.length ? "none_reported" : "unavailable",
              period.vertical_visibility_ft,
            )}
          </dd>
        </div>
        <div>
          <dt>Cloud</dt>
          <dd>
            {period.clouds.length
              ? period.clouds.map(cloudText).join(" · ")
              : "No cloud group"}
          </dd>
        </div>
        <div>
          <dt>Weather</dt>
          <dd>{period.weather || "Not forecast"}</dd>
        </div>
        <div>
          <dt>Group status</dt>
          <dd>{period.status}</dd>
        </div>
      </dl>
    </div>
  );
}

function Timeline({
  forecast,
  timezone,
  local,
}: {
  forecast: Forecast;
  timezone: string | null;
  local: boolean;
}) {
  const [selected, setSelected] = useState(0);
  const start = Date.parse(forecast.valid_from);
  const end = Date.parse(forecast.valid_to);
  const total = Math.max(1, end - start);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(timer);
  }, []);
  const widths = useMemo(
    () => ({
      total: Math.max(420, (total / 3_600_000) * PIXELS_PER_HOUR),
    }),
    [total],
  );
  const position = (from: string, to: string) => {
    const left = ((Date.parse(from) - start) / total) * widths.total;
    const width = Math.max(
      MIN_PIXELS / 2,
      ((Date.parse(to) - Date.parse(from)) / total) * widths.total,
    );
    return { left, width };
  };
  const prevailing = forecast.periods.filter(
    (period) => period.kind === "prevailing",
  );
  const overlays = forecast.periods.filter(
    (period) => period.kind !== "prevailing",
  );
  const selectedPeriod = forecast.periods[selected] ?? forecast.periods[0];
  return (
    <>
      <div className="forecast-meta">
        <span>
          <Clock3 size={13} /> Issued {utcDateTime(forecast.issued_at)} UTC ·
          valid {utcDateTime(forecast.valid_from)} –{" "}
          {utcDateTime(forecast.valid_to)}
        </span>
        <span>
          Status <b>{forecast.status}</b> · age{" "}
          {formatAge(forecast.age_seconds)}
        </span>
        <span>
          {forecast.is_amendment ? "Amended" : "Standard"}{" "}
          {forecast.is_correction ? "· Corrected" : ""}{" "}
          {forecast.is_cancelled ? "· Cancelled" : ""}
        </span>
      </div>
      <div
        className="forecast-scroll"
        tabIndex={0}
        aria-label="Forecast timeline, horizontally scrollable"
      >
        <div className="forecast-track" style={{ width: widths.total + "px" }}>
          <div className="forecast-axis">
            {Array.from({ length: Math.floor(total / 3_600_000 / 3) + 1 }).map(
              (_, index) => {
                const time = start + index * 3 * 3_600_000;
                if (time > end) return null;
                return (
                  <span
                    key={index}
                    style={{
                      left: ((time - start) / total) * widths.total + "px",
                    }}
                  >
                    {utcTime(new Date(time).toISOString())}
                  </span>
                );
              },
            )}
          </div>
          <div className="forecast-prevailing">
            {prevailing.map((period) => {
              const box = position(period.from, period.to);
              return (
                <button
                  key={period.from + period.change}
                  className={
                    "forecast-segment" +
                    (selectedPeriod === period ? " selected" : "")
                  }
                  style={{
                    left: box.left + "px",
                    width: box.width + "px",
                    borderColor: categoryColor(period.flight_category),
                    background: categoryColor(period.flight_category) + "1f",
                  }}
                  onClick={() => setSelected(forecast.periods.indexOf(period))}
                  aria-label={
                    periodLabel(period) +
                    " " +
                    utcDateTime(period.from) +
                    " to " +
                    utcDateTime(period.to) +
                    ", " +
                    categoryLabel(period.flight_category)
                  }
                >
                  <b style={{ color: categoryColor(period.flight_category) }}>
                    {categoryLabel(period.flight_category)}
                  </b>
                  <small>
                    {utcTime(period.from)}–{utcTime(period.to)}
                  </small>
                  <span>
                    <Wind size={11} />{" "}
                    {windText(
                      period.wind_direction_deg,
                      period.wind_speed_kt,
                      period.wind_gust_kt,
                      false,
                      period.wind_direction_deg == null &&
                        (period.wind_speed_kt ?? 0) > 0,
                    )}
                  </span>
                  <span>
                    <Cloud size={11} />{" "}
                    {visibilityText(
                      period.visibility_sm,
                      period.visibility_qualifier,
                    )}{" "}
                    ·{" "}
                    {period.clouds[0]
                      ? cloudText(period.clouds[0])
                      : "no cloud"}
                  </span>
                </button>
              );
            })}
          </div>
          {overlays.length ? (
            <div className="forecast-overlays">
              <h4>Temporary, becoming and probabilistic groups</h4>
              {overlays.map((period) => {
                const box = position(period.from, period.to);
                return (
                  <button
                    key={period.from + periodLabel(period)}
                    className={
                      "forecast-overlay " +
                      period.kind +
                      (selectedPeriod === period ? " selected" : "")
                    }
                    style={{
                      left: box.left + "px",
                      width: box.width + "px",
                      borderColor: categoryColor(period.flight_category),
                    }}
                    onClick={() =>
                      setSelected(forecast.periods.indexOf(period))
                    }
                  >
                    <b>{periodLabel(period)}</b>
                    <small>
                      {utcTime(period.from)}–{utcTime(period.to)}
                    </small>
                    <small>{categoryLabel(period.flight_category)}</small>
                  </button>
                );
              })}
            </div>
          ) : null}
          {now >= start && now <= end ? (
            <div
              className="forecast-now"
              style={{
                left: ((now - start) / total) * widths.total + "px",
              }}
            >
              <span>Now</span>
            </div>
          ) : (
            <p className="airport-footnote">
              Current time is outside this forecast's validity window.
            </p>
          )}
        </div>
      </div>
      {selectedPeriod ? (
        <SegmentDetail
          period={selectedPeriod}
          timezone={timezone}
          local={local}
        />
      ) : null}
      <details>
        <summary>Raw TAF</summary>
        <pre className="airport-raw">{forecast.raw_text}</pre>
        <p className="airport-footnote">
          Provider {forecast.provider}. Collected{" "}
          {utcDateTime(forecast.collected_at)} UTC.
        </p>
      </details>
    </>
  );
}

export default function ForecastTimeline({ icao }: { icao: string }) {
  const forecast = useAirportForecast(icao);
  const detail = useAirportDetail(icao);
  const [local, setLocal] = useState(false);
  const timezone = detail.data?.timezone ?? null;
  if (forecast.isError)
    return (
      <div>
        <p>No terminal aerodrome forecast is stored for this airport.</p>
        <p className="airport-footnote">
          Not every airport publishes a TAF. Upcoming, valid and expired
          forecasts are distinguished from provider connection health; an
          expired forecast is still shown as expired until a newer one arrives.
        </p>
      </div>
    );
  if (forecast.isPending) return <p role="status">Loading forecast…</p>;
  const data = forecast.data;
  return (
    <>
      <div className="forecast-toolbar">
        <h3>Forecast timeline</h3>
        <label>
          <input
            type="checkbox"
            checked={local && !!timezone}
            disabled={!timezone}
            onChange={(event) => setLocal(event.target.checked)}
          />
          Airport-local time{timezone ? " (" + timezone + ")" : " unavailable"}
        </label>
      </div>
      {data.periods.length === 0 ? (
        <p>This forecast contains no structured forecast groups.</p>
      ) : (
        <Timeline
          forecast={data}
          timezone={timezone}
          local={local && !!timezone}
        />
      )}
      <p className="airport-footnote">
        Times shown in {local && timezone ? timezone : "UTC"}. Temporary and
        probabilistic conditions are overlays, never flattened into prevailing
        conditions.
      </p>
    </>
  );
}
