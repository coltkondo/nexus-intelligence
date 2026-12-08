import { AlertTriangle, Navigation, Ruler, Wind } from "lucide-react";
import {
  formatAge,
  useAirportRunways,
  useAirportPreferences,
  useRunwayInference,
  utcDateTime,
  windText,
  type Runway,
  type RunwayWind,
  type Runways,
} from "./airportData";

function polar(bearing: number, radius: number) {
  const radians = (bearing * Math.PI) / 180;
  return {
    x: 100 + radius * Math.sin(radians),
    y: 100 - radius * Math.cos(radians),
  };
}

function WindCompass({ runways }: { runways: Runways }) {
  const wind = runways;
  const speed = wind.wind_speed_kt;
  const direction = wind.wind_direction_deg;
  const from =
    direction == null || speed == null || speed === 0 || wind.variable
      ? null
      : polar(direction, 82);
  const to =
    direction == null || speed == null || speed === 0 || wind.variable
      ? null
      : polar(direction, 18);
  const variableArc =
    wind.variable && wind.wind_speed_kt != null && wind.wind_speed_kt > 0;
  return (
    <figure className="wind-compass">
      <svg
        viewBox="0 0 200 200"
        role="img"
        aria-label="True-reference wind compass with runway orientations"
      >
        <circle
          cx="100"
          cy="100"
          r="88"
          fill="none"
          stroke="#273646"
          strokeWidth="1.5"
        />
        <circle
          cx="100"
          cy="100"
          r="62"
          fill="none"
          stroke="#1b2a38"
          strokeWidth="1"
        />
        {[0, 90, 180, 270].map((bearing) => (
          <text
            key={bearing}
            x={polar(bearing, 78).x}
            y={polar(bearing, 78).y + 4}
            textAnchor="middle"
            className="compass-label"
          >
            {bearing === 0
              ? "N"
              : bearing === 90
                ? "E"
                : bearing === 180
                  ? "S"
                  : "W"}
          </text>
        ))}
        {runways.runways.flatMap((runway) =>
          runway.wind.map((end) => {
            const heading = end.heading_true_deg;
            const start = polar(heading + 180, 52);
            const finish = polar(heading, 52);
            return (
              <line
                key={end.runway_id + end.runway_end}
                x1={start.x}
                y1={start.y}
                x2={finish.x}
                y2={finish.y}
                stroke={runway.closed ? "#5d6b7a" : "#c9d6e2"}
                strokeWidth={runway.closed ? 1.5 : 3}
                strokeLinecap="round"
              />
            );
          }),
        )}
        {from && to ? (
          <>
            <line
              x1={from.x}
              y1={from.y}
              x2={to.x}
              y2={to.y}
              stroke="#83d7e4"
              strokeWidth="3"
            />
            <circle cx={from.x} cy={from.y} r="4" fill="#83d7e4" />
            <polygon
              points={`${to.x},${to.y - 6} ${to.x - 5},${to.y + 6} ${to.x + 5},${to.y + 6}`}
              fill="#83d7e4"
              transform={`rotate(${(direction ?? 0) + 180} ${to.x} ${to.y})`}
            />
          </>
        ) : speed === 0 ? (
          <circle cx="100" cy="100" r="6" fill="#83d7e4" />
        ) : variableArc ? (
          <circle
            cx="100"
            cy="100"
            r="62"
            fill="none"
            stroke="#f4bd72"
            strokeDasharray="4 3"
          />
        ) : null}
        <circle cx="100" cy="100" r="3" fill="#e9f1f7" />
      </svg>
      <figcaption>
        <strong>
          {windText(
            wind.wind_direction_deg,
            wind.wind_speed_kt,
            wind.wind_gust_kt,
            wind.calm,
            wind.variable,
          )}
        </strong>
        <span>True north reference · runway true headings</span>
        {wind.observation_time ? (
          <span>Observed {utcDateTime(wind.observation_time)} UTC</span>
        ) : (
          <span>No observation available</span>
        )}
      </figcaption>
    </figure>
  );
}

function componentText(end: RunwayWind) {
  if (!end.available) {
    const reason = end.reason?.replaceAll("_", " ") ?? "unavailable";
    return { head: "—", cross: "—", gust: "—", note: reason };
  }
  if (end.calm)
    return { head: "Calm", cross: "Calm", gust: "—", note: "Calm wind" };
  if (end.headwind_kt == null || end.crosswind_kt == null)
    return { head: "—", cross: "—", gust: "—", note: "Direction unavailable" };
  const head =
    end.headwind_kt > 0
      ? "Headwind " + end.headwind_kt.toFixed(1) + " kt"
      : end.headwind_kt < 0
        ? "Tailwind " + Math.abs(end.headwind_kt).toFixed(1) + " kt"
        : "No head/tail component";
  const cross =
    end.crosswind_kt === 0
      ? "0.0 kt"
      : Math.abs(end.crosswind_kt).toFixed(1) +
        " kt from " +
        (end.crosswind_side ?? (end.crosswind_kt > 0 ? "right" : "left"));
  const gust =
    end.gust_crosswind_kt == null
      ? "—"
      : Math.abs(end.gust_crosswind_kt).toFixed(1) +
        " kt " +
        (end.gust_crosswind_kt > 0
          ? "right"
          : end.gust_crosswind_kt < 0
            ? "left"
            : "");
  return { head, cross, gust, note: "" };
}

function RunwayTable({
  runways,
  selected,
  onSelect,
}: {
  runways: Runway[];
  selected: number | null;
  onSelect: (id: number) => void;
}) {
  return (
    <div className="airport-table-wrap">
      <table className="airport-table">
        <caption>
          Published runway metadata and true-heading wind components
        </caption>
        <thead>
          <tr>
            <th scope="col">Runway</th>
            <th scope="col">Length</th>
            <th scope="col">Width</th>
            <th scope="col">Surface</th>
            <th scope="col">Lighted</th>
            <th scope="col">Published status</th>
            <th scope="col">Geometry</th>
          </tr>
        </thead>
        <tbody>
          {runways.map((runway) => (
            <tr
              key={runway.id}
              aria-selected={runway.id === selected}
              className={runway.closed ? "closed" : ""}
              onClick={() => onSelect(runway.id)}
            >
              <th scope="row">{runway.designation}</th>
              <td>
                {runway.length_m == null
                  ? "Unavailable"
                  : runway.length_m.toFixed(0) + " m"}
              </td>
              <td>
                {runway.width_m == null
                  ? "Unavailable"
                  : runway.width_m.toFixed(1) + " m"}
              </td>
              <td>{runway.surface ?? "Unavailable"}</td>
              <td>{runway.lighted ? "Yes" : "No"}</td>
              <td>
                {runway.closed ? (
                  <span className="source-state warning">
                    Closed in reference
                  </span>
                ) : (
                  "Open in reference"
                )}
              </td>
              <td>
                {runway.geometry_available
                  ? "Validated endpoints"
                  : "Unavailable"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ComponentsTable({ runways }: { runways: Runway[] }) {
  const ends = runways.flatMap((runway) => runway.wind);
  return (
    <div className="airport-table-wrap">
      <table className="airport-table">
        <caption>
          Wind components by runway end · descriptive only, not a runway
          selection
        </caption>
        <thead>
          <tr>
            <th scope="col">Runway end</th>
            <th scope="col">True heading</th>
            <th scope="col">Head / tail</th>
            <th scope="col">Crosswind</th>
            <th scope="col">Gust crosswind</th>
            <th scope="col">Notes</th>
          </tr>
        </thead>
        <tbody>
          {ends.map((end) => {
            const text = componentText(end);
            return (
              <tr key={end.runway_id + end.runway_end}>
                <th scope="row">{end.runway_end}</th>
                <td>{end.heading_true_deg.toFixed(0)}° true</td>
                <td>{text.head}</td>
                <td>{text.cross}</td>
                <td>{text.gust}</td>
                <td>{text.note}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Inference({ icao }: { icao: string }) {
  const inference = useRunwayInference(icao);
  const data = inference.data;
  return (
    <section className="airport-inference">
      <h3>
        <Navigation size={15} /> Experimental observed-track inference
      </h3>
      <p className="airport-experimental">
        Experimental observed-track inference — not official runway status.
      </p>
      {inference.isError ? (
        <p>Runway inference unavailable.</p>
      ) : !data ? (
        <p role="status">Analysing confirmed observations…</p>
      ) : (
        <>
          <div className="inference-summary">
            <span className={"inference-quality " + data.evidence_quality}>
              {data.evidence_quality === "insufficient"
                ? "Insufficient evidence"
                : data.evidence_quality[0].toUpperCase() +
                  data.evidence_quality.slice(1) +
                  " evidence"}
            </span>
            <span>
              {data.observations_considered} confirmed observations ·{" "}
              {data.window.hours} h window · {data.radius_nm} NM
            </span>
            <span>Methodology {data.methodology_version}</span>
          </div>
          <p>{data.explanation}</p>
          {data.insufficient_reason ? (
            <p className="airport-warning">
              <AlertTriangle size={14} /> {data.insufficient_reason}
            </p>
          ) : null}
          {data.candidates.length ? (
            <div className="airport-table-wrap">
              <table className="airport-table">
                <caption>Candidate runway ends, strongest first</caption>
                <thead>
                  <tr>
                    <th scope="col">Runway end</th>
                    <th scope="col">Evidence</th>
                    <th scope="col">Observations</th>
                    <th scope="col">Aircraft</th>
                    <th scope="col">Coverage</th>
                    <th scope="col">Alignment</th>
                    <th scope="col">Centreline</th>
                  </tr>
                </thead>
                <tbody>
                  {data.candidates.map((candidate) => (
                    <tr key={candidate.runway_id + candidate.runway_end}>
                      <th scope="row">{candidate.runway_end}</th>
                      <td>
                        <span
                          className={
                            "inference-quality " + candidate.evidence_quality
                          }
                        >
                          {candidate.evidence_quality}
                        </span>
                      </td>
                      <td>{candidate.supporting_observations}</td>
                      <td>{candidate.distinct_aircraft}</td>
                      <td>
                        {Math.round(candidate.temporal_coverage_seconds / 60)}{" "}
                        min
                      </td>
                      <td>{candidate.median_alignment_deg.toFixed(1)}°</td>
                      <td>{candidate.median_cross_track_m.toFixed(0)} m</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {data.ambiguity.ambiguous ? (
            <p className="airport-warning">
              <AlertTriangle size={14} /> Ambiguous:{" "}
              {data.ambiguity.candidate_runways.join(", ")}.
              {data.ambiguity.note}
            </p>
          ) : null}
          <dl className="airport-fields">
            <div>
              <dt>Directional inference</dt>
              <dd>
                {data.directional_inference.supported
                  ? "Supported by observation cadence"
                  : (data.directional_inference.reason ??
                    "Not supported by observation cadence")}
              </dd>
            </div>
            <div>
              <dt>Observation cadence</dt>
              <dd>
                {data.observation_cadence.median_gap_seconds == null
                  ? "Unavailable"
                  : data.observation_cadence.median_gap_seconds +
                    " s median gap"}
              </dd>
            </div>
            <div>
              <dt>Ground observations excluded</dt>
              <dd>
                {data.excluded_ground_observations +
                  (data.conflicts.ground_observations_excluded ?? 0)}
              </dd>
            </div>
            <div>
              <dt>Closed runways</dt>
              <dd>{data.closed_runways.join(", ") || "None in reference"}</dd>
            </div>
            <div>
              <dt>Conflicting evidence</dt>
              <dd>
                {Object.entries(data.conflicts)
                  .filter(([, count]) => count > 0)
                  .map(
                    ([key, count]) => key.replaceAll("_", " ") + ": " + count,
                  )
                  .join(" · ") || "None recorded"}
              </dd>
            </div>
          </dl>
          <details>
            <summary>Methodology and limitations</summary>
            <ul>
              <li>
                Only confirmed stored airborne fixes are considered. Client
                motion estimates, interpolated paths and fabricated positions
                are excluded.
              </li>
              <li>
                Support requires multiple observations from more than one
                aircraft, geodesic proximity to the runway centreline and
                thresholds, matching true ground track, plausible height above
                the surveyed airport elevation, and temporal consistency.
              </li>
              <li>
                Barometric altitude is treated as approximate; missing altitude
                or incompatible references reduce or reject evidence.
              </li>
              <li>
                Parallel and intersecting runways can produce ambiguity. The
                system does not arbitrarily choose one.
              </li>
              <li>
                Evidence labels are qualitative, not calibrated probabilities. A
                ten-minute provider cadence may make directional inference
                impossible.
              </li>
              <li>
                Nearby aircraft may be overflights or belong to another airport;
                wind direction is never used as evidence of runway use.
              </li>
            </ul>
          </details>
        </>
      )}
    </section>
  );
}

export default function RunwayPanel({ icao }: { icao: string }) {
  const runways = useAirportRunways(icao);
  const selected = useAirportPreferences((state) => state.selectedRunway);
  const set = useAirportPreferences((state) => state.set);
  if (runways.isError)
    return <p>Published runway reference data unavailable for this airport.</p>;
  if (runways.isPending) return <p role="status">Loading runway reference…</p>;
  const data = runways.data;
  return (
    <>
      <div className="wind-header">
        <WindCompass runways={data} />
        <div>
          <h3>
            <Wind size={15} /> Wind components
          </h3>
          <p>
            Components use the reported true wind direction and published true
            runway headings. Runway designators are magnetic and are never
            compared with true wind directions.
          </p>
          <p>
            Observation age:{" "}
            {data.observation_age_seconds == null
              ? "no observation"
              : formatAge(data.observation_age_seconds)}
          </p>
          <p className="airport-footnote">
            Positive crosswind is from the right. Gust components are calculated
            from the reported gust speed separately from the sustained wind.
            This is not an operational suitability assessment.
          </p>
        </div>
      </div>
      <div className="airport-subsection-head">
        <h3>
          <Ruler size={15} /> Published runways
        </h3>
        <span>
          {data.runways.length} published ·{" "}
          {data.runways.filter((runway) => runway.geometry_available).length}{" "}
          with geometry
        </span>
      </div>
      <RunwayTable
        runways={data.runways}
        selected={selected}
        onSelect={(id) => set({ selectedRunway: selected === id ? null : id })}
      />
      <ComponentsTable runways={data.runways} />
      <ul className="airport-notes">
        {data.notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
      <Inference icao={icao} />
    </>
  );
}
