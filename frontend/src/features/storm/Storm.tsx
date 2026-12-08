import {
  ChartNoAxesCombined,
  Clock3,
  CloudSun,
  Maximize2,
  Minimize2,
  PanelLeft,
  PanelRight,
  RefreshCw,
  TriangleAlert,
} from "lucide-react";
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Dialog } from "../../workspace/Dialog";
import { useWorkspace } from "../map/store";
import {
  useStormFrames,
  useStormAlertGeojson,
  useStormLocationIntel,
  useStormLocations,
  useStormPointIntel,
  useStormStations,
  useStormStatus,
  StormApiError,
  type StormGeocodeItem,
  type StormLocation,
  type StormStation,
} from "./api";
import StormAnalysis from "./Analysis";
import AtmospherePanel from "./AtmospherePanel";
import { AircraftWeatherPanel, AirportWeatherPanel } from "./AviationContext";
import { airports } from "../skyline/api";
import { useAtmosphereStore } from "./atmosphereStore";
import StormAlerts from "./StormAlerts";
import StormInspector from "./Inspector";
import StormLayers, { StormLegend } from "./Layers";
import { useStorm, type StormAnalysisTab } from "./store";
import StormTimeline from "./StormTimeline";
import { unitCaption } from "./intel";
import {
  coverageLabel,
  formatAge,
  playbackDelayMs,
  formatUtc,
  frameAgeSeconds,
  frameGaps,
  medianIntervalSeconds,
  orderFrames,
  staleAfterSeconds,
  type StormCoverage,
  type StormProduct,
} from "./timeline";

const MapPanel = lazy(() => import("../map/MapPanel"));

function useMediaQuery(query: string) {
  const [matches, setMatches] = useState(
    () => window.matchMedia(query).matches,
  );
  useEffect(() => {
    const media = window.matchMedia(query);
    const update = () => setMatches(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, [query]);
  return matches;
}

function StormStatusBar({
  products,
  coverage,
  expanded,
  compact,
  onExpand,
  onLayers,
  onAtmosphere,
  atmosphereOpen,
  onAlerts,
  onInspector,
  onTimeline,
  onAnalysis,
  onRefresh,
}: {
  products: StormProduct[];
  coverage: StormCoverage | null;
  expanded: boolean;
  compact: boolean;
  onExpand: () => void;
  onLayers: () => void;
  onAtmosphere: () => void;
  atmosphereOpen: boolean;
  onAlerts: () => void;
  onInspector: () => void;
  onTimeline: () => void;
  onAnalysis: () => void;
  onRefresh: () => void;
}) {
  const frames = useStorm((state) => state.frames);
  const index = useStorm((state) => state.frameIndex);
  const playing = useStorm((state) => state.playing);
  const live = useStorm((state) => state.live);
  const product = useStorm((state) => state.product);
  const visible = useStorm((state) => state.visible);
  const analysis = useStorm((state) => state.analysis);
  const panelState = useStorm((state) => state.panels);
  const alertsOpen = useStorm((state) => state.alertsOpen);
  const timeline = panelState.timeline;
  const renderedFrame = useStorm((state) => state.renderedFrame);
  const pendingFrame = useStorm((state) => state.pendingFrame);
  const tilesFailed = useStorm((state) => state.tilesFailed);
  const units = useStorm((state) => state.units);
  const status = useStormStatus();
  const frame = frames[index];
  const median = medianIntervalSeconds(frames);
  const age = frame ? frameAgeSeconds(frame) : null;
  const stale = age != null && age > staleAfterSeconds(median);
  const mode = !frames.length
    ? "NO FRAMES"
    : playing
      ? "PLAYBACK"
      : live
        ? stale
          ? "STALE"
          : "LIVE"
        : "HISTORICAL";
  const current = products.find((item) => item.product === product);
  const gaps = frameGaps(frames).length;

  return (
    <header className="storm-statusbar">
      <div className="storm-status-title">
        <h1 className="storm-wordmark">Storm</h1>
        <span className={`storm-chip ${mode.toLowerCase()}`}>{mode}</span>
        <span className="storm-region">{coverageLabel(coverage)}</span>
      </div>
      <div className="storm-status-items">
        <span className="storm-status-time" title="Selected frame timestamp">
          <Clock3 size={13} aria-hidden="true" />
          {frame
            ? `${formatUtc(frame.frame_time)} · ${formatAge(age ?? 0)}`
            : "No timestamp"}
        </span>
        {pendingFrame && (
          <span className="storm-pending">
            loading {formatUtc(pendingFrame)}
          </span>
        )}
        {!pendingFrame &&
          renderedFrame &&
          frame &&
          renderedFrame !== frame.frame_time && (
            <span className="storm-pending">
              displaying {formatUtc(renderedFrame)}
            </span>
          )}
        {tilesFailed && (
          <span className="storm-warn">
            <TriangleAlert size={13} aria-hidden="true" /> imagery delayed
          </span>
        )}
        <span className="storm-status-product">
          {current?.title ?? product} · {visible ? "visible" : "hidden"}
        </span>
        <span className="storm-status-count">
          {frames.length} frames
          {gaps ? ` · ${gaps} gap${gaps === 1 ? "" : "s"}` : ""}
        </span>
        <span className="storm-status-alerts">
          {status.data?.counts.alerts_active ?? 0} active alert
          {(status.data?.counts.alerts_active ?? 0) === 1 ? "" : "s"}
        </span>
        <span className="storm-status-units">{unitCaption(units)}</span>
      </div>
      <div className="storm-status-actions">
        <button
          type="button"
          className="icon-button storm-alert-button"
          aria-label="Open severe weather alert console"
          aria-pressed={alertsOpen}
          title="Official severe weather alerts"
          onClick={onAlerts}
        >
          <TriangleAlert size={16} />
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label="Toggle forecast and analysis"
          aria-pressed={analysis != null}
          title="Forecast and analysis"
          onClick={onAnalysis}
        >
          <ChartNoAxesCombined size={16} />
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label="Toggle radar layers"
          aria-pressed={panelState.layers}
          title="Radar layers"
          onClick={onLayers}
        >
          <PanelLeft size={16} />
        </button>
        <button
          type="button"
          className="icon-button storm-atmosphere-button"
          aria-label="Toggle atmospheric layers"
          aria-pressed={atmosphereOpen}
          title="Atmospheric layers"
          onClick={onAtmosphere}
        >
          <CloudSun size={16} />
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label="Toggle radar inspector"
          aria-pressed={panelState.inspector}
          title="Inspector"
          onClick={onInspector}
        >
          <PanelRight size={16} />
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label="Toggle radar timeline"
          aria-pressed={timeline}
          title="Timeline"
          onClick={onTimeline}
        >
          <Clock3 size={16} />
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label={
            expanded ? "Collapse radar workspace" : "Expand radar workspace"
          }
          title={expanded ? "Collapse workspace" : "Full-screen workspace"}
          aria-pressed={expanded}
          onClick={onExpand}
        >
          {expanded ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
        </button>
        <button
          type="button"
          className="icon-button"
          aria-label="Refresh radar frames"
          title="Refresh frames"
          onClick={onRefresh}
        >
          <RefreshCw size={16} />
        </button>
      </div>
      {compact && (
        <span className="storm-mobile-hint">Tap a panel control above</span>
      )}
    </header>
  );
}

export default function Storm() {
  const shell = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [sheet, setSheet] = useState<
    "layers" | "atmosphere" | "inspector" | "analysis" | null
  >(null);
  const compact = useMediaQuery("(max-width: 760px)");
  const provider = useStorm((state) => state.provider);
  const product = useStorm((state) => state.product);
  const rangeMinutes = useStorm((state) => state.rangeMinutes);
  const panels = useStorm((state) => state.panels);
  const playing = useStorm((state) => state.playing);
  const speed = useStorm((state) => state.speed);
  const analysis = useStorm((state) => state.analysis);
  const selected = useStorm((state) => state.selected);
  const selectedLocation = useStorm((state) => state.selectedLocation);
  const selectedStation = useStorm((state) => state.selectedStation);
  const selectedName = useStorm((state) => state.selectedName);
  const selectedTimezone = useStorm((state) => state.selectedTimezone);
  const alertsOpen = useStorm((state) => state.alertsOpen);
  const selectedAircraft = useStorm((state) => state.selectedAircraft);
  const selectedAirport = useStorm((state) => state.selectedAirport);
  const atmosphereOpen = useAtmosphereStore((state) => state.panelOpen);
  const setAtmosphereOpen = useAtmosphereStore((state) => state.setPanelOpen);
  const mapBounds = useWorkspace((state) => state.bounds);
  const hours = rangeMinutes > 60 ? 2 : 1;
  const framesQuery = useStormFrames(provider, hours);
  const locationsQuery = useStormLocations();
  const stationsQuery = useStormStations();
  const alertsQuery = useStormAlertGeojson();
  const locationIntel = useStormLocationIntel(selectedLocation);
  const pointSelection = useMemo(
    () =>
      selected && !selectedLocation
        ? {
            latitude: selected.latitude,
            longitude: selected.longitude,
            name: selectedName,
            timezone: selectedTimezone,
          }
        : null,
    [selected, selectedLocation, selectedName, selectedTimezone],
  );
  const pointIntel = useStormPointIntel(pointSelection);
  const data = framesQuery.data;
  const products = useMemo(
    () =>
      (data?.products ?? []).filter(
        (item) => item.provider === provider && item.enabled,
      ),
    [data, provider],
  );
  const productFrames = useMemo(
    () =>
      orderFrames(
        (data?.frames ?? []).filter(
          (frame) => frame.provider === provider && frame.product === product,
        ),
      ),
    [data, provider, product],
  );
  const current = products.find((item) => item.product === product);
  const coverage = current?.coverage ?? null;
  const analysisBounds: [number, number, number, number] | null =
    mapBounds ??
    (coverage
      ? [coverage.west, coverage.south, coverage.east, coverage.north]
      : null);
  const locations = locationsQuery.data?.items ?? [];
  const stations = stationsQuery.data?.items ?? [];
  const store = useStorm.getState;
  const browserTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const intel = selectedLocation
    ? (locationIntel.data ?? null)
    : (pointIntel.data ?? null);
  const alertTimezone =
    intel?.place.timezone ??
    (selectedTimezone && selectedTimezone !== "auto"
      ? selectedTimezone
      : browserTimezone || "UTC");
  const intelPending = selectedLocation
    ? locationIntel.isPending
    : pointIntel.isPending;
  const intelFetching = selectedLocation
    ? locationIntel.isFetching
    : pointIntel.isFetching;
  const intelError = selectedLocation ? locationIntel.error : pointIntel.error;
  // Keep successfully loaded data visible when a refresh fails. The error
  // banner then identifies the data as the last successful snapshot.
  const selectedLoading = Boolean(selected) && !intel && intelPending;
  const selectedError = intelError
    ? intelError instanceof StormApiError
      ? intelError.message
      : "Forecast and observation data are unavailable for this point. Radar playback is unaffected."
    : null;
  const intelStale = Boolean(intel && intelError);
  const retryIntel = () => {
    if (selectedLocation) void locationIntel.refetch();
    else void pointIntel.refetch();
  };

  useEffect(() => {
    store().setFrames(productFrames);
  }, [productFrames, store]);

  useEffect(() => {
    const workspace = useWorkspace.getState();
    if (
      workspace.preset !== "conus" &&
      workspace.preset !== "washington" &&
      workspace.preset !== "atlanta"
    )
      workspace.choosePreset("conus");
  }, []);

  useEffect(() => {
    if (!products.length) return;
    if (!products.some((item) => item.product === product)) {
      store().chooseProvider(provider, products[0].product);
    }
  }, [products, provider, product, store]);

  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => store().advance(), playbackDelayMs(speed));
    return () => clearInterval(timer);
  }, [playing, speed, store]);

  useEffect(() => () => store().pause(), [store]);

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (/^(INPUT|SELECT|TEXTAREA)$/.test(target.tagName) ||
          target.classList.contains("maplibregl-canvas"))
      )
        return;
      if (document.querySelector('[role="dialog"]')) return;
      const state = store();
      if (event.key === " ") {
        event.preventDefault();
        if (state.playing) state.pause();
        else state.play();
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        state.step(-1);
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        state.step(1);
      } else if (
        event.key.toLowerCase() === "l" &&
        !event.metaKey &&
        !event.ctrlKey
      ) {
        state.goLive();
      } else if (event.key === "Escape" && expanded) {
        setExpanded(false);
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [expanded, store]);

  function focusMap(
    longitude: number,
    latitude: number,
    title: string,
    zoom = 8,
  ) {
    useWorkspace.getState().focusItem(
      {
        kind: "place",
        id: `storm-${longitude.toFixed(3)}-${latitude.toFixed(3)}`,
        title,
        region: "STORM",
        coordinates: [longitude, latitude],
      },
      zoom,
    );
  }

  function openAnalysis(tab: "hourly" | "saved" = "hourly") {
    store().set({
      analysis: tab,
      alertsOpen: false,
      panels: { ...store().panels, inspector: true },
    });
  }

  function openAnalysisTab(tab: StormAnalysisTab) {
    store().set({
      analysis: tab,
      alertsOpen: false,
      panels: { ...store().panels, inspector: true },
    });
  }

  function selectLocation(location: StormLocation) {
    store().selectLocation(
      location.slug,
      {
        longitude: location.longitude,
        latitude: location.latitude,
      },
      { name: location.name, timezone: location.timezone },
    );
    focusMap(location.longitude, location.latitude, location.name);
    openAnalysis("hourly");
    setSheet(null);
  }

  function choosePoint(
    latitude: number,
    longitude: number,
    name: string | null,
    timezone: string | null,
  ) {
    store().selectPoint({ longitude, latitude }, { name, timezone });
    focusMap(longitude, latitude, name ?? "Map point", 7);
    openAnalysis("hourly");
    setSheet(null);
  }

  function chooseStation(station: StormStation) {
    store().selectStation(
      station.station_identifier,
      { longitude: station.longitude, latitude: station.latitude },
      { name: station.name, timezone: station.timezone },
    );
    focusMap(station.longitude, station.latitude, station.name, 9);
    setSheet(null);
  }

  function choosePlace(item: StormGeocodeItem) {
    choosePoint(
      item.latitude,
      item.longitude,
      item.name,
      item.timezone ?? "auto",
    );
  }

  const urlApplied = useRef(false);
  useEffect(() => {
    if (urlApplied.current) return;
    const timer = window.setTimeout(() => {
      const params = new URLSearchParams(window.location.search);
      const aircraftCode = params.get("aircraft");
      const airportCode = params.get("airport")?.toUpperCase();
      const alertCode = Number(params.get("alert"));
      const slug = params.get("location");
      const stationCode = params.get("station");
      const latitude = Number(params.get("lat"));
      const longitude = Number(params.get("lon"));
      if (aircraftCode) {
        store().selectAircraft(aircraftCode.toLowerCase());
        if (
          Number.isFinite(latitude) &&
          Number.isFinite(longitude) &&
          Math.abs(latitude) <= 90 &&
          Math.abs(longitude) <= 180
        )
          focusMap(longitude, latitude, aircraftCode, 9);
        urlApplied.current = true;
        return;
      }
      if (airportCode) {
        const airport = airports.find((item) => item.icao === airportCode);
        if (airport) {
          store().selectAirport(airport.icao);
          focusMap(
            airport.coordinates[0],
            airport.coordinates[1],
            airportCode,
            11,
          );
        }
        urlApplied.current = true;
        return;
      }
      if (Number.isFinite(alertCode) && alertCode > 0) {
        store().selectAlert(alertCode);
        urlApplied.current = true;
        return;
      }
      if (slug) {
        if (locationsQuery.isPending) return;
        const location = locations.find((item) => item.slug === slug);
        if (location) {
          selectLocation(location);
          if (compact) setSheet("analysis");
        }
        urlApplied.current = true;
        return;
      }
      if (stationCode) {
        if (stationsQuery.isPending) return;
        const station = stations.find(
          (item) => item.station_identifier === stationCode,
        );
        if (station) {
          chooseStation(station);
          if (compact) setSheet("inspector");
        }
        urlApplied.current = true;
        return;
      }
      if (
        Number.isFinite(latitude) &&
        Number.isFinite(longitude) &&
        Math.abs(latitude) <= 90 &&
        Math.abs(longitude) <= 180 &&
        (params.has("lat") || params.has("lon"))
      ) {
        choosePoint(latitude, longitude, params.get("name"), params.get("tz"));
        if (compact) setSheet("analysis");
      }
      // With no deep link, later selections still update the URL.
      urlApplied.current = true;
    }, 0);
    return () => window.clearTimeout(timer);
    // These callbacks intentionally read the latest query results only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [locations, stations, locationsQuery.isPending, stationsQuery.isPending]);

  useEffect(() => {
    if (!urlApplied.current) return;
    const params = new URLSearchParams();
    if (selectedAircraft) params.set("aircraft", selectedAircraft);
    if (selectedAirport) params.set("airport", selectedAirport);
    if (selectedLocation) params.set("location", selectedLocation);
    else if (selectedStation) params.set("station", selectedStation);
    if (selected) {
      params.set("lat", selected.latitude.toFixed(4));
      params.set("lon", selected.longitude.toFixed(4));
      if (selectedName) params.set("name", selectedName);
      if (selectedTimezone) params.set("tz", selectedTimezone);
    }
    const query = params.toString();
    const next = `${window.location.pathname}${query ? `?${query}` : ""}`;
    const currentUrl = `${window.location.pathname}${window.location.search}`;
    if (next !== currentUrl) window.history.replaceState(null, "", next);
  }, [
    selected,
    selectedLocation,
    selectedStation,
    selectedAircraft,
    selectedAirport,
    selectedName,
    selectedTimezone,
  ]);

  const notice = framesQuery.isError
    ? "The STORM archive is unavailable. Radar imagery cannot be shown."
    : !framesQuery.isPending && !productFrames.length
      ? "No stored radar frames for this product. Choose another provider or wait for the next collection."
      : null;
  const alertFeedIssue = alertsQuery.isError
    ? "Official alert feed unavailable. Empty alert areas do not mean all clear."
    : alertsQuery.data && alertsQuery.data.feed_state !== "ok"
      ? `Official alert feed ${alertsQuery.data.feed_state}. Stored areas may be incomplete; this is not an all-clear.`
      : null;

  const analysisPanel = (
    <StormAnalysis
      intel={intel}
      loading={selectedLoading}
      error={selectedError}
      stale={intelStale}
      retrying={intelFetching}
      onRetry={retryIntel}
      locations={locations}
      onSelectLocation={selectLocation}
      onClose={() => store().set({ analysis: null })}
      compact={compact}
      bbox={analysisBounds}
    />
  );

  return (
    <div
      ref={shell}
      className={`storm-workspace${expanded ? " expanded" : ""}${compact ? " compact" : ""}`}
      aria-label="Storm radar workspace"
    >
      <StormStatusBar
        products={products}
        coverage={coverage}
        expanded={expanded}
        compact={compact}
        onExpand={() => setExpanded((value) => !value)}
        onLayers={() =>
          compact ? setSheet("layers") : store().togglePanel("layers")
        }
        onAtmosphere={() => {
          if (compact) {
            setAtmosphereOpen(true);
            setSheet("atmosphere");
          } else {
            setAtmosphereOpen(!atmosphereOpen);
            if (!atmosphereOpen)
              store().set({ panels: { ...panels, layers: false } });
          }
        }}
        atmosphereOpen={atmosphereOpen}
        onAlerts={() =>
          compact
            ? store().openAlerts()
            : store().set({ alertsOpen: !alertsOpen, analysis: null })
        }
        onInspector={() =>
          compact ? setSheet("inspector") : store().togglePanel("inspector")
        }
        onTimeline={() => store().togglePanel("timeline")}
        onAnalysis={() =>
          compact
            ? setSheet("analysis")
            : store().set({ analysis: analysis ? null : "hourly" })
        }
        onRefresh={() => void framesQuery.refetch()}
      />

      <div className="storm-body">
        {!compact && (panels.layers || atmosphereOpen) && (
          <aside className="storm-layers" aria-label="Radar layers">
            <div
              className="storm-layer-tabs"
              role="tablist"
              aria-label="Layer groups"
            >
              <button
                type="button"
                role="tab"
                aria-selected={panels.layers && !atmosphereOpen}
                className={panels.layers && !atmosphereOpen ? "active" : ""}
                onClick={() => {
                  setAtmosphereOpen(false);
                  store().set({ panels: { ...panels, layers: true } });
                }}
              >
                Radar
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={atmosphereOpen}
                className={atmosphereOpen ? "active" : ""}
                onClick={() => {
                  setAtmosphereOpen(true);
                  store().set({ panels: { ...panels, layers: false } });
                }}
              >
                Atmosphere
              </button>
            </div>
            {atmosphereOpen ? (
              <AtmospherePanel />
            ) : (
              <StormLayers
                products={products}
                coverage={coverage}
                locations={locations}
                onSelectLocation={selectLocation}
              />
            )}
          </aside>
        )}

        <div className="storm-map">
          <div className="map-stage storm-stage">
            <Suspense
              fallback={
                <p className="map-notice" role="status">
                  Loading radar map…
                </p>
              }
            >
              <MapPanel
                onSelect={() => undefined}
                earthquakes={[]}
                stormLocations={locations}
                stormStations={stations}
                stormAlerts={alertsQuery.data ?? null}
              />
            </Suspense>
            {notice && (
              <div className="storm-notice" role="status">
                <TriangleAlert size={15} aria-hidden="true" />
                <span>{notice}</span>
                {framesQuery.isError && (
                  <button
                    type="button"
                    onClick={() => void framesQuery.refetch()}
                  >
                    Retry
                  </button>
                )}
              </div>
            )}
            {framesQuery.isPending && (
              <div className="storm-notice" role="status">
                Loading stored radar frames…
              </div>
            )}
            {alertFeedIssue && (
              <div
                className="storm-notice storm-alert-feed-notice"
                role="alert"
              >
                <TriangleAlert size={15} aria-hidden="true" />
                <span>{alertFeedIssue}</span>
                <button
                  type="button"
                  onClick={() => void alertsQuery.refetch()}
                >
                  Retry alerts
                </button>
              </div>
            )}
            <div className="storm-map-legend">
              <StormLegend product={current} />
            </div>
            <div className="storm-source-badge">
              {current?.title ?? "Radar"} · archived provider frames · NEXUS
              tile cache
            </div>
          </div>
        </div>

        {!compact && panels.inspector && (
          <aside className="storm-inspector" aria-label="Radar inspector">
            {selectedAircraft ? (
              <AircraftWeatherPanel
                identifier={selectedAircraft}
                onClose={() => store().selectAircraft(null)}
                onLocate={(lat, lon, label) => focusMap(lon, lat, label, 9)}
              />
            ) : selectedAirport ? (
              <AirportWeatherPanel
                icao={selectedAirport}
                onClose={() => store().selectAirport(null)}
                showStormLink={false}
              />
            ) : (
              <StormInspector
                coverage={coverage}
                product={current}
                intel={intel}
                loading={selectedLoading}
                error={selectedError}
                stale={intelStale}
                retrying={intelFetching}
                onRetry={retryIntel}
                onChoosePlace={choosePlace}
                onSelectStation={chooseStation}
                onOpenAnalysis={openAnalysisTab}
              />
            )}
          </aside>
        )}
        {!compact && alertsOpen && (
          <div
            className="storm-alert-drawer"
            style={{ left: panels.layers ? 264 : 0 }}
          >
            <StormAlerts
              timezone={alertTimezone}
              onClose={() => store().closeAlerts()}
            />
          </div>
        )}
        {!compact && analysis && (
          <div
            className="storm-analysis-drawer"
            style={{ left: panels.layers ? 264 : 0 }}
          >
            {analysisPanel}
          </div>
        )}
      </div>

      {panels.timeline && <StormTimeline />}

      {compact && sheet === "atmosphere" && (
        <Dialog title="Atmospheric layers" onClose={() => setSheet(null)}>
          <AtmospherePanel compact />
        </Dialog>
      )}
      {compact && sheet === "layers" && (
        <Dialog title="Radar layers" onClose={() => setSheet(null)}>
          <StormLayers
            products={products}
            coverage={coverage}
            locations={locations}
            onSelectLocation={selectLocation}
            onDone={() => setSheet(null)}
          />
        </Dialog>
      )}
      {compact && sheet === "inspector" && (
        <Dialog title="Radar inspector" onClose={() => setSheet(null)}>
          {selectedAircraft ? (
            <AircraftWeatherPanel
              identifier={selectedAircraft}
              onClose={() => {
                store().selectAircraft(null);
                setSheet(null);
              }}
              onLocate={(lat, lon, label) => {
                focusMap(lon, lat, label, 9);
                setSheet(null);
              }}
            />
          ) : selectedAirport ? (
            <AirportWeatherPanel
              icao={selectedAirport}
              onClose={() => {
                store().selectAirport(null);
                setSheet(null);
              }}
              showStormLink={false}
            />
          ) : (
            <StormInspector
              coverage={coverage}
              product={current}
              intel={intel}
              loading={selectedLoading}
              error={selectedError}
              stale={intelStale}
              retrying={intelFetching}
              onRetry={retryIntel}
              onChoosePlace={choosePlace}
              onSelectStation={chooseStation}
              onOpenAnalysis={openAnalysisTab}
            />
          )}
        </Dialog>
      )}
      {compact && sheet === "analysis" && (
        <Dialog title="Forecast and analysis" onClose={() => setSheet(null)}>
          <StormAnalysis
            intel={intel}
            loading={selectedLoading}
            error={selectedError}
            stale={intelStale}
            retrying={intelFetching}
            onRetry={retryIntel}
            locations={locations}
            onSelectLocation={selectLocation}
            onClose={() => setSheet(null)}
            compact
            bbox={analysisBounds}
          />
        </Dialog>
      )}
      {compact && alertsOpen && (
        <Dialog
          title="Severe weather console"
          onClose={() => store().closeAlerts()}
        >
          <StormAlerts
            timezone={alertTimezone}
            compact
            onClose={() => store().closeAlerts()}
          />
        </Dialog>
      )}
    </div>
  );
}
