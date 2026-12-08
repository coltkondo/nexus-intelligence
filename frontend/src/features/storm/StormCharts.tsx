import { useMemo, useState } from "react";
import type { StormIntel } from "./api";
import {
  drawableRuns,
  formatAxisValue,
  medianStep,
  nearestPoint,
  seriesFromForecast,
  seriesFromObservations,
  valueDomain,
  type ChartPoint,
} from "./charts";
import {
  localDay,
  localParts,
  localTime,
  precipitation,
  pressure,
  speed,
  temperature,
  temperatureText,
  type StormUnits,
} from "./intel";
import { useNow } from "./useNow";

const WIDTH = 620;
const HEIGHT = 160;
const LEFT = 42;
const RIGHT = 12;
const TOP = 14;
const BOTTOM = 28;

function chartStamp(iso: string, timezone: string) {
  return `${localParts(iso, timezone, { month: "short", day: "numeric" })} · ${localTime(iso, timezone)}`;
}

interface LineSpec {
  label: string;
  color: string;
  points: ChartPoint[];
  kind?: "line" | "area" | "bar";
  dashed?: boolean;
}

function MetricChart({
  title,
  unitLabel,
  lines,
  start,
  end,
  cursor,
  onCursor,
  includeZero = false,
  digits = 0,
  ariaLabel,
  timezone,
  now,
  fixedDomain,
  min,
}: {
  title: string;
  unitLabel: string;
  lines: LineSpec[];
  start: number;
  end: number;
  cursor: number | null;
  onCursor: (time: number | null) => void;
  includeZero?: boolean;
  digits?: number;
  ariaLabel: string;
  timezone: string;
  now: number;
  fixedDomain?: [number, number];
  min?: number;
}) {
  const runs = useMemo(() => {
    const gap = Math.max(medianStep(lines[0]?.points ?? []) * 1.6, 45 * 60_000);
    return lines.map((line) => ({
      ...line,
      runs: drawableRuns(line.points, gap),
    }));
  }, [lines]);
  const hasValues = lines.some((line) =>
    line.points.some((point) => point.v != null),
  );
  const domain = useMemo(
    () =>
      hasValues
        ? (fixedDomain ??
          valueDomain(
            lines.map((line) => line.points),
            { includeZero, min },
          ))
        : null,
    [lines, includeZero, fixedDomain, min, hasValues],
  );
  if (!domain) {
    return (
      <figure className="storm-chart">
        <figcaption>
          <span>{title}</span>
          <small>{unitLabel}</small>
        </figcaption>
        <p className="storm-note">No provider values for this metric.</p>
      </figure>
    );
  }
  const [low, high] = domain;
  const x = (time: number) =>
    LEFT + ((time - start) / Math.max(1, end - start)) * (WIDTH - LEFT - RIGHT);
  const y = (value: number) =>
    HEIGHT -
    BOTTOM -
    ((value - low) / Math.max(1e-9, high - low)) * (HEIGHT - TOP - BOTTOM);
  const baseline = y(Math.max(low, includeZero ? 0 : low));
  const path = (points: ChartPoint[]) =>
    points
      .map(
        (point, index) =>
          `${index ? "L" : "M"}${x(point.t).toFixed(1)} ${y(point.v!).toFixed(1)}`,
      )
      .join(" ");
  const cursorLine = cursor != null && cursor >= start && cursor <= end;

  return (
    <figure className="storm-chart" role="group" aria-label={ariaLabel}>
      <figcaption>
        <span>{title}</span>
        <small>{unitLabel}</small>
      </figcaption>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="xMidYMid meet"
        role="img"
        aria-label={`${ariaLabel}. ${formatAxisValue(low)} to ${formatAxisValue(high)} ${unitLabel}`}
        onPointerMove={(event) => {
          const rect = event.currentTarget.getBoundingClientRect();
          if (!rect.width) return;
          const svgX = ((event.clientX - rect.left) / rect.width) * WIDTH;
          const plotX = Math.min(WIDTH - RIGHT, Math.max(LEFT, svgX));
          const ratio = (plotX - LEFT) / (WIDTH - LEFT - RIGHT);
          const time = start + ratio * (end - start);
          const points = lines.flatMap((line) => line.points);
          onCursor(nearestPoint(points, time)?.t ?? time);
        }}
        onPointerLeave={() => onCursor(null)}
      >
        <rect
          x={LEFT}
          y={TOP}
          width={Math.max(0, x(now) - LEFT)}
          height={HEIGHT - TOP - BOTTOM}
          className="storm-chart-observed-bg"
        />
        {[0, 0.5, 1].map((fraction) => {
          const value = low + (high - low) * fraction;
          return (
            <g key={fraction}>
              <line
                x1={LEFT}
                x2={WIDTH - RIGHT}
                y1={y(value)}
                y2={y(value)}
                className="storm-chart-gridline"
              />
              <text x={4} y={y(value) + 3} className="storm-chart-label">
                {formatAxisValue(value, digits)}
              </text>
            </g>
          );
        })}
        <line
          x1={x(now)}
          x2={x(now)}
          y1={TOP}
          y2={HEIGHT - BOTTOM}
          className="storm-chart-now"
        />
        {runs.map((line) =>
          line.runs.map((run, index) => {
            if (line.kind === "bar") {
              return run.map((point) => {
                const width = Math.max(
                  2,
                  (WIDTH - LEFT - RIGHT) / Math.max(24, line.points.length) - 1,
                );
                return (
                  <rect
                    key={`${line.label}-${point.t}`}
                    x={x(point.t) - width / 2}
                    y={y(point.v!)}
                    width={width}
                    height={Math.max(1, baseline - y(point.v!))}
                    fill={line.color}
                    opacity={0.8}
                  />
                );
              });
            }
            return (
              <path
                key={`${line.label}-${index}`}
                d={path(run)}
                fill="none"
                stroke={line.color}
                strokeWidth={1.8}
                strokeDasharray={line.dashed ? "4 3" : undefined}
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            );
          }),
        )}
        {lines
          .filter((line) => line.kind !== "bar")
          .map((line) =>
            line.points
              .filter((point) => point.v != null)
              .map((point) => (
                <circle
                  key={`${line.label}-dot-${point.t}`}
                  className={
                    line.label.startsWith("Observed")
                      ? "storm-chart-observed-dot"
                      : undefined
                  }
                  cx={x(point.t)}
                  cy={y(point.v!)}
                  r={1.7}
                  fill={line.color}
                  opacity={0.75}
                />
              )),
          )}
        {cursorLine && (
          <line
            x1={x(cursor)}
            x2={x(cursor)}
            y1={TOP}
            y2={HEIGHT - BOTTOM}
            className="storm-chart-cursor"
          />
        )}
        <line
          x1={LEFT}
          x2={WIDTH - RIGHT}
          y1={HEIGHT - BOTTOM}
          y2={HEIGHT - BOTTOM}
          className="storm-chart-axis"
        />
        <text x={LEFT} y={HEIGHT - 7} className="storm-chart-time">
          {chartStamp(new Date(start).toISOString(), timezone)}
        </text>
        <text
          x={WIDTH - RIGHT}
          y={HEIGHT - 7}
          textAnchor="end"
          className="storm-chart-time"
        >
          {chartStamp(new Date(end).toISOString(), timezone)}
        </text>
      </svg>
      <p className="storm-chart-legend">
        {lines.map((line) => (
          <span key={line.label}>
            <i style={{ background: line.color }} aria-hidden="true" />
            {line.label}
          </span>
        ))}
      </p>
    </figure>
  );
}

export default function StormCharts({
  intel,
  units,
}: {
  intel: StormIntel;
  units: StormUnits;
}) {
  const [cursor, setCursor] = useState<number | null>(null);
  const now = useNow();
  const hourly = intel.hourly?.items ?? [];
  const daily = intel.daily?.items ?? [];
  const observations = intel.observed.history;
  const start = useMemo(
    () =>
      Math.min(
        now - 12 * 3600_000,
        observations.length
          ? Date.parse(observations[0].observed_at)
          : Infinity,
      ),
    [observations, now],
  );
  const end = now + 48 * 3600_000;
  const at = cursor == null ? null : new Date(cursor).toISOString();
  const forecastAt = at
    ? nearestPoint(
        hourly.map((item) => ({ t: Date.parse(item.valid_at), v: null })),
        Date.parse(at),
      )
    : null;
  const forecastValue =
    forecastAt && at && Math.abs(forecastAt.t - Date.parse(at)) <= 90 * 60_000
      ? (hourly.find((item) => Date.parse(item.valid_at) === forecastAt.t) ??
        null)
      : null;
  const observedValue = (() => {
    if (!at) return null;
    const target = Date.parse(at);
    const closest = observations
      .map((item) => ({ item, t: Date.parse(item.observed_at) }))
      .filter((entry) => Math.abs(entry.t - target) <= 45 * 60_000)
      .sort((a, b) => Math.abs(a.t - target) - Math.abs(b.t - target))[0];
    return closest?.item ?? null;
  })();

  const temp = (value: number) => temperature(value, units);
  const wind = (value: number) => speed(value, units);
  const press = (value: number) => pressure(value, units);
  const rain = (value: number) => precipitation(value, units);
  const sun = daily[0];

  const temperatureSeries: LineSpec[] = [
    {
      label: "Temperature",
      color: "#8fd3ff",
      points: seriesFromForecast(hourly, "temperature_c", temp),
    },
    {
      label: "Apparent",
      color: "#c0b3ff",
      points: seriesFromForecast(hourly, "apparent_temperature_c", temp),
      dashed: true,
    },
    {
      label: "Observed",
      color: "#f6c177",
      points: seriesFromObservations(observations, "temperature_c", temp),
    },
  ];
  const windSeries: LineSpec[] = [
    {
      label: "Wind",
      color: "#7fe0c3",
      points: seriesFromForecast(hourly, "wind_speed_kmh", wind),
    },
    {
      label: "Gusts",
      color: "#ffb86b",
      points: seriesFromForecast(hourly, "wind_gust_kmh", wind),
      dashed: true,
    },
    {
      label: "Observed",
      color: "#f6c177",
      points: seriesFromObservations(observations, "wind_speed_kmh", wind),
    },
  ];
  const pressureSeries: LineSpec[] = [
    {
      label: "Forecast MSL",
      color: "#9bb8ff",
      points: seriesFromForecast(hourly, "pressure_msl_hpa", press),
    },
    {
      label: "Observed MSL",
      color: "#f6c177",
      points: seriesFromObservations(observations, "pressure", press),
    },
  ];

  return (
    <div className="storm-charts">
      <div className="storm-chart-readout" role="status" aria-live="polite">
        <span className="storm-chart-readout-time">
          {at
            ? `${localDay(at, intel.place.timezone)} · ${localTime(at, intel.place.timezone)} · ${intel.place.timezone_label ?? intel.place.timezone}`
            : "Move across a chart to inspect provider values."}
        </span>
        {forecastValue && (
          <span>
            <b>Model</b> {temperatureText(forecastValue.temperature_c, units)} ·{" "}
            {forecastValue.precipitation_probability_pct ?? "—"}% ·{" "}
            {speedTextShort(forecastValue.wind_speed_kmh, units)}
          </span>
        )}
        {observedValue && (
          <span className="storm-chart-readout-observed">
            <b>
              Measured {intel.observed.station?.station_identifier ?? "station"}
            </b>{" "}
            {temperatureText(observedValue.temperature_c, units)} ·{" "}
            {speedTextShort(observedValue.wind_speed_kmh, units)}
          </span>
        )}
      </div>

      <div className="storm-chart-layout">
        <MetricChart
          title="Temperature"
          unitLabel={units === "imperial" ? "°F" : "°C"}
          lines={temperatureSeries}
          start={start}
          end={end}
          cursor={cursor}
          onCursor={setCursor}
          ariaLabel="Forecast temperature, apparent temperature and measured station temperature"
          timezone={intel.place.timezone}
          now={now}
        />
        <MetricChart
          title="Precipitation probability"
          unitLabel="%"
          lines={[
            {
              label: "Probability",
              color: "#4da3ff",
              kind: "bar",
              points: seriesFromForecast(
                hourly,
                "precipitation_probability_pct",
              ),
            },
          ]}
          start={start}
          end={end}
          cursor={cursor}
          onCursor={setCursor}
          includeZero
          fixedDomain={[0, 100]}
          ariaLabel="Forecast precipitation probability"
          timezone={intel.place.timezone}
          now={now}
        />
        <MetricChart
          title="Expected precipitation"
          unitLabel={units === "imperial" ? "in" : "mm"}
          lines={[
            {
              label: "Amount",
              color: "#2f80c9",
              kind: "bar",
              points: seriesFromForecast(hourly, "precipitation_mm", rain),
            },
          ]}
          start={start}
          end={end}
          cursor={cursor}
          onCursor={setCursor}
          includeZero
          min={0}
          digits={1}
          ariaLabel="Expected precipitation amount"
          timezone={intel.place.timezone}
          now={now}
        />
        <MetricChart
          title="Wind and gusts"
          unitLabel={units === "imperial" ? "mph" : "km/h"}
          lines={windSeries}
          start={start}
          end={end}
          cursor={cursor}
          onCursor={setCursor}
          includeZero
          min={0}
          ariaLabel="Forecast wind speed, gusts and measured station wind"
          timezone={intel.place.timezone}
          now={now}
        />
        <MetricChart
          title="Pressure"
          unitLabel={units === "imperial" ? "inHg" : "hPa"}
          lines={pressureSeries}
          start={start}
          end={end}
          cursor={cursor}
          onCursor={setCursor}
          ariaLabel="Forecast mean sea level pressure and measured station pressure"
          timezone={intel.place.timezone}
          now={now}
        />
        <MetricChart
          title="Humidity"
          unitLabel="%"
          lines={[
            {
              label: "Forecast",
              color: "#7fd6e8",
              points: seriesFromForecast(hourly, "relative_humidity_pct"),
            },
            {
              label: "Observed",
              color: "#f6c177",
              points: seriesFromObservations(
                observations,
                "relative_humidity_pct",
              ),
            },
          ]}
          start={start}
          end={end}
          cursor={cursor}
          onCursor={setCursor}
          includeZero
          fixedDomain={[0, 100]}
          ariaLabel="Forecast and measured relative humidity"
          timezone={intel.place.timezone}
          now={now}
        />
        <MetricChart
          title="Cloud cover"
          unitLabel="%"
          lines={[
            {
              label: "Forecast",
              color: "#b3c7d9",
              kind: "area",
              points: seriesFromForecast(hourly, "cloud_cover_pct"),
            },
          ]}
          start={start}
          end={end}
          cursor={cursor}
          onCursor={setCursor}
          includeZero
          fixedDomain={[0, 100]}
          ariaLabel="Forecast cloud cover"
          timezone={intel.place.timezone}
          now={now}
        />
      </div>
      <p className="storm-note">
        Lines break where the provider has no value. Dashed lines are model
        values such as apparent temperature or gusts; dots before “now” are
        measured station observations, not interpolated forecast points.
        {sun?.sunrise_local
          ? ` Sunrise ${sun.sunrise_local}, sunset ${sun.sunset_local} (local).`
          : " Sunrise and sunset are unavailable for this run."}
      </p>
    </div>
  );
}

function speedTextShort(kmh: number | null | undefined, units: StormUnits) {
  const value = speed(kmh, units);
  return value == null
    ? "—"
    : `${value.toFixed(0)} ${units === "imperial" ? "mph" : "km/h"}`;
}
