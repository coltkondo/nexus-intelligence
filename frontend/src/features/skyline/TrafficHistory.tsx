import { observedTime } from "../atlas/api";
import { useHealth, useHistory, useSkyline, type HistoryPoint } from "./api";

const classes = {
  total: "history-total",
  airborne: "history-airborne",
  on_ground: "history-ground",
} as const;

function HistoryChart({
  points,
  label,
  unit,
}: {
  points: HistoryPoint[];
  label: string;
  unit: string;
}) {
  const width = 320;
  const height = 110;
  const left = 6;
  const right = 6;
  const top = 8;
  const bottom = 18;
  const times = points.map((point) => Date.parse(point.collected_at));
  const start = times[0];
  const end = times.at(-1)!;
  const span = Math.max(1, end - start);
  const peak = Math.max(1, ...points.map((point) => point.total));
  const x = (time: number) =>
    left + ((time - start) / span) * (width - left - right);
  const y = (value: number) =>
    height - bottom - (value / peak) * (height - top - bottom);
  const spacings = times
    .slice(1)
    .map((time, index) => time - times[index])
    .sort((a, b) => a - b);
  const cadence = spacings.length
    ? spacings[Math.floor(spacings.length / 2)]
    : Infinity;
  const gap = cadence * 1.5 + 1000;
  const runs: number[][] = [];
  points.forEach((_, index) => {
    if (!index || times[index] - times[index - 1] > gap) runs.push([index]);
    else runs.at(-1)!.push(index);
  });
  const point = (time: number, value: number) =>
    x(time).toFixed(1) + " " + y(value).toFixed(1);
  const series = (key: "total" | "airborne" | "on_ground") =>
    runs.map((run, runIndex) =>
      run.length === 1 ? (
        <circle
          key={runIndex}
          cx={x(times[run[0]])}
          cy={y(points[run[0]][key])}
          r={1.6}
          className={"history-dot " + classes[key]}
        />
      ) : (
        <path
          key={runIndex}
          d={run
            .map(
              (index, position) =>
                (position ? "L" : "M") +
                point(times[index], points[index][key]),
            )
            .join(" ")}
          fill="none"
          className={classes[key]}
        />
      ),
    );
  return (
    <>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={
          "Observed aircraft counts for " +
          label +
          " across " +
          points.length +
          " " +
          unit +
          ", peak " +
          peak
        }
      >
        <line
          x1={left}
          y1={height - bottom}
          x2={width - right}
          y2={height - bottom}
          stroke="#466073"
        />
        {series("total")}
        {series("airborne")}
        {series("on_ground")}
      </svg>
      <p className="history-legend">
        <span className="history-key history-total">Total</span>
        <span className="history-key history-airborne">Airborne</span>
        <span className="history-key history-ground">Ground</span>
        <span>
          {points.length} {unit} · peak {peak}
        </span>
      </p>
      <p>
        {observedTime(points[0].collected_at)} –{" "}
        {observedTime(points.at(-1)!.collected_at)}
      </p>
    </>
  );
}

export default function TrafficHistory() {
  const region = useSkyline((state) => state.filters.region);
  const health = useHealth();
  const history = useHistory();
  const label =
    (region
      ? health.data?.regions.find((item) => item.slug === region)?.name
      : null) ??
    (region || "all monitored regions");
  const bucket = history.data?.bucket_seconds ?? null;
  const unit = bucket ? "intervals" : "stored snapshots";
  const monitored = Math.max(1, history.data?.monitored_regions ?? 1);
  const points = history.data?.points ?? [];
  const gaps = bucket
    ? points.filter((point) => point.regions < monitored).length
    : 0;
  const hours = history.data?.hours ?? 24;
  return (
    <section
      className="aviation-chart traffic-history"
      aria-label="Regional traffic history"
    >
      <h4>Regional traffic history · observed aircraft</h4>
      {history.isError ? (
        <p>
          Regional traffic history unavailable. Check your connection and
          refresh.
        </p>
      ) : history.isPending ? (
        <p role="status">Loading stored regional history…</p>
      ) : points.length === 0 ? (
        <p>
          No stored regional history in the last {hours} h for {label}. A count
          appears after each successful collection and is kept for the retention
          window.
        </p>
      ) : points.length === 1 ? (
        <p>
          One {bucket ? "interval" : "stored snapshot"} in the last {hours} h
          for {label}: {points[0].total} observed · {points[0].airborne}{" "}
          airborne · {points[0].on_ground} ground. A trend needs at least two
          collections.
        </p>
      ) : (
        <HistoryChart points={points} label={label} unit={unit} />
      )}
      {gaps > 0 && (
        <p className="warning">
          Partial coverage in {gaps} of {points.length} intervals: fewer than{" "}
          {monitored} monitored regions contributed. A dip can mean a missed
          collection rather than less traffic.
        </p>
      )}
      {history.data && (
        <p>
          {history.data.hours} h window
          {bucket ? " · combined per " + bucket + " s interval" : ""}
          {history.data.truncated ? " · newest points only" : ""} · Observed
          aircraft within receiver coverage, not complete air traffic. Gaps
          between points mean no stored collection for that time.
        </p>
      )}
    </section>
  );
}
