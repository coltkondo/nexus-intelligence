import {
  Activity,
  Clock3,
  Layers3,
  Menu,
  Monitor,
  PanelLeftClose,
  PanelLeftOpen,
  Radar,
  Radio,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { AtlasSummary, EarthquakeFilters } from "./features/atlas/Atlas";
import { observedTime, useEarthquakeSource } from "./features/atlas/api";
import type { MapItem } from "./features/map/geography";
import { useWorkspace, type MapStatus } from "./features/map/store";
import {
  formatUtc,
  useRelease,
  useSystemStatus,
  useUtcClock,
} from "./features/status/status";
import { routes, usePath } from "./navigation";
import { useHealth, useSkyline } from "./features/skyline/api";
import Skyline from "./features/skyline/Skyline";
import Storm from "./features/storm/Storm";
import CommandPalette from "./workspace/CommandPalette";
import { LayerControls, ModuleLinks, PresetList } from "./workspace/Controls";
import { Dialog } from "./workspace/Dialog";
import { EventFilters, EventList, SelectionDetails } from "./workspace/Events";
import Overview, { type OverviewSheet } from "./workspace/Overview";
import { RouteLink } from "./workspace/RouteLink";

const Airports = lazy(() => import("./features/skyline/Airports"));

type Sheet = OverviewSheet | "commands" | "modules" | "services";

const modeLabels: Record<MapStatus, string> = {
  loading: "Loading basemap",
  openfreemap: "OpenFreeMap available",
  local: "Local geography",
  fallback: "Local fallback",
  error: "Basemap unavailable",
};

function UtcClock() {
  const time = useUtcClock();
  return (
    <div className="utc-clock" aria-label="UTC clock">
      <Clock3 size={14} aria-hidden="true" />
      <time>{time}</time>
      <span>UTC</span>
    </div>
  );
}

export default function App() {
  const path = usePath();
  const atlas = path === "/atlas";
  const airports = path.startsWith("/skyline/airports");
  const skyline = path === "/skyline" || airports;
  const storm = path === "/storm";
  const showsMap = path === "/" || atlas || skyline || storm;
  const route = routes.find((item) => item.path === path);
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const sidebar = useWorkspace((state) => state.panels.sidebar);
  const wallboard = useWorkspace((state) => state.wallboard);
  const mapStatus = useWorkspace((state) => state.mapStatus);
  const demo = useWorkspace((state) => state.demo);
  const system = useSystemStatus();
  const release = useRelease();
  const earthquakes = useEarthquakeSource(showsMap && !skyline && !storm);
  const aviationHealth = useHealth(skyline);
  const sourceName = skyline ? "adsb.lol" : "USGS";
  const lastUsgsSync = skyline
    ? aviationHealth.data?.last_success_at
    : earthquakes.data?.last_success_at;
  const systemTone =
    system.status === "Services ready"
      ? "good"
      : system.status === "Checking"
        ? "neutral"
        : "warning";

  useEffect(() => {
    function shortcuts(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSheet((current) => (current === "commands" ? null : "commands"));
      }
      if (event.key === "Escape" && !sheet && wallboard)
        useWorkspace.getState().toggleWallboard();
    }
    window.addEventListener("keydown", shortcuts);
    return () => window.removeEventListener("keydown", shortcuts);
  }, [sheet, wallboard]);

  function openInspector() {
    const state = useWorkspace.getState();
    if (state.wallboard) state.toggleWallboard();
    if (window.matchMedia("(max-width: 760px)").matches) setSheet("details");
    else if (!state.panels.inspector) state.togglePanel("inspector");
  }

  function selectItem(item: MapItem) {
    useSkyline.getState().set({ selected: null, follow: false });
    useWorkspace.getState().selectItem(item);
    openInspector();
  }

  function focusItem(item: MapItem) {
    useWorkspace.getState().focusItem(item);
    setSheet(null);
  }

  return (
    <div className={`app-shell${showsMap && wallboard ? " wallboard" : ""}`}>
      <a className="skip-link" href="#workspace">
        Skip to workspace
      </a>
      <header className="topbar">
        <div className="topbar-start">
          <button
            type="button"
            className="icon-button desktop-only sidebar-toggle"
            aria-label={sidebar ? "Collapse sidebar" : "Expand sidebar"}
            title={sidebar ? "Collapse sidebar" : "Expand sidebar"}
            onClick={() => useWorkspace.getState().togglePanel("sidebar")}
          >
            {sidebar ? (
              <PanelLeftClose size={17} />
            ) : (
              <PanelLeftOpen size={17} />
            )}
          </button>
          <button
            type="button"
            className="icon-button mobile-only"
            aria-label="Open modules"
            title="Open modules"
            onClick={() => setSheet("modules")}
          >
            <Menu size={19} />
          </button>
          <RouteLink
            className="brand"
            href="/"
            aria-label="NEXUS Intelligence home"
          >
            <span className="brand-mark">
              <Radar size={21} aria-hidden="true" />
            </span>
            <strong>NEXUS</strong>
            <span>Intelligence</span>
          </RouteLink>
        </div>
        <div className="topbar-end">
          <button
            type="button"
            className="tool-button command-trigger"
            title="Command palette (Ctrl or Command + K)"
            aria-label="Command palette"
            onClick={() => setSheet("commands")}
          >
            <Search size={15} />
            <span>Commands</span>
            <kbd>Ctrl K</kbd>
          </button>
          <UtcClock />
          <button
            type="button"
            className={`tool-button system-trigger ${systemTone}`}
            aria-label={`System status, ${system.status}`}
            title="System status"
            onClick={() => setSheet("services")}
          >
            <span className="status-dot" aria-hidden="true" />
            <span className="system-text">{system.status}</span>
            <Activity className="mobile-only" size={16} aria-hidden="true" />
          </button>
          {showsMap && !storm && (
            <button
              type="button"
              className="icon-button wallboard-toggle"
              aria-label={wallboard ? "Exit wallboard" : "Wallboard mode"}
              title={wallboard ? "Exit wallboard" : "Wallboard mode"}
              aria-pressed={wallboard}
              onClick={() => useWorkspace.getState().toggleWallboard()}
            >
              {wallboard ? <X size={17} /> : <Monitor size={17} />}
            </button>
          )}
        </div>
      </header>

      <div className="app-body">
        {sidebar && (
          <aside className="sidebar" aria-label="Workspace sidebar">
            <section>
              <h2>Modules</h2>
              <ModuleLinks path={path} />
            </section>
            <section>
              <h2>Geographic presets</h2>
              <PresetList />
            </section>
            {showsMap && !storm && (
              <section>
                <h2>Map layers</h2>
                <LayerControls />
              </section>
            )}
          </aside>
        )}
        <main id="workspace" className="workspace" tabIndex={-1}>
          {path === "/storm" ? (
            <Storm />
          ) : path === "/skyline" ? (
            <Skyline />
          ) : airports ? (
            <Suspense
              fallback={<p role="status">Loading airport intelligence…</p>}
            >
              <Airports />
            </Suspense>
          ) : showsMap ? (
            <Overview
              onSelect={selectItem}
              onFocus={focusItem}
              openSheet={setSheet}
              atlas={atlas}
            />
          ) : (
            <section className="future-page">
              {route ? (
                <>
                  <route.icon size={29} aria-hidden="true" />
                  <p className="future-label">Future module</p>
                  <h1>{route.name}</h1>
                  <p>{route.description}</p>
                </>
              ) : (
                <>
                  <h1>Page not found</h1>
                  <p>Choose a module or return to the map.</p>
                </>
              )}
              <RouteLink href="/" className="tool-button">
                Return to Overview
              </RouteLink>
            </section>
          )}
        </main>
      </div>

      <footer
        className="statusbar"
        aria-label="Source availability and freshness"
      >
        {showsMap && (
          <span
            className={
              mapStatus === "fallback" || mapStatus === "error" ? "warning" : ""
            }
          >
            <Layers3 size={13} aria-hidden="true" />
            {modeLabels[mapStatus]}
          </span>
        )}
        {showsMap && storm && (
          <span title="STORM radar archive sources">
            <Radio size={13} aria-hidden="true" />
            STORM radar · archived nowCOAST / IEM frames
          </span>
        )}
        {showsMap && !storm && (
          <span
            className="atlas-sync"
            title={
              lastUsgsSync
                ? `Last successful ${sourceName} synchronization: ${observedTime(lastUsgsSync)}`
                : undefined
            }
          >
            <Radio size={13} aria-hidden="true" />
            {demo && !skyline
              ? "Synthetic demo"
              : lastUsgsSync
                ? `${sourceName} synced ${formatUtc(Date.parse(lastUsgsSync)).slice(0, 5)} UTC`
                : `${sourceName} · Awaiting sync`}
          </span>
        )}
        <span className="service-check" title="Last service check">
          <span className="service-long">
            {system.dataUpdatedAt
              ? `Services checked ${formatUtc(system.dataUpdatedAt)} UTC`
              : "Awaiting service check"}
          </span>
          <span className="service-compact" aria-label="Last service check">
            <Clock3 size={12} aria-hidden="true" />
            {system.dataUpdatedAt
              ? `${formatUtc(system.dataUpdatedAt).slice(0, 5)} UTC`
              : "Checking"}
          </span>
        </span>
      </footer>

      {(sheet === "commands" || sheet === "places") && (
        <CommandPalette
          key={sheet}
          mode={sheet}
          onClose={() => setSheet(null)}
          onPlace={openInspector}
        />
      )}
      {sheet === "modules" && (
        <Dialog title="Modules" onClose={() => setSheet(null)}>
          <ModuleLinks path={path} afterNavigate={() => setSheet(null)} />
        </Dialog>
      )}
      {sheet === "layers" && (
        <Dialog title="Map layers" onClose={() => setSheet(null)}>
          <LayerControls />
          <h3 className="sheet-heading">Geographic presets</h3>
          <PresetList afterSelect={() => setSheet(null)} />
        </Dialog>
      )}
      {sheet === "filters" && (
        <Dialog title="Event filters" onClose={() => setSheet(null)}>
          {!demo && <EarthquakeFilters onApply={() => setSheet(null)} />}
          <EventFilters />
        </Dialog>
      )}
      {sheet === "events" && (
        <Dialog title="Event stream" onClose={() => setSheet(null)}>
          <EventList onSelect={selectItem} />
        </Dialog>
      )}
      {sheet === "details" && (
        <Dialog title="Details" onClose={() => setSheet(null)}>
          <SelectionDetails focusOnMap={focusItem} />
        </Dialog>
      )}
      {sheet === "statistics" && (
        <Dialog title="Earthquake statistics" onClose={() => setSheet(null)}>
          <AtlasSummary />
        </Dialog>
      )}
      {sheet === "services" && (
        <Dialog title="System status" onClose={() => setSheet(null)}>
          <div className="service-details">
            <dl>
              <div>
                <dt>Browser</dt>
                <dd>{system.online ? "Online mode" : "Offline"}</dd>
              </div>
              <div>
                <dt>API</dt>
                <dd>
                  {system.online
                    ? system.data
                      ? system.data.api
                        ? "Reachable"
                        : "Unavailable"
                      : "Checking"
                    : "Disconnected"}
                </dd>
              </div>
              <div>
                <dt>PostgreSQL and PostGIS</dt>
                <dd>
                  {system.online
                    ? system.data
                      ? system.data.database
                        ? "Ready"
                        : "Unavailable"
                      : "Checking"
                    : "Disconnected"}
                </dd>
              </div>
            </dl>
            <button
              className="tool-button"
              type="button"
              disabled={system.isFetching || !system.online}
              onClick={() => void system.refetch()}
            >
              <RefreshCw size={15} /> Refresh status
            </button>
            <section className="release-details" aria-label="Release details">
              <h3>Release</h3>
              {release.isPending ? (
                <p role="status">Loading release information…</p>
              ) : release.isError || !release.data ? (
                <p>Release information unavailable.</p>
              ) : (
                <>
                  <dl>
                    <div>
                      <dt>Version</dt>
                      <dd>{release.data.version}</dd>
                    </div>
                    <div>
                      <dt>Commit</dt>
                      <dd>
                        {release.data.commit
                          ? release.data.commit.slice(0, 12)
                          : "Development build"}
                      </dd>
                    </div>
                    <div>
                      <dt>Schema</dt>
                      <dd>{release.data.migration}</dd>
                    </div>
                    <div>
                      <dt>Built</dt>
                      <dd>{release.data.build_date ?? "Development build"}</dd>
                    </div>
                    <div>
                      <dt>Modules</dt>
                      <dd>{release.data.modules.join(", ")}</dd>
                    </div>
                  </dl>
                  {release.data.known_limitations.length > 0 && (
                    <details>
                      <summary>
                        Known limitations (
                        {release.data.known_limitations.length})
                      </summary>
                      <ul>
                        {release.data.known_limitations.map((limitation) => (
                          <li key={limitation}>{limitation}</li>
                        ))}
                      </ul>
                    </details>
                  )}
                </>
              )}
            </section>
          </div>
        </Dialog>
      )}
    </div>
  );
}
