import { useEffect, useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Plane,
  Radio,
  Search,
  ShieldQuestion,
  Signal,
} from "lucide-react";
import { navigate } from "../../navigation";
import { useSkyline } from "./api";
import {
  formatAge,
  useAirportPreferences,
  useAirportTraffic,
  useAirportTrafficHistory,
  utcDateTime,
  type AirportTrafficHistory,
  type NearbyAircraft,
} from "./airportData";

type SortKey = "callsign" | "distance" | "altitude" | "speed" | "age";

function distribution(
  aircraft: NearbyAircraft[],
  value: (row: NearbyAircraft) => number | null,
  bands: { label: string; test: (amount: number) => boolean }[],
) {
  return bands.map((band) => ({
    label: band.label,
    count: aircraft.filter((row) => {
      const amount = value(row);
      return amount != null && band.test(amount);
    }).length,
  }));
}

function Distribution({
  title,
  unit,
  rows,
  unknown,
}: {
  title: string;
  unit: string;
  rows: { label: string; count: number }[];
  unknown: number;
}) {
  const total = rows.reduce((sum, row) => sum + row.count, unknown);
  return (
    <div className="airport-distribution">
      <h4>
        {title} <small>{unit}</small>
      </h4>
      {rows.map((row) => (
        <span key={row.label}>
          {row.label}
          <b>{row.count}</b>
        </span>
      ))}
      <span>
        Unknown
        <b>{unknown}</b>
      </span>
      <span className="airport-distribution-total">
        In snapshot<b>{total}</b>
      </span>
    </div>
  );
}
function compare(a: NearbyAircraft, b: NearbyAircraft, key: SortKey) {
  const value = (row: NearbyAircraft) =>
    key === "callsign"
      ? (row.callsign || row.identifier).toLowerCase()
      : key === "distance"
        ? row.distance_nm
        : key === "altitude"
          ? (row.barometric_altitude_m ?? -Infinity)
          : key === "speed"
            ? (row.ground_speed_mps ?? -Infinity)
            : -row.age_seconds;
  const left = value(a);
  const right = value(b);
  if (typeof left === "string" && typeof right === "string")
    return left.localeCompare(right);
  return Number(left) - Number(right);
}

function HistoryChart({ history }: { history: AirportTrafficHistory }) {
  const byBucket = new Map(
    history.points.map((point) => [Date.parse(point.bucket), point]),
  );
  const [end, setEnd] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setEnd(Date.now()), 60_000);
    return () => clearInterval(timer);
  }, []);
  const start = end - history.hours * 3_600_000;
  const bucketMs = history.bucket_seconds * 1000;
  const slots = Math.ceil((end - start) / bucketMs);
  const rows = Array.from({ length: slots }, (_, index) => {
    const bucket = start + index * bucketMs;
    return {
      bucket,
      point: byBucket.get(Math.floor(bucket / bucketMs) * bucketMs),
    };
  });
  const peak = Math.max(
    1,
    ...history.points.map(
      (point) =>
        point.airborne_aircraft +
        point.ground_aircraft +
        point.ground_unknown_aircraft,
    ),
  );
  const width = 560;
  const height = 150;
  const left = 8;
  const right = 8;
  const top = 8;
  const bottom = 20;
  const band = (width - left - right) / Math.max(1, slots);
  const y = (value: number) =>
    height - bottom - (value / peak) * (height - top - bottom);
  return (
    <>
      <svg
        className="airport-chart"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={
          "Observed airport-area aircraft per hour over " +
          history.hours +
          " hours, peak " +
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
        {rows.map(({ bucket, point }, index) => {
          if (!point) return null;
          const airborne = point.airborne_aircraft;
          const ground = point.ground_aircraft + point.ground_unknown_aircraft;
          const x = left + index * band + 1;
          return (
            <g key={bucket}>
              <rect
                x={x}
                y={y(airborne + ground)}
                width={Math.max(1.5, band - 2)}
                height={Math.max(0, y(airborne) - y(airborne + ground))}
                fill="#f4bd72"
                opacity="0.85"
              />
              <rect
                x={x}
                y={y(airborne)}
                width={Math.max(1.5, band - 2)}
                height={Math.max(0, y(0) - y(airborne))}
                fill="#83d7e4"
                opacity="0.85"
              />
            </g>
          );
        })}
      </svg>
      <p className="history-legend">
        <span className="history-key" style={{ color: "#83d7e4" }}>
          Airborne aircraft
        </span>
        <span className="history-key" style={{ color: "#f4bd72" }}>
          Ground + unknown status
        </span>
        <span>
          {history.points.length} populated hourly buckets ·{" "}
          {history.empty_buckets} missing
        </span>
      </p>
      <p className="airport-footnote">
        Empty buckets mean no stored collection coverage, not zero traffic.
        Overlapping monitoring regions are deduplicated by aircraft identifier.
      </p>
    </>
  );
}

function NearbyTable({
  aircraft,
  radiusNm,
}: {
  aircraft: NearbyAircraft[];
  radiusNm: number;
}) {
  const selected = useSkyline((state) => state.selected);
  const [query, setQuery] = useState("");
  const [ground, setGround] = useState("");
  const [sort, setSort] = useState<SortKey>("distance");
  const [direction, setDirection] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(0);
  const rows = useMemo(() => {
    const term = query.trim().toUpperCase();
    return aircraft
      .filter(
        (row) =>
          (!term ||
            row.identifier.toUpperCase().includes(term) ||
            (row.callsign ?? "").toUpperCase().includes(term) ||
            (row.aircraft_type ?? "").toUpperCase().includes(term)) &&
          (!ground ||
            (ground === "unknown"
              ? row.on_ground === null
              : String(row.on_ground) === ground)),
      )
      .sort((a, b) => {
        const result = compare(a, b, sort);
        return direction === "asc" ? result : -result;
      });
  }, [aircraft, query, ground, sort, direction]);
  const safePage = Math.min(page, Math.max(0, Math.ceil(rows.length / 20) - 1));
  const detail = rows.find((row) => row.identifier === selected);
  function choose(key: SortKey) {
    if (key === sort) setDirection(direction === "asc" ? "desc" : "asc");
    else {
      setSort(key);
      setDirection("asc");
    }
    setPage(0);
  }
  const columns: { key: SortKey | null; label: string }[] = [
    { key: "callsign", label: "Aircraft" },
    { key: null, label: "Type" },
    { key: "distance", label: "Distance" },
    { key: "altitude", label: "Altitude" },
    { key: "speed", label: "Speed" },
    { key: null, label: "Track" },
    { key: null, label: "Status" },
    { key: "age", label: "Age" },
  ];
  return (
    <>
      <div className="airport-controls">
        <label>
          Search nearby aircraft
          <span className="airport-search">
            <Search size={13} />
            <input
              type="search"
              value={query}
              maxLength={32}
              onChange={(event) => {
                setQuery(event.target.value);
                setPage(0);
              }}
              placeholder="Callsign, identifier or type"
            />
          </span>
        </label>
        <label>
          Ground status
          <select
            value={ground}
            onChange={(event) => {
              setGround(event.target.value);
              setPage(0);
            }}
          >
            <option value="">All observed</option>
            <option value="false">Airborne</option>
            <option value="true">Ground</option>
            <option value="unknown">Unknown</option>
          </select>
        </label>
      </div>
      <p className="airport-footnote">
        Aircraft are reported within {radiusNm} NM of the airport reference
        point. A nearby aircraft is not necessarily arriving at or departing
        from this airport; overflights and other airports are possible.
      </p>
      {rows.length === 0 ? (
        <p>No stored nearby aircraft match these filters.</p>
      ) : (
        <>
          <div className="airport-table-wrap">
            <table className="airport-table">
              <caption>
                {rows.length} nearby observed aircraft · click a row to sync the
                SKYLINE selection
              </caption>
              <thead>
                <tr>
                  {columns.map((column) => (
                    <th key={column.label} scope="col">
                      {column.key ? (
                        <button onClick={() => choose(column.key!)}>
                          {column.label}
                          {sort === column.key ? (
                            direction === "asc" ? (
                              <ArrowUp size={11} />
                            ) : (
                              <ArrowDown size={11} />
                            )
                          ) : null}
                        </button>
                      ) : (
                        column.label
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.slice(safePage * 20, safePage * 20 + 20).map((row) => (
                  <tr
                    key={row.identifier}
                    aria-selected={selected === row.identifier}
                    className={row.stale ? "stale" : ""}
                    onClick={() =>
                      useSkyline.getState().set({ selected: row.identifier })
                    }
                  >
                    <th scope="row">
                      {row.callsign || row.identifier}
                      {row.callsign ? (
                        <small className="airport-aircraft-ident">
                          {row.identifier}
                        </small>
                      ) : null}
                    </th>
                    <td>{row.aircraft_type ?? "Unavailable"}</td>
                    <td>{row.distance_nm.toFixed(2)} NM</td>
                    <td>
                      {row.barometric_altitude_m == null
                        ? "—"
                        : row.barometric_altitude_m.toFixed(0) + " m"}
                    </td>
                    <td>
                      {row.ground_speed_mps == null
                        ? "—"
                        : row.ground_speed_mps.toFixed(1) + " m/s"}
                    </td>
                    <td>
                      {row.ground_track_deg == null
                        ? "—"
                        : row.ground_track_deg.toFixed(0) + "°"}
                    </td>
                    <td>
                      {row.on_ground === null
                        ? "Unknown"
                        : row.on_ground
                          ? "Ground"
                          : "Airborne"}
                      {row.stale ? " · stale" : ""}
                    </td>
                    <td>{formatAge(row.age_seconds)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="airport-pager">
            <button
              className="tool-button"
              disabled={safePage === 0}
              onClick={() => setPage(safePage - 1)}
            >
              Previous
            </button>
            <span>
              Page {safePage + 1} of {Math.max(1, Math.ceil(rows.length / 20))}
            </span>
            <button
              className="tool-button"
              disabled={(safePage + 1) * 20 >= rows.length}
              onClick={() => setPage(safePage + 1)}
            >
              Next
            </button>
          </div>
          {detail ? (
            <div className="airport-aircraft-detail">
              <h4>
                <Plane size={14} /> {detail.callsign || detail.identifier}
              </h4>
              <p>
                {detail.aircraft_type ?? "Type unavailable"} ·{" "}
                {detail.distance_nm.toFixed(2)} NM from the airport · observed{" "}
                {formatAge(detail.age_seconds)}
              </p>
              <button
                className="tool-button"
                onClick={() => navigate("/skyline")}
              >
                Open aircraft in radar inspector
              </button>
            </div>
          ) : null}
        </>
      )}
    </>
  );
}

export default function AirportTraffic({ icao }: { icao: string }) {
  const radius = useAirportPreferences((state) => state.radiusNm);
  const set = useAirportPreferences((state) => state.set);
  const traffic = useAirportTraffic(icao, radius);
  const history = useAirportTrafficHistory(icao, radius);
  if (traffic.isError) return <p>Airport traffic unavailable.</p>;
  if (traffic.isPending) return <p role="status">Loading nearby traffic…</p>;
  const data = traffic.data;
  const altitudeBands = distribution(
    data.aircraft,
    (row) => row.barometric_altitude_m,
    [
      { label: "Below 500 m", test: (value) => value < 500 },
      { label: "500–2,000 m", test: (value) => value >= 500 && value < 2000 },
      {
        label: "2,000–8,000 m",
        test: (value) => value >= 2000 && value < 8000,
      },
      { label: "8,000 m and above", test: (value) => value >= 8000 },
    ],
  );
  const speedBands = distribution(
    data.aircraft,
    (row) => row.ground_speed_mps,
    [
      { label: "Below 50 m/s", test: (value) => value < 50 },
      { label: "50–150 m/s", test: (value) => value >= 50 && value < 150 },
      { label: "150 m/s and above", test: (value) => value >= 150 },
    ],
  );
  const altitudeUnknown = data.aircraft.filter(
    (row) => row.barometric_altitude_m == null,
  ).length;
  const speedUnknown = data.aircraft.filter(
    (row) => row.ground_speed_mps == null,
  ).length;
  return (
    <>
      <div className="airport-controls">
        <label>
          Observation radius
          <select
            value={radius}
            onChange={(event) => set({ radiusNm: Number(event.target.value) })}
          >
            {[5, 10, 25, 50].map((value) => (
              <option key={value} value={value}>
                {value} NM
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="airport-summary-stats traffic-stats">
        <span>
          <b>Unique observed</b>
          {data.summary.total}
        </span>
        <span>
          <b>Airborne</b>
          {data.summary.airborne}
        </span>
        <span>
          <b>Ground</b>
          {data.summary.on_ground}
        </span>
        <span>
          <b>Status unknown</b>
          {data.summary.ground_status_unknown}
        </span>
        <span>
          <b>Fresh / stale</b>
          {data.summary.fresh} / {data.summary.stale}
        </span>
        <span>
          <b>Stored observations</b>
          {data.summary.observation_count}
        </span>
      </div>
      <p>
        Observed {utcDateTime(data.summary.first_observed_at)} –{" "}
        {utcDateTime(data.summary.last_observed_at)} UTC ·{" "}
        {data.coverage.monitored_regions} monitored regions ·{" "}
        {data.coverage.poll_interval_seconds} s aircraft collection interval.
      </p>
      <div className="airport-distributions">
        <Distribution
          title="Altitude distribution"
          unit="barometric"
          rows={altitudeBands}
          unknown={altitudeUnknown}
        />
        <Distribution
          title="Speed distribution"
          unit="ground speed"
          rows={speedBands}
          unknown={speedUnknown}
        />
      </div>
      <p className="airport-footnote">
        Snapshot distributions cover the current nearby list, not historical
        traffic. Barometric altitude and ground speed are shown as reported.
      </p>
      <NearbyTable aircraft={data.aircraft} radiusNm={radius} />
      <h3>
        <Signal size={15} /> Observed traffic history
      </h3>
      {history.isError ? (
        <p>Traffic history unavailable.</p>
      ) : history.isPending ? (
        <p role="status">Loading observed traffic history…</p>
      ) : history.data.points.length === 0 ? (
        <p>
          No stored airport-area observations in the last {history.data.hours}{" "}
          h. A gap indicates missing collection coverage, not zero traffic.
        </p>
      ) : (
        <HistoryChart history={history.data} />
      )}
      <details>
        <summary>Coverage and aggregation method</summary>
        <dl className="airport-fields">
          <div>
            <dt>Last aircraft collection attempt</dt>
            <dd>{utcDateTime(data.coverage.last_attempt_at)}</dd>
          </div>
          <div>
            <dt>Last successful collection</dt>
            <dd>{utcDateTime(data.coverage.last_success_at)}</dd>
          </div>
          <div>
            <dt>Distinct aircraft in stored window</dt>
            <dd>{data.coverage.distinct_aircraft}</dd>
          </div>
          <div>
            <dt>Stored positions in radius</dt>
            <dd>{data.coverage.observation_count}</dd>
          </div>
        </dl>
        {history.data ? <p>{history.data.methodology}</p> : null}
        <p className="airport-footnote">
          These are observed receiver positions, not official airport traffic,
          passenger volumes, or arrival and departure counts.
        </p>
      </details>
      <div className="airport-attribution">
        <Radio size={13} /> {data.attribution}
      </div>
      <p className="airport-footnote">
        <ShieldQuestion size={13} /> Estimated aircraft motion is never used in
        these counts.
      </p>
    </>
  );
}
