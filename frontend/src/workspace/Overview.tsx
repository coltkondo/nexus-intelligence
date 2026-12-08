import {
  ChevronDown,
  ChartNoAxesColumnIncreasing,
  ChevronUp,
  Layers3,
  List,
  Maximize,
  Minimize,
  PanelRightOpen,
  Search,
  ScanLine,
} from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { presets, type MapItem } from "../features/map/geography";
import { useWorkspace } from "../features/map/store";
import { MapLegend } from "./Controls";
import { EventList, FiltersButton, Inspector } from "./Events";
import { SourceNotice } from "../features/atlas/Atlas";
import { type EarthquakeItem, useEarthquakes } from "../features/atlas/api";

import { AircraftInspector } from "../features/skyline/Skyline";
import { useSkyline } from "../features/skyline/api";
import StormOverview from "./StormOverview";
const MapPanel = lazy(() => import("../features/map/MapPanel"));
const noMarkers: EarthquakeItem[] = [];

export type OverviewSheet =
  "places" | "layers" | "filters" | "events" | "details" | "statistics";

export default function Overview({
  onSelect,
  onFocus,
  openSheet,
  atlas,
}: {
  onSelect: (item: MapItem) => void;
  onFocus: (item: MapItem) => void;
  openSheet: (sheet: OverviewSheet) => void;
  atlas: boolean;
}) {
  const aircraftSelected = useSkyline((s) => s.selected);
  const stage = useRef<HTMLElement>(null);
  const [fullscreen, setFullscreen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const { stream, inspector } = useWorkspace((state) => state.panels);
  const preset = useWorkspace((state) => state.preset);
  const demo = useWorkspace((state) => state.demo);
  const earthquakes = useEarthquakes(!demo);

  useEffect(() => {
    const sync = () =>
      setFullscreen(document.fullscreenElement === stage.current);
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExpanded(false);
    };
    document.addEventListener("fullscreenchange", sync);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("fullscreenchange", sync);
      document.removeEventListener("keydown", escape);
    };
  }, []);

  async function toggleFullscreen() {
    if (expanded) {
      setExpanded(false);
      return;
    }
    if (fullscreen) {
      await document.exitFullscreen().catch(() => {});
      return;
    }
    if (!document.fullscreenEnabled || !stage.current?.requestFullscreen) {
      setExpanded(true);
      return;
    }
    try {
      await stage.current.requestFullscreen();
    } catch {
      setExpanded(true);
    }
  }

  const isFull = fullscreen || expanded;
  return (
    <div className="overview">
      <div className="map-column">
        <section
          className={`map-section${expanded ? " map-expanded" : ""}`}
          ref={stage}
          aria-labelledby="map-title"
        >
          <header className="map-toolbar">
            <div className="map-heading">
              <h1 id="map-title">{atlas ? "Atlas" : "Overview"}</h1>
              <span aria-label="Active region">{presets[preset].name}</span>
            </div>
            <div className="map-toolbar-actions">
              {atlas && !isFull && (
                <button
                  className="icon-button"
                  type="button"
                  aria-label="Earthquake statistics"
                  title="Earthquake statistics"
                  onClick={() => openSheet("statistics")}
                >
                  <ChartNoAxesColumnIncreasing size={17} />
                </button>
              )}
              {!isFull && (
                <button
                  className="tool-button location-search"
                  type="button"
                  aria-label="Find a place"
                  title="Find a place"
                  onClick={() => openSheet("places")}
                >
                  <Search size={16} />
                  <span>Find a place</span>
                </button>
              )}
              <button
                className="icon-button"
                type="button"
                aria-label={isFull ? "Exit fullscreen" : "Fullscreen map"}
                title={isFull ? "Exit fullscreen" : "Fullscreen map"}
                onClick={() => void toggleFullscreen()}
              >
                {isFull ? <Minimize size={17} /> : <Maximize size={17} />}
              </button>
              {!inspector && !isFull && (
                <button
                  className="icon-button desktop-only"
                  type="button"
                  aria-label="Show inspector"
                  title="Show inspector"
                  onClick={() =>
                    useWorkspace.getState().togglePanel("inspector")
                  }
                >
                  <PanelRightOpen size={17} />
                </button>
              )}
            </div>
          </header>
          <SourceNotice />
          <div className="map-stage">
            <Suspense
              fallback={
                <p className="map-notice" role="status">
                  Loading map…
                </p>
              }
            >
              <MapPanel
                onSelect={onSelect}
                earthquakes={
                  demo ? noMarkers : (earthquakes.data?.markers ?? noMarkers)
                }
              />
            </Suspense>
            {demo && (
              <div className="demo-flag">Demo mode · synthetic events</div>
            )}
            {!atlas && <StormOverview />}
            <MapLegend />
            {!demo && earthquakes.data?.truncated && (
              <p className="atlas-map-limit" role="status">
                Map limited to{" "}
                {earthquakes.data.markers.length.toLocaleString()} newest
                results
              </p>
            )}
          </div>
        </section>
        <section className="event-stream" aria-labelledby="stream-title">
          <header className="panel-heading">
            <h2 id="stream-title">
              <List size={16} aria-hidden="true" /> Event stream
            </h2>
            <div className="panel-actions">
              <FiltersButton onClick={() => openSheet("filters")} />
              <button
                className="icon-button"
                type="button"
                title={stream ? "Collapse event stream" : "Expand event stream"}
                aria-label={
                  stream ? "Collapse event stream" : "Expand event stream"
                }
                aria-expanded={stream}
                onClick={() => useWorkspace.getState().togglePanel("stream")}
              >
                {stream ? <ChevronDown size={17} /> : <ChevronUp size={17} />}
              </button>
            </div>
          </header>
          {stream && <EventList onSelect={onSelect} />}
        </section>
        <nav className="mobile-dock" aria-label="Map panels">
          <button type="button" onClick={() => openSheet("layers")}>
            <Layers3 size={17} />
            Layers
          </button>
          <FiltersButton onClick={() => openSheet("filters")} />
          <button type="button" onClick={() => openSheet("events")}>
            <List size={17} />
            Events
          </button>
          <button type="button" onClick={() => openSheet("details")}>
            <ScanLine size={17} />
            Details
          </button>
        </nav>
      </div>
      {aircraftSelected && !atlas ? (
        <AircraftInspector key={aircraftSelected} />
      ) : (
        inspector && <Inspector focusOnMap={onFocus} atlas={atlas} />
      )}
    </div>
  );
}
