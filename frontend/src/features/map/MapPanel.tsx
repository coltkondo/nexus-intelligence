import { LocateFixed, Minus, Plus } from "lucide-react";
import {
  AttributionControl,
  LngLat,
  Map as MapLibreMap,
  Point as MapLibrePoint,
  setWorkerUrl,
} from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useEffectEvent, useMemo, useRef } from "react";
import type { EarthquakeItem } from "../atlas/api";
import {
  earthquakeHit,
  expandEarthquakeCluster,
  setEarthquakeMarkers,
} from "../atlas/map";
import {
  formatCoordinate,
  presets,
  type MapItem,
  type Preset,
} from "./geography";
import { hitFeature, installOverlays, syncOverlays } from "./overlays";
import { useWorkspace } from "./store";
import { loadOpenFreeMap, localStyle } from "./style";
import "maplibre-gl/dist/maplibre-gl.css";
import { useAircraft, useHealth, useSkyline, useTrail } from "../skyline/api";
import { startAircraftAnimation } from "../skyline/animation";
import { syncAircraft } from "../skyline/map";
import {
  useAirportPreferences,
  useAirports,
  useAirportRunways,
} from "../skyline/airportData";
import {
  airportHit,
  installAirportLayers,
  syncAirportLayers,
} from "../skyline/airportMap";
import {
  isSkylineWeatherSource,
  syncSkylineWeather,
} from "../skyline/weatherMap";
import { useSkylineWeather } from "../skyline/weather";
import { navigate, usePath } from "../../navigation";
import { useStorm } from "../storm/store";
import {
  inspectField,
  nearestTimeIndex,
  sampledLayerIds,
  satelliteLayerIds,
} from "../storm/atmosphere";
import {
  useAtmosphereField,
  useAtmosphereLayers,
  useAtmosphereSatellite,
  useStormAlertGeojson,
  useStormFrames,
} from "../storm/api";
import { useAtmosphereStore } from "../storm/atmosphereStore";
import {
  installStormAtmosphere,
  isStormAtmosphereSource,
  syncStormAtmosphere,
} from "../storm/atmosphereMap";
import {
  installStormRadar,
  isStormRadarSource,
  stormLocationHit,
  syncStormLocations,
  syncStormRadar,
} from "../storm/radar";
import type { StormLocation, StormStation } from "../storm/api";
import {
  installStormStations,
  stormStationHit,
  syncStormStations,
} from "../storm/stations";
import {
  installStormAlerts,
  stormAlertHit,
  syncStormAlerts,
} from "../storm/alertMap";
import type { StormAlertFeatureCollection } from "../storm/api";

setWorkerUrl(workerUrl);

function setCamera(map: MapLibreMap, preset: Preset, duration: number) {
  const { camera } = presets[preset];
  if ("bounds" in camera) {
    map.fitBounds(camera.bounds, {
      padding: { top: 46, bottom: 48, left: 24, right: 24 },
      duration,
    });
  } else {
    map.easeTo({ ...camera, duration });
  }
}

function updateAtmosphereBounds(map: MapLibreMap) {
  const view = map.getBounds();
  let west = Math.max(-180, view.getWest());
  let east = Math.min(180, view.getEast());
  let south = Math.max(-85, view.getSouth());
  let north = Math.min(85, view.getNorth());
  const maxWidth = 110;
  const maxHeight = 60;
  if (east - west > maxWidth) {
    const center = (west + east) / 2;
    west = Math.max(-180, center - maxWidth / 2);
    east = Math.min(180, center + maxWidth / 2);
  }
  if (north - south > maxHeight) {
    const center = (north + south) / 2;
    south = Math.max(-85, center - maxHeight / 2);
    north = Math.min(85, center + maxHeight / 2);
  }
  if (east - west < 0.6 || north - south < 0.6) return;
  useAtmosphereStore.getState().setFieldBbox([west, south, east, north]);
}

function radarAirportHit(
  map: MapLibreMap,
  point: { x: number; y: number },
): string | null {
  if (!map.getLayer("skyline-airports")) return null;
  const hit = map.queryRenderedFeatures(new MapLibrePoint(point.x, point.y), {
    layers: [
      map.getLayer("skyline-airport-hit")
        ? "skyline-airport-hit"
        : "skyline-airports",
    ],
  })[0];
  const icao = hit?.properties?.icao;
  return typeof icao === "string" ? icao : null;
}

function airportIntelHit(
  map: MapLibreMap,
  point: { x: number; y: number },
): string | null {
  if (!map.getLayer("airport-intel-points")) return null;
  const hit = map.queryRenderedFeatures(new MapLibrePoint(point.x, point.y), {
    layers: ["airport-intel-points"],
  })[0];
  const icao = hit?.properties?.icao;
  return typeof icao === "string" ? icao : null;
}

function aircraftHit(
  map: MapLibreMap,
  point: { x: number; y: number },
): {
  identifier?: string;
  clusterId?: number;
  coordinates?: [number, number];
} | null {
  if (!map.getLayer("skyline-planes")) return null;
  const hit = map.queryRenderedFeatures(new MapLibrePoint(point.x, point.y), {
    layers: ["skyline-planes", "skyline-unknown-track", "skyline-clusters"],
  })[0];
  if (!hit) return null;
  if (typeof hit.properties?.cluster_id === "number")
    return {
      clusterId: hit.properties.cluster_id,
      coordinates:
        hit.geometry.type === "Point"
          ? (hit.geometry.coordinates as [number, number])
          : undefined,
    };
  return typeof hit.properties?.identifier === "string"
    ? { identifier: hit.properties.identifier }
    : null;
}

function updateSkylineWeatherBounds(map: MapLibreMap) {
  const view = map.getBounds();
  let west = Math.max(-180, view.getWest());
  let east = Math.min(180, view.getEast());
  let south = Math.max(-85, view.getSouth());
  let north = Math.min(85, view.getNorth());
  const maxWidth = 110;
  const maxHeight = 60;
  if (east - west > maxWidth) {
    const center = (west + east) / 2;
    west = Math.max(-180, center - maxWidth / 2);
    east = Math.min(180, center + maxWidth / 2);
  }
  if (north - south > maxHeight) {
    const center = (north + south) / 2;
    south = Math.max(-85, center - maxHeight / 2);
    north = Math.min(85, center + maxHeight / 2);
  }
  if (east - west < 0.6 || north - south < 0.6) return;
  useSkylineWeather.getState().setFieldBbox([west, south, east, north]);
}

export default function MapPanel({
  onSelect,
  earthquakes,
  stormLocations = [],
  stormStations = [],
  stormAlerts = null,
}: {
  onSelect: (item: MapItem) => void;
  earthquakes: EarthquakeItem[];
  stormLocations?: StormLocation[];
  stormStations?: StormStation[];
  stormAlerts?: StormAlertFeatureCollection | null;
}) {
  const demo = useWorkspace((s) => s.demo);
  const path = usePath();
  const airportView = path.startsWith("/skyline/airports");
  const aircraftVisible = useSkyline((s) => s.visible);
  const stormAircraftVisible = useStorm((s) => s.aircraftVisible);
  const stormAircraftLabels = useStorm((s) => s.aircraftLabels);
  const stormAircraftTrails = useStorm((s) => s.aircraftTrails);
  const stormAirportsVisible = useStorm((s) => s.airportsVisible);
  const stormSelectedAircraft = useStorm((s) => s.selectedAircraft);
  const stormSelectedAirport = useStorm((s) => s.selectedAirport);
  const skylineWeather = useSkylineWeather();
  const aviationEnabled =
    path === "/storm"
      ? stormAircraftVisible
      : path !== "/atlas" && !demo && aircraftVisible;
  const aviation = useAircraft(aviationEnabled);
  const health = useHealth();
  const trail = useTrail(path === "/storm" ? stormSelectedAircraft : undefined);
  const preferences = useSkyline();
  const airportPreferences = useAirportPreferences();
  const airportOverlayEnabled =
    airportView || (path === "/storm" && stormAirportsVisible);
  const airportList = useAirports(
    airportPreferences.radiusNm,
    airportOverlayEnabled && !demo,
  );
  const runways = useAirportRunways(
    airportView && !demo ? airportPreferences.selectedAirport : null,
  );
  const airportMode = useEffectEvent(() => airportView);
  const radarMode = useEffectEvent(() => path === "/skyline");
  const stormMode = useEffectEvent(() => path === "/storm");
  const airportItems = useEffectEvent(() => airportList.data?.items ?? []);
  const airportSync = useEffectEvent((map: MapLibreMap) =>
    syncAirportLayers(map, {
      airports: airportOverlayEnabled ? (airportList.data?.items ?? []) : [],
      runways: airportView ? (runways.data?.runways ?? []) : [],
      selected: airportView
        ? airportPreferences.selectedAirport
        : stormSelectedAirport,
      selectedRunway: airportView ? airportPreferences.selectedRunway : null,
      weatherMarkers: airportView ? airportPreferences.weatherMarkers : true,
      runwayGeometry: airportView ? airportPreferences.runwayGeometry : false,
      runwayLabels: airportView ? airportPreferences.runwayLabels : false,
      nearbyCoverage: airportView ? airportPreferences.nearbyCoverage : false,
      radiusNm: airportPreferences.radiusNm,
    }),
  );
  useEffect(() => {
    const map = mapRef.current;
    if (map) airportSync(map);
  }, [
    airportList.data,
    runways.data,
    airportView,
    airportOverlayEnabled,
    stormSelectedAirport,
    airportPreferences,
    airportPreferences.selectedAirport,
    airportPreferences.selectedRunway,
    airportPreferences.weatherMarkers,
    airportPreferences.runwayGeometry,
    airportPreferences.runwayLabels,
    airportPreferences.nearbyCoverage,
    airportPreferences.radiusNm,
  ]);
  const confirmedPositions = useEffectEvent(() =>
    aviationEnabled ? (aviation.data?.positions ?? []) : [],
  );
  const aviationSync = useEffectEvent((map: MapLibreMap) => {
    const inStorm = stormMode();
    syncAircraft(
      map,
      aviationEnabled ? (aviation.data?.positions ?? []) : [],
      aviationEnabled ? (health.data?.regions ?? []) : [],
      aviationEnabled ? (trail.data?.points ?? []) : [],
      {
        ...preferences,
        selected: inStorm ? stormSelectedAircraft : preferences.selected,
        labels: inStorm ? stormAircraftLabels : preferences.labels,
        trails: inStorm ? stormAircraftTrails : preferences.trails,
        motionManaged: true,
        airports:
          !inStorm && preferences.airports && aviationEnabled && !airportView,
      },
    );
  });
  useEffect(() => {
    const map = mapRef.current;
    if (map) aviationSync(map);
  }, [
    aviation.data,
    health.data,
    trail.data,
    preferences,
    aviationEnabled,
    airportView,
    stormSelectedAircraft,
    stormAircraftLabels,
    stormAircraftTrails,
  ]);
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const selectFeature = useEffectEvent(onSelect);
  const currentEarthquakes = useEffectEvent(() => earthquakes);
  const status = useWorkspace((state) => state.mapStatus);
  const position = useWorkspace((state) => state.position);
  const retryVersion = useWorkspace((state) => state.retryVersion);
  const stormAlertsVisible = useStorm((state) => state.alertsVisible);
  const stormAlertLabels = useStorm((state) => state.alertLabels);
  const stormSelectedAlert = useStorm((state) => state.selectedAlertId);
  const stormAlertFocus = useStorm((state) => state.alertFocusBounds);
  const atmosphereEnabled = useAtmosphereStore((state) => state.enabled);
  const atmosphereOpacity = useAtmosphereStore((state) => state.opacity);
  const atmosphereQuality = useAtmosphereStore((state) => state.quality);
  const atmosphereTime = useAtmosphereStore((state) => state.selectedTime);
  const satelliteTime = useAtmosphereStore((state) => state.satelliteTime);
  const atmosphereBbox = useAtmosphereStore((state) => state.fieldBbox);
  const sampledActive = atmosphereEnabled.some((id) =>
    sampledLayerIds.includes(id as (typeof sampledLayerIds)[number]),
  );
  const activeSatellite = atmosphereEnabled.find((id) =>
    satelliteLayerIds.includes(id as (typeof satelliteLayerIds)[number]),
  );
  const atmosphereLayers = useAtmosphereLayers();
  const atmosphereField = useAtmosphereField(
    atmosphereBbox,
    atmosphereQuality,
    sampledActive && path === "/storm",
  );
  const atmosphereSatellite = useAtmosphereSatellite(
    Boolean(activeSatellite) && path === "/storm",
  );
  const skylineMode = path === "/skyline";
  const skylineRadarFrames = useStormFrames(
    "nowcoast",
    1,
    skylineMode && skylineWeather.radar,
  );
  const skylineRadarFrame = useMemo(() => {
    const frames = (skylineRadarFrames.data?.frames ?? []).filter(
      (frame) =>
        frame.provider === "nowcoast" &&
        frame.product === "conus_base_reflectivity_mosaic",
    );
    return frames.reduce<(typeof frames)[number] | null>(
      (newest, frame) =>
        !newest || Date.parse(frame.frame_time) > Date.parse(newest.frame_time)
          ? frame
          : newest,
      null,
    );
  }, [skylineRadarFrames.data]);
  const skylineAlerts = useStormAlertGeojson(
    skylineMode && skylineWeather.alerts,
  );
  const skylineSatellite = useAtmosphereSatellite(
    skylineMode && skylineWeather.satellite,
  );
  const skylineLayers = useAtmosphereLayers(
    skylineMode && (skylineWeather.satellite || skylineWeather.temperature),
  );
  const skylineField = useAtmosphereField(
    skylineWeather.fieldBbox,
    "balanced",
    skylineMode && skylineWeather.temperature,
  );
  const skylineWeatherSync = useEffectEvent((map: MapLibreMap) => {
    if (!skylineMode) return;
    syncSkylineWeather(map, {
      active: true,
      radarFrame: skylineWeather.radar ? skylineRadarFrame : null,
      radarVisible: skylineWeather.radar,
      radarOpacity: skylineWeather.radarOpacity,
      alerts: skylineAlerts.data,
      alertsVisible: skylineWeather.alerts,
      alertLabels: skylineWeather.alertLabels,
      satellite: skylineSatellite.data,
      layers: skylineLayers.data,
      field: skylineField.data,
      satelliteEnabled: skylineWeather.satellite,
      temperatureEnabled: skylineWeather.temperature,
      satelliteOpacity: skylineWeather.satelliteOpacity,
      temperatureOpacity: skylineWeather.temperatureOpacity,
    });
  });
  useEffect(() => {
    const map = mapRef.current;
    if (map) skylineWeatherSync(map);
  }, [
    skylineMode,
    skylineWeather.radar,
    skylineWeather.alerts,
    skylineWeather.satellite,
    skylineWeather.temperature,
    skylineWeather.radarOpacity,
    skylineWeather.alertLabels,
    skylineWeather.satelliteOpacity,
    skylineWeather.temperatureOpacity,
    skylineRadarFrame,
    skylineAlerts.data,
    skylineSatellite.data,
    skylineLayers.data,
    skylineField.data,
  ]);
  const atmosphereInspect = useEffectEvent(
    (latitude: number, longitude: number) => {
      const field = atmosphereField.data;
      const state = useAtmosphereStore.getState();
      if (
        !field ||
        !state.enabled.some((id) =>
          sampledLayerIds.includes(id as (typeof sampledLayerIds)[number]),
        )
      )
        return false;
      if (
        longitude < field.bbox[0] ||
        longitude > field.bbox[2] ||
        latitude < field.bbox[1] ||
        latitude > field.bbox[3]
      )
        return false;
      const inspection = inspectField(
        field,
        nearestTimeIndex(field.valid_times, state.selectedTime),
        latitude,
        longitude,
      );
      if (!inspection) return false;
      state.setInspection(inspection);
      return true;
    },
  );
  const atmosphereSync = useEffectEvent((map: MapLibreMap) =>
    syncStormAtmosphere(map, {
      layers: atmosphereLayers.data,
      field: atmosphereField.data,
      satellite: atmosphereSatellite.data,
      enabled: atmosphereEnabled,
      opacity: atmosphereOpacity,
      selectedTime: atmosphereTime,
      satelliteTime,
      active: path === "/storm",
    }),
  );
  useEffect(() => {
    if (!sampledActive || path !== "/storm") return;
    const map = mapRef.current;
    if (map) updateAtmosphereBounds(map);
  }, [sampledActive, path]);
  useEffect(() => {
    const map = mapRef.current;
    if (map) atmosphereSync(map);
  }, [
    atmosphereLayers.data,
    atmosphereField.data,
    atmosphereSatellite.data,
    atmosphereEnabled,
    atmosphereOpacity,
    atmosphereTime,
    satelliteTime,
    path,
  ]);

  useEffect(() => {
    if (mapRef.current) setEarthquakeMarkers(mapRef.current, earthquakes);
  }, [earthquakes]);

  const currentStormLocations = useEffectEvent(() => stormLocations);
  const currentStormStations = useEffectEvent(() => stormStations);
  const currentStormAlerts = useEffectEvent(() => stormAlerts);
  const currentAlertSelection = useEffectEvent(() => stormSelectedAlert);
  const currentAlertVisibility = useEffectEvent(
    () => [stormAlertsVisible, stormAlertLabels] as const,
  );
  const stormLocationSync = useEffectEvent(
    (map: MapLibreMap, items: StormLocation[]) =>
      syncStormLocations(map, items, useStorm.getState().selectedLocation),
  );
  const stormStationSync = useEffectEvent(
    (map: MapLibreMap, items: StormStation[]) =>
      syncStormStations(map, items, useStorm.getState().selectedStation),
  );
  const stormAlertSync = useEffectEvent(
    (map: MapLibreMap, data: StormAlertFeatureCollection | null) => {
      const [visible, labels] = currentAlertVisibility();
      syncStormAlerts(
        map,
        data ?? undefined,
        currentAlertSelection(),
        visible,
        labels,
      );
    },
  );
  useEffect(() => {
    const map = mapRef.current;
    if (map) stormLocationSync(map, stormLocations);
  }, [stormLocations]);
  useEffect(() => {
    const map = mapRef.current;
    if (map) stormStationSync(map, stormStations);
  }, [stormStations]);
  useEffect(() => {
    if (!stormMode()) return;
    const map = mapRef.current;
    if (map) stormAlertSync(map, stormAlerts);
  }, [stormAlerts, stormAlertsVisible, stormAlertLabels, stormSelectedAlert]);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !stormAlertFocus) return;
    try {
      map.fitBounds(stormAlertFocus, {
        padding: { top: 70, bottom: 90, left: 60, right: 60 },
        maxZoom: 9,
        duration: 450,
      });
    } catch {
      // A degenerate geometry is handled by the console while remaining valid.
    }
    useStorm.getState().set({ alertFocusBounds: null });
  }, [stormAlertFocus]);

  useEffect(() => {
    const host = container.current;
    if (!host) return;

    const { setBounds, setMapStatus, setPosition } = useWorkspace.getState();
    let map: MapLibreMap | undefined;
    let dispose: (() => void) | undefined;
    const frame = requestAnimationFrame(() => {
      try {
        map = new MapLibreMap({
          container: host,
          attributionControl: false,
          minZoom: -1.5,
          maxZoom: 17,
          renderWorldCopies: false,
          trackResize: false,
          transformConstrain: ({ lng, lat }, zoom) => ({
            center: new LngLat(
              Math.max(-180, Math.min(180, lng)),
              Math.max(-85, Math.min(85, lat)),
            ),
            zoom: Math.max(-1.5, Math.min(17, zoom)),
          }),
          dragRotate: false,
          pitchWithRotate: false,
          touchPitch: false,
        });
      } catch {
        setMapStatus("error");
        return;
      }
      const instance = map;
      const stopAircraftAnimation = startAircraftAnimation(
        instance,
        confirmedPositions,
      );
      mapRef.current = instance;
      instance.touchZoomRotate.disableRotation();
      instance.addControl(
        new AttributionControl({ compact: false }),
        "bottom-right",
      );
      instance
        .getCanvas()
        .setAttribute("aria-label", "Interactive geographic map canvas");
      const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
      const duration = () => (motion.matches ? 0 : 450);
      const { preset, cameraRequest } = useWorkspace.getState();
      let fittedPreset: Preset | null =
        cameraRequest?.type === "focus" ? null : preset;
      const observer = new ResizeObserver(() => {
        instance.resize();
        if (fittedPreset) setCamera(instance, fittedPreset, 0);
      });
      observer.observe(host);

      let active = true;
      let request: AbortController | undefined;
      let timeout: ReturnType<typeof setTimeout> | undefined;
      let mode: "openfreemap" | "local" | "fallback" = "local";
      let canLoadStyle = false;

      const updatePosition = () => {
        const center = instance.getCenter().wrap();
        setPosition({
          longitude: center.lng,
          latitude: center.lat,
          zoom: instance.getZoom(),
        });
        const view = instance.getBounds();
        setBounds([
          Math.max(-180, view.getWest()),
          Math.max(-85, view.getSouth()),
          Math.min(180, view.getEast()),
          Math.min(85, view.getNorth()),
        ]);
        if (stormMode()) updateAtmosphereBounds(instance);
        if (skylineMode) updateSkylineWeatherBounds(instance);
      };

      const loadLocal = (reason: "local" | "fallback") => {
        request?.abort();
        clearTimeout(timeout);
        mode = reason;
        canLoadStyle = true;
        instance.setStyle(localStyle, { diff: false });
        timeout = setTimeout(() => setMapStatus("error"), 8_000);
      };

      async function startBasemap() {
        request?.abort();
        clearTimeout(timeout);
        setMapStatus("loading");
        if (useWorkspace.getState().basemap === "local") {
          loadLocal("local");
          return;
        }
        mode = "openfreemap";
        canLoadStyle = false;
        const pending = new AbortController();
        request = pending;
        timeout = setTimeout(() => loadLocal("fallback"), 8_000);
        try {
          const style = await loadOpenFreeMap(pending.signal);
          if (pending.signal.aborted) return;
          canLoadStyle = true;
          instance.setStyle(style, { diff: false });
        } catch {
          if (!pending.signal.aborted) loadLocal("fallback");
        }
      }

      instance.on("style.load", () => {
        if (!canLoadStyle) return;
        installOverlays(instance);
        installStormAtmosphere(instance);
        if (stormMode()) {
          atmosphereSync(instance);
          installStormRadar(instance);
          installStormAlerts(instance);
          stormAlertSync(instance, currentStormAlerts());
          installStormStations(instance);
          stormStationSync(instance, currentStormStations());
        }
        stormLocationSync(instance, currentStormLocations());
        aviationSync(instance);
        installAirportLayers(instance);
        airportSync(instance);
        if (skylineMode) skylineWeatherSync(instance);
        setEarthquakeMarkers(instance, currentEarthquakes());
        syncOverlays(instance, useWorkspace.getState());
      });
      instance.on("idle", () => {
        if (!canLoadStyle || !instance.getLayer("nexus-grid")) return;
        clearTimeout(timeout);
        setMapStatus(mode);
        updatePosition();
      });
      instance.on("error", (event) => {
        const sourceId = (event as { sourceId?: string }).sourceId;
        if (skylineMode && isSkylineWeatherSource(sourceId)) return;
        if (isStormAtmosphereSource(sourceId)) {
          useAtmosphereStore.getState().setSatelliteError(true);
          return;
        }
        if (isStormRadarSource(sourceId)) {
          useStorm.getState().set({ tilesFailed: true });
          return;
        }
        const { error } = event;
        if (
          !canLoadStyle ||
          (error instanceof Error && error.name === "AbortError")
        )
          return;
        const failedMode = mode;
        queueMicrotask(() => {
          if (!active || mode !== failedMode || !canLoadStyle) return;
          if (failedMode === "openfreemap") loadLocal("fallback");
          else {
            canLoadStyle = false;
            clearTimeout(timeout);
            setMapStatus("error");
          }
        });
      });
      instance.getCanvas().addEventListener("webglcontextlost", () => {
        if (!active) return;
        canLoadStyle = false;
        clearTimeout(timeout);
        setMapStatus("error");
      });
      instance.on("movestart", ({ originalEvent }) => {
        if (originalEvent) {
          fittedPreset = null;
          useSkyline.getState().set({ follow: false });
        }
      });
      instance.on("moveend", updatePosition);
      instance.on("click", ({ point }) => {
        if (stormMode()) {
          const plane = aircraftHit(instance, point);
          if (plane?.clusterId !== undefined && plane.coordinates) {
            const source =
              instance.getSource<import("maplibre-gl").GeoJSONSource>(
                "skyline-aircraft",
              );
            fittedPreset = null;
            void source
              ?.getClusterExpansionZoom(plane.clusterId)
              .then((zoom) =>
                instance.easeTo({
                  center: plane.coordinates!,
                  zoom,
                  duration: duration(),
                }),
              )
              .catch(() => {});
            return;
          }
          if (plane?.identifier) {
            useStorm.getState().selectAircraft(plane.identifier);
            return;
          }
          if (useStorm.getState().airportsVisible) {
            const airport = airportIntelHit(instance, point);
            if (airport) {
              useStorm.getState().selectAirport(airport);
              return;
            }
          }
          const alertId = stormAlertHit(instance, point);
          if (alertId !== null) {
            useStorm.getState().selectAlert(alertId);
            return;
          }
          const stationHit = stormStationHit(instance, point);
          if (stationHit) {
            if (stationHit.kind === "station") {
              const found = currentStormStations().find(
                (item) => item.station_identifier === stationHit.identifier,
              );
              if (found) {
                useStorm
                  .getState()
                  .selectStation(
                    found.station_identifier,
                    { longitude: found.longitude, latitude: found.latitude },
                    { name: found.name, timezone: found.timezone },
                  );
              }
            }
            return;
          }
          const slug = stormLocationHit(instance, point);
          const location = currentStormLocations().find(
            (item) => item.slug === slug,
          );
          if (location) {
            useStorm.getState().selectLocation(
              location.slug,
              {
                longitude: location.longitude,
                latitude: location.latitude,
              },
              { name: location.name, timezone: location.timezone },
            );
            return;
          }
          const point3d = instance.unproject(point);
          if (atmosphereInspect(point3d.lat, point3d.lng)) return;
          useStorm.getState().selectPoint({
            longitude: point3d.lng,
            latitude: point3d.lat,
          });
          return;
        }
        if (instance.getLayer("skyline-planes")) {
          const hit = instance.queryRenderedFeatures(point, {
            layers: [
              "skyline-planes",
              "skyline-unknown-track",
              "skyline-clusters",
              "skyline-selected",
            ],
          })[0];
          if (
            hit?.properties.cluster_id !== undefined &&
            hit.geometry.type === "Point"
          ) {
            const source =
              instance.getSource<import("maplibre-gl").GeoJSONSource>(
                "skyline-aircraft",
              );
            fittedPreset = null;
            void source
              ?.getClusterExpansionZoom(hit.properties.cluster_id)
              .then((zoom) =>
                instance.easeTo({
                  center:
                    hit.geometry.type === "Point"
                      ? (hit.geometry.coordinates as [number, number])
                      : instance.getCenter(),
                  zoom,
                  duration: duration(),
                }),
              )
              .catch(() => {});
            return;
          }
          if (hit?.properties.identifier) {
            useWorkspace.getState().selectItem(null);
            useSkyline.getState().set({ selected: hit.properties.identifier });
            return;
          }
        }
        const airport = airportMode() ? airportHit(instance, point) : null;
        if (airport) {
          const selected = airportItems().find(
            (item) => item.icao === airport.icao,
          );
          useAirportPreferences.getState().set({
            selectedAirport: airport.icao,
            lastAirport: airport.icao,
            selectedRunway: null,
          });
          navigate("/skyline/airports/" + airport.icao);
          if (selected) {
            fittedPreset = null;
            useWorkspace.getState().focusItem(
              {
                kind: "place",
                id: airport.icao,
                title: airport.icao,
                region: "Aviation",
                coordinates: [selected.longitude, selected.latitude],
              },
              11,
            );
          }
          return;
        }
        if (
          skylineMode &&
          useSkylineWeather.getState().alerts &&
          stormAlertHit(instance, point) !== null
        ) {
          navigate(`/storm?alert=${stormAlertHit(instance, point)}`);
          return;
        }
        const radarAirport = radarMode()
          ? radarAirportHit(instance, point)
          : null;
        if (radarAirport) {
          useAirportPreferences.getState().set({
            selectedAirport: radarAirport,
            lastAirport: radarAirport,
            selectedRunway: null,
          });
          navigate("/skyline/airports/" + radarAirport);
          return;
        }
        const quake = earthquakeHit(instance, point.x, point.y);
        if (
          quake?.geometry.type === "Point" &&
          typeof quake.properties.cluster_id === "number"
        ) {
          const [longitude, latitude] = quake.geometry.coordinates;
          fittedPreset = null;
          void expandEarthquakeCluster(
            instance,
            quake.properties.cluster_id,
            [longitude, latitude],
            duration(),
          );
          return;
        }
        if (quake) {
          const selected = currentEarthquakes().find(
            (event) => event.eventId === quake.properties.eventId,
          );
          if (selected) {
            selectFeature(selected);
            return;
          }
        }
        const item = hitFeature(instance, point.x, point.y);
        if (item) selectFeature(item);
      });
      instance.on("mousemove", ({ point }) => {
        const aircraftHovering =
          instance.getLayer("skyline-planes") &&
          instance.queryRenderedFeatures(point, {
            layers: [
              "skyline-planes",
              "skyline-unknown-track",
              "skyline-clusters",
            ],
          }).length > 0;
        const airportHover =
          (airportMode() && !!airportHit(instance, point)) ||
          (radarMode() && !!radarAirportHit(instance, point));
        const stormHover =
          stormMode() &&
          (!!aircraftHit(instance, point) ||
            (useStorm.getState().airportsVisible &&
              !!airportIntelHit(instance, point)));
        instance.getCanvas().style.cursor =
          aircraftHovering ||
          airportHover ||
          stormHover ||
          (skylineMode &&
            useSkylineWeather.getState().alerts &&
            stormAlertHit(instance, point) !== null) ||
          (stormMode() &&
            (stormAlertHit(instance, point) !== null ||
              stormStationHit(instance, point, false) ||
              stormLocationHit(instance, point))) ||
          earthquakeHit(instance, point.x, point.y) ||
          hitFeature(instance, point.x, point.y)
            ? "pointer"
            : "";
      });

      const subscribeStorm = useStorm.subscribe((state, previous) => {
        if (!stormMode()) return;
        if (
          state.frameIndex !== previous.frameIndex ||
          state.provider !== previous.provider ||
          state.product !== previous.product ||
          state.visible !== previous.visible ||
          state.opacity !== previous.opacity
        )
          syncStormRadar(instance);
        if (state.selectedLocation !== previous.selectedLocation)
          stormLocationSync(instance, currentStormLocations());
        if (state.selectedStation !== previous.selectedStation)
          stormStationSync(instance, currentStormStations());
        if (
          state.selectedAlertId !== previous.selectedAlertId ||
          state.alertsVisible !== previous.alertsVisible ||
          state.alertLabels !== previous.alertLabels
        )
          stormAlertSync(instance, currentStormAlerts());
        if (
          state.selectedAircraft !== previous.selectedAircraft ||
          state.aircraftVisible !== previous.aircraftVisible ||
          state.aircraftLabels !== previous.aircraftLabels ||
          state.aircraftTrails !== previous.aircraftTrails
        )
          aviationSync(instance);
        if (
          state.selectedAirport !== previous.selectedAirport ||
          state.airportsVisible !== previous.airportsVisible
        )
          airportSync(instance);
      });
      const subscribeWeather = useSkylineWeather.subscribe(
        (state, previous) => {
          if (!skylineMode) return;
          if (
            state.radar !== previous.radar ||
            state.alerts !== previous.alerts ||
            state.satellite !== previous.satellite ||
            state.temperature !== previous.temperature ||
            state.radarOpacity !== previous.radarOpacity ||
            state.alertLabels !== previous.alertLabels ||
            state.satelliteOpacity !== previous.satelliteOpacity ||
            state.temperatureOpacity !== previous.temperatureOpacity
          )
            skylineWeatherSync(instance);
        },
      );
      const subscribeAtmosphere = useAtmosphereStore.subscribe(
        (state, previous) => {
          if (!stormMode()) return;
          if (
            state.enabled !== previous.enabled ||
            state.opacity !== previous.opacity ||
            state.selectedTime !== previous.selectedTime ||
            state.satelliteTime !== previous.satelliteTime
          ) {
            useAtmosphereStore.getState().setSatelliteError(false);
            atmosphereSync(instance);
          }
        },
      );
      const subscribe = useWorkspace.subscribe((state, previous) => {
        if (state.basemap !== previous.basemap) void startBasemap();
        syncOverlays(instance, state, previous);
        const camera = state.cameraRequest;
        if (!camera || camera === previous.cameraRequest) return;
        if (camera.type !== "focus")
          useSkyline.getState().set({ follow: false });
        fittedPreset = camera.type === "preset" ? camera.preset : null;
        if (camera.type === "preset")
          setCamera(instance, camera.preset, duration());
        if (camera.type === "zoom")
          instance.zoomTo(instance.getZoom() + camera.direction, {
            duration: duration(),
          });
        if (camera.type === "focus")
          instance.easeTo({
            center: camera.item.coordinates,
            zoom: Math.max(
              instance.getZoom(),
              camera.zoom ?? (camera.item.kind === "earthquake" ? 6 : 5),
            ),
            duration: duration(),
          });
      });
      if (cameraRequest?.type === "focus")
        instance.jumpTo({
          center: cameraRequest.item.coordinates,
          zoom:
            cameraRequest.zoom ??
            (cameraRequest.item.kind === "earthquake" ? 6 : 5),
        });
      else setCamera(instance, preset, 0);
      updatePosition();
      void startBasemap();
      dispose = () => {
        active = false;
        stopAircraftAnimation();
        request?.abort();
        clearTimeout(timeout);
        subscribeStorm();
        subscribeAtmosphere();
        subscribeWeather();
        subscribe();
        observer.disconnect();
      };
    });
    return () => {
      cancelAnimationFrame(frame);
      dispose?.();
      mapRef.current = null;
      map?.remove();
    };
  }, [retryVersion, skylineMode]);

  const mapUsable = status !== "loading" && status !== "error";
  return (
    <>
      <div
        ref={container}
        className="map-viewport"
        role="region"
        aria-label="Interactive world map"
        aria-busy={status === "loading"}
      />
      {status === "loading" && (
        <p className="map-notice" role="status">
          Loading basemap…
        </p>
      )}
      {status === "fallback" && (
        <div className="map-notice map-warning">
          <span role="status">
            OpenFreeMap unavailable. Using local geography.
          </span>
          <button
            type="button"
            onClick={() => useWorkspace.getState().retryMap()}
          >
            Retry
          </button>
        </div>
      )}
      {status === "error" && (
        <div className="map-notice map-warning">
          <span role="status">
            Could not render the basemap. Check WebGL support and retry.
          </span>
          <button
            type="button"
            onClick={() => useWorkspace.getState().retryMap()}
          >
            Retry
          </button>
        </div>
      )}
      <div className="map-tools" role="group" aria-label="Map controls">
        <button
          className="icon-button"
          type="button"
          aria-label="Zoom in"
          title="Zoom in"
          disabled={!mapUsable}
          onClick={() => useWorkspace.getState().zoom(1)}
        >
          <Plus size={17} />
        </button>
        <button
          className="icon-button"
          type="button"
          aria-label="Zoom out"
          title="Zoom out"
          disabled={!mapUsable}
          onClick={() => useWorkspace.getState().zoom(-1)}
        >
          <Minus size={17} />
        </button>
        <button
          className="icon-button"
          type="button"
          aria-label="Reset camera"
          title="Reset camera to preset"
          disabled={!mapUsable}
          onClick={() =>
            useWorkspace.getState().choosePreset(useWorkspace.getState().preset)
          }
        >
          <LocateFixed size={17} />
        </button>
      </div>
      {position && mapUsable && (
        <div className="coordinates" aria-label="Map position">
          <span>
            {formatCoordinate(position.latitude, "N", "S")} <i>/</i>{" "}
            {formatCoordinate(position.longitude, "E", "W")}
          </span>
          <span>Zoom {position.zoom.toFixed(1)}</span>
        </div>
      )}
    </>
  );
}
