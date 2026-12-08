import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  MapPin,
  Plane,
  Radar,
  RefreshCw,
  Star,
} from "lucide-react";
import { RouteLink } from "../../workspace/RouteLink";
import { navigate, usePath } from "../../navigation";
import { useWorkspace } from "../map/store";
import {
  categoryColor,
  categoryLabel,
  comparisonRow,
  formatAge,
  freshnessLabel,
  sortComparison,
  statusTone,
  useAirportPreferences,
  useAirports,
  useAviationSources,
  windText,
  type AirportCondition,
  type ComparisonKey,
} from "./airportData";
import AirportDetail from "./AirportDetail";

const MapPanel = lazy(() => import("../map/MapPanel"));

function CategoryChip({ category }: { category: string | null }) {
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

function AirportCard({
  airport,
  selected,
  favorite,
  onSelect,
  onFavorite,
}: {
  airport: AirportCondition;
  selected: boolean;
  favorite: boolean;
  onSelect: () => void;
  onFavorite: () => void;
}) {
  const weather = airport.weather;
  return (
    <article
      className={`airport-card${selected ? " selected" : ""}`}
      aria-current={selected ? "true" : undefined}
    >
      <button className="airport-card-main" onClick={onSelect}>
        <span className="airport-card-code">
          {airport.icao}
          {airport.iata ? <small>{airport.iata}</small> : null}
        </span>
        <span className="airport-card-name">{airport.name}</span>
        <span className="airport-card-meta">
          <CategoryChip category={weather?.flight_category ?? null} />
          <span className={`airport-fresh ${airport.freshness}`}>
            {weather
              ? freshnessLabel(airport.freshness) +
                " · " +
                formatAge(airport.age_seconds)
              : "No observation"}
          </span>
        </span>
        <span className="airport-card-stats">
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
            {weather?.visibility_sm != null
              ? (weather.visibility_qualifier === "greater_than"
                  ? ">"
                  : weather.visibility_qualifier === "less_than"
                    ? "<"
                    : "") +
                weather.visibility_sm.toFixed(
                  weather.visibility_sm < 10 ? 1 : 0,
                ) +
                " SM"
              : "Unavailable"}
          </span>
          <span>
            <b>Observed nearby</b>
            {airport.nearby_aircraft ?? "—"} aircraft ·{" "}
            {airport.nearby_radius_nm} NM
          </span>
        </span>
      </button>
      <button
        className="airport-favorite"
        aria-label={
          favorite
            ? "Remove " + airport.icao + " from favorites"
            : "Add " + airport.icao + " to favorites"
        }
        aria-pressed={favorite}
        onClick={onFavorite}
      >
        <Star size={15} fill={favorite ? "currentColor" : "none"} />
      </button>
    </article>
  );
}

const columns: { key: ComparisonKey; label: string; unit?: string }[] = [
  { key: "icao", label: "Airport" },
  { key: "category", label: "Category" },
  { key: "ageSeconds", label: "Obs. age" },
  { key: "windSpeed", label: "Wind", unit: "kt" },
  { key: "gust", label: "Gust", unit: "kt" },
  { key: "visibility", label: "Visibility", unit: "SM" },
  { key: "ceiling", label: "Ceiling", unit: "ft" },
  { key: "temperature", label: "Temp.", unit: "°C" },
  { key: "nearby", label: "Nearby" },
  { key: "forecast", label: "TAF" },
];

function ComparisonTable({
  airports,
  selected,
  onSelect,
}: {
  airports: AirportCondition[];
  selected: string | null;
  onSelect: (icao: string) => void;
}) {
  const [sort, setSort] = useState<{
    key: ComparisonKey;
    direction: "asc" | "desc";
  }>({ key: "icao", direction: "asc" });
  const rows = useMemo(
    () => sortComparison(airports.map(comparisonRow), sort.key, sort.direction),
    [airports, sort],
  );
  function choose(key: ComparisonKey) {
    setSort((current) =>
      current.key === key
        ? { key, direction: current.direction === "asc" ? "desc" : "asc" }
        : { key, direction: "asc" },
    );
  }
  return (
    <div className="airport-comparison" tabIndex={0}>
      <table>
        <caption>Airport comparison · sortable</caption>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key} scope="col">
                <button
                  onClick={() => choose(column.key)}
                  aria-label={
                    "Sort by " +
                    column.label +
                    (sort.key === column.key
                      ? sort.direction === "asc"
                        ? ", descending"
                        : ", ascending"
                      : "")
                  }
                >
                  {column.label}
                  {column.unit ? <small> {column.unit}</small> : null}
                  {sort.key === column.key ? (
                    sort.direction === "asc" ? (
                      <ArrowUp size={11} />
                    ) : (
                      <ArrowDown size={11} />
                    )
                  ) : null}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const airport = airports.find((item) => item.icao === row.icao)!;
            return (
              <tr
                key={row.icao}
                aria-selected={selected === row.icao}
                className={
                  row.freshness === "stale"
                    ? "stale"
                    : row.freshness === "unknown"
                      ? "unknown"
                      : ""
                }
                onClick={() => onSelect(row.icao)}
              >
                <th scope="row">
                  {row.icao}
                  <small> {airport.iata ?? ""}</small>
                </th>
                <td>
                  <CategoryChip category={row.category} />
                </td>
                <td>{formatAge(row.ageSeconds)}</td>
                <td>
                  {row.windSpeed == null ? "—" : row.windSpeed.toFixed(0)}
                </td>
                <td>{row.gust == null ? "—" : row.gust.toFixed(0)}</td>
                <td>
                  {row.visibility == null
                    ? "—"
                    : row.visibility.toFixed(row.visibility < 10 ? 1 : 0)}
                </td>
                <td>{row.ceiling == null ? "None" : row.ceiling}</td>
                <td>
                  {row.temperature == null ? "—" : row.temperature.toFixed(1)}
                </td>
                <td>{row.nearby ?? "—"}</td>
                <td>
                  {row.forecast
                    ? "Available"
                    : airport.forecast?.status === "expired"
                      ? "Expired"
                      : "Not stored"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="airport-footnote">
        Missing measurements are shown as an em dash, never zero. Stale rows are
        dimmed. Comparison is informational and does not rank operational
        suitability.
      </p>
    </div>
  );
}

function RadarLink() {
  return (
    <RouteLink className="airport-view-tab" href="/skyline">
      <Radar size={14} /> Radar
    </RouteLink>
  );
}

export default function Airports() {
  const list = useAirports(useAirportPreferences((state) => state.radiusNm));
  const preferences = useAirportPreferences();
  const sources = useAviationSources();
  const path = usePath();
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const pathIcao = path.split("/")[3]?.toUpperCase() || null;
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const selected = pathIcao ?? preferences.selectedAirport;
  const airports = useMemo(() => list.data?.items ?? [], [list.data]);
  const visible = favoritesOnly
    ? airports.filter((airport) => preferences.favorites.includes(airport.icao))
    : airports;
  const focusedAirport = useRef<string | null>(null);

  useEffect(() => {
    if (!airports.length) return;
    if (pathIcao) {
      const deepLinked = airports.find((airport) => airport.icao === pathIcao);
      if (deepLinked && preferences.selectedAirport !== pathIcao)
        preferences.set({
          selectedAirport: deepLinked.icao,
          lastAirport: deepLinked.icao,
        });
      return;
    }
    const current = airports.find((airport) => airport.icao === selected);
    if (current) return;
    const remembered = airports.find(
      (airport) => airport.icao === preferences.lastAirport,
    );
    const next = remembered ?? airports[0];
    preferences.set({
      selectedAirport: next.icao,
      lastAirport: next.icao,
    });
  }, [airports, selected, preferences, pathIcao]);

  useEffect(() => {
    if (!selected) {
      focusedAirport.current = null;
      return;
    }
    if (focusedAirport.current === selected) return;
    const airport = airports.find((item) => item.icao === selected);
    if (!airport) return;
    focusedAirport.current = selected;
    useWorkspace.getState().focusItem(
      {
        kind: "place",
        id: airport.icao,
        title: airport.icao,
        region: "Aviation",
        coordinates: [airport.longitude, airport.latitude],
      },
      11,
    );
  }, [selected, airports]);

  function select(icao: string) {
    preferences.set({
      selectedAirport: icao,
      lastAirport: icao,
      selectedRunway: null,
    });
    setInspectorOpen(true);
    navigate("/skyline/airports/" + icao);
  }

  return (
    <div className="airport-workspace">
      <header className="map-toolbar airport-toolbar">
        <h1>
          <Plane size={18} /> SKYLINE
          <small>Airport intelligence</small>
        </h1>
        <nav className="airport-view-tabs" aria-label="SKYLINE views">
          <RadarLink />
          <span className="airport-view-tab active">
            <MapPin size={14} /> Airports
          </span>
        </nav>
        <button
          className="tool-button"
          onClick={() => void list.refetch()}
          disabled={list.isFetching}
        >
          <RefreshCw size={14} /> Refresh airports
        </button>
      </header>

      {list.isError ? (
        <p className="airport-error" role="alert">
          Airport intelligence unavailable. The browser reads the local cache
          only; check the backend and retry.
        </p>
      ) : null}

      <div className="airport-layout">
        <aside className="airport-list" aria-label="Configured airports">
          <div className="airport-list-head">
            <h2>Regional airports</h2>
            <label className="airport-filter">
              <input
                type="checkbox"
                checked={favoritesOnly}
                onChange={(event) => setFavoritesOnly(event.target.checked)}
              />
              Favorites only
            </label>
          </div>
          <div className="airport-card-strip">
            {list.isPending ? (
              <p role="status">Loading airport conditions…</p>
            ) : visible.length === 0 ? (
              <p>
                {favoritesOnly
                  ? "No favorite airports yet. Use the star on an airport."
                  : "No configured airport reference records are available."}
              </p>
            ) : (
              visible.map((airport) => (
                <AirportCard
                  key={airport.icao}
                  airport={airport}
                  selected={airport.icao === selected}
                  favorite={preferences.favorites.includes(airport.icao)}
                  onSelect={() => select(airport.icao)}
                  onFavorite={() => preferences.toggleFavorite(airport.icao)}
                />
              ))
            )}
          </div>
          <div className="airport-layer-controls">
            <h3>Map overlays</h3>
            {(
              [
                ["weatherMarkers", "Airport weather markers"],
                ["runwayGeometry", "Runway geometry"],
                ["runwayLabels", "Runway labels"],
                ["nearbyCoverage", "Nearby-aircraft coverage"],
              ] as const
            ).map(([key, label]) => (
              <label key={key}>
                <input
                  type="checkbox"
                  checked={preferences[key]}
                  onChange={(event) =>
                    preferences.set({ [key]: event.target.checked })
                  }
                />
                {label}
              </label>
            ))}
          </div>
        </aside>

        <main className="airport-main">
          <div className="map-stage airport-map">
            <Suspense fallback={<p>Loading airport map…</p>}>
              <MapPanel onSelect={() => {}} earthquakes={[]} />
            </Suspense>
            <div className="map-legend airport-legend">
              <span className="legend-categories">
                <span>
                  <span className="category-swatch vfr" /> VFR
                </span>
                <span>
                  <span className="category-swatch mvfr" /> MVFR
                </span>
                <span>
                  <span className="category-swatch ifr" /> IFR
                </span>
                <span>
                  <span className="category-swatch lifr" /> LIFR
                </span>
              </span>
              <span className="airport-legend-note">
                Thin runway line = width unpublished. Select a marker to
                inspect.
              </span>
            </div>
          </div>
          <div className="airport-map-actions">
            <button
              className="tool-button"
              onClick={() => {
                if (!selected) return;
                const airport = airports.find((item) => item.icao === selected);
                if (airport)
                  useWorkspace.getState().focusItem(
                    {
                      kind: "place",
                      id: airport.icao,
                      title: airport.icao,
                      region: "Aviation",
                      coordinates: [airport.longitude, airport.latitude],
                    },
                    12,
                  );
              }}
              disabled={!selected}
            >
              Fit selected airport
            </button>
            <button
              className="tool-button"
              onClick={() =>
                useWorkspace.getState().choosePreset("northAmerica")
              }
            >
              Reset regional camera
            </button>
            <RouteLink className="tool-button" href="/skyline">
              Return to radar
            </RouteLink>
            <span className="airport-footnote">
              Aircraft and weather are read only from this application's local
              cache. Estimated aircraft motion is never used for airport
              analytics.
            </span>
          </div>
          <details className="airport-comparison-details" open>
            <summary>Compare configured airports · {airports.length}</summary>
            <ComparisonTable
              airports={airports}
              selected={selected}
              onSelect={select}
            />
          </details>
        </main>

        <section
          className={
            "airport-inspector" +
            ((inspectorOpen || pathIcao) && selected ? " open" : "")
          }
          aria-label="Airport inspector"
        >
          {selected ? (
            <AirportDetail
              key={selected}
              icao={selected}
              onClose={() => {
                setInspectorOpen(false);
                preferences.set({ selectedAirport: null });
                navigate("/skyline/airports");
              }}
            />
          ) : (
            <p role="status">Select an airport to open its workspace.</p>
          )}
        </section>
      </div>
      <footer
        className="airport-source-footer"
        aria-label="Airport source availability"
      >
        {sources.data ? (
          <>
            <span>
              METAR{" "}
              <b className={statusTone(sources.data.metar.state)}>
                {sources.data.metar.state}
              </b>
            </span>
            <span>
              TAF{" "}
              <b className={statusTone(sources.data.taf.state)}>
                {sources.data.taf.state}
              </b>
            </span>
            <span>
              Reference{" "}
              <b>{sources.data.reference?.version ?? "not installed"}</b>
            </span>
            <span>
              Aircraft collection{" "}
              <b>{sources.data.aircraft.poll_interval_seconds} s</b>
            </span>
            <span className="airport-footer-note">
              Browser reads the local cache only
            </span>
          </>
        ) : (
          <span>Checking source availability…</span>
        )}
      </footer>
    </div>
  );
}
