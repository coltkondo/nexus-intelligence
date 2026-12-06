import { lazy, Suspense } from "react";
import {
  Bell,
  CloudLightning,
  Compass,
  Globe2,
  History,
  Newspaper,
  Plane,
  RadioTower,
  Server,
  TrendingUp,
} from "lucide-react";
import SystemStatus from "./features/status/SystemStatus";

const MapPanel = lazy(() => import("./features/map/MapPanel"));

const modules = [
  { name: "Skyline", icon: Plane, description: "Aviation" },
  { name: "Atlas", icon: Globe2, description: "Natural events" },
  { name: "Storm", icon: CloudLightning, description: "Weather" },
  { name: "Signal", icon: Newspaper, description: "Public information" },
  { name: "Quant", icon: TrendingUp, description: "Economics" },
  { name: "Sentinel", icon: Server, description: "Infrastructure" },
  { name: "Archive", icon: History, description: "Historical playback" },
  { name: "Watchtower", icon: Bell, description: "Alerts" },
];

export default function App() {
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to workspace
      </a>
      <header className="topbar">
        <a className="brand" href="/" aria-label="NEXUS Intelligence home">
          <span className="brand-mark">
            <RadioTower size={22} aria-hidden="true" />
          </span>
          <span>
            NEXUS <span>Intelligence</span>
          </span>
        </a>
        <span className="workspace-label">Geospatial console</span>
      </header>
      <aside className="sidebar" aria-label="Workspace">
        <nav aria-label="Workspace navigation">
          <a className="active-nav" href="#main-content" aria-current="page">
            <Compass size={17} aria-hidden="true" /> Overview
          </a>
        </nav>
        <section aria-labelledby="modules-title" className="planned-modules">
          <h2 id="modules-title">Planned modules</h2>
          <ul>
            {modules.map(({ name, icon: Icon, description }) => (
              <li key={name}>
                <Icon size={17} aria-hidden="true" />
                <span>
                  {name}
                  <small>{description}</small>
                </span>
              </li>
            ))}
          </ul>
        </section>
      </aside>
      <main id="main-content" className="workspace" tabIndex={-1}>
        <div className="workspace-heading">
          <h1>Operations overview</h1>
          <p>Explore the basemap and check service availability.</p>
        </div>
        <div className="workspace-panels">
          <Suspense
            fallback={
              <section
                className="map-panel map-loading"
                aria-label="World map"
                aria-busy="true"
              >
                Loading map…
              </section>
            }
          >
            <MapPanel />
          </Suspense>
          <SystemStatus />
        </div>
      </main>
    </div>
  );
}
