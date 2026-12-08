import type { Map as MapLibreMap, RasterTileSource } from "maplibre-gl";
import type {
  AtmosphereField,
  AtmosphereLayersResponse,
  SatelliteResponse,
} from "../storm/atmosphere";
import { syncStormAtmosphere } from "../storm/atmosphereMap";
import type { StormAlertFeatureCollection } from "../storm/api";
import { installStormAlerts, syncStormAlerts } from "../storm/alertMap";
import { tileTemplate, type StormFrame } from "../storm/timeline";

const RADAR_SOURCE = "skyline-weather-radar";
const RADAR_LAYER = "skyline-weather-radar";
// Lowest aviation layer. Everything before this id stays beneath all SKYLINE
// aircraft, trail, airport and label layers.
const AIRCRAFT_LAYER = "skyline-estimate-segments";

const weatherLayers = [
  RADAR_LAYER,
  "storm-atmo-satellite",
  "storm-atmo-field-temperature",
  "storm-atmo-contour-pressure_msl",
  "storm-atmo-contour-pressure_msl-labels",
  "storm-alert-fill",
  "storm-alert-outline",
  "storm-alert-selected-fill",
  "storm-alert-selected-outline",
  "storm-alert-labels",
];

let radarTemplate: string | null = null;

function removeRadar(map: MapLibreMap) {
  if (map.getLayer(RADAR_LAYER)) map.removeLayer(RADAR_LAYER);
  if (map.getSource(RADAR_SOURCE)) {
    try {
      map.removeSource(RADAR_SOURCE);
    } catch {
      // A source still referenced by a pending render is removed on retry.
    }
  }
  radarTemplate = null;
}

function syncRadar(
  map: MapLibreMap,
  frame: StormFrame | null,
  opacity: number,
  visible: boolean,
) {
  if (!visible || !frame) {
    removeRadar(map);
    return;
  }
  const template = tileTemplate(
    frame.provider,
    frame.product,
    frame.frame_time,
  );
  const source = map.getSource(RADAR_SOURCE) as RasterTileSource | undefined;
  if (!source) {
    map.addSource(RADAR_SOURCE, {
      type: "raster",
      tiles: [template],
      tileSize: 256,
      minzoom: 0,
      maxzoom: 10,
      attribution: frame.attribution,
    });
    map.addLayer({
      id: RADAR_LAYER,
      type: "raster",
      source: RADAR_SOURCE,
      paint: { "raster-opacity": opacity, "raster-fade-duration": 0 },
    });
    radarTemplate = template;
  } else {
    if (radarTemplate !== template) {
      source.setTiles([template]);
      radarTemplate = template;
    }
    if (map.getLayer(RADAR_LAYER))
      map.setPaintProperty(RADAR_LAYER, "raster-opacity", opacity);
  }
}

function orderWeather(map: MapLibreMap) {
  if (!map.getLayer(AIRCRAFT_LAYER)) return;
  for (const id of weatherLayers) {
    if (!map.getLayer(id)) continue;
    try {
      map.moveLayer(id, AIRCRAFT_LAYER);
    } catch {
      // A style transition can invalidate the insertion point.
    }
  }
}

export function syncSkylineWeather(
  map: MapLibreMap,
  options: {
    active: boolean;
    radarFrame: StormFrame | null;
    radarVisible: boolean;
    radarOpacity: number;
    alerts: StormAlertFeatureCollection | undefined;
    alertsVisible: boolean;
    alertLabels: boolean;
    satellite: SatelliteResponse | undefined;
    layers: AtmosphereLayersResponse | undefined;
    field: AtmosphereField | undefined;
    satelliteEnabled: boolean;
    temperatureEnabled: boolean;
    satelliteOpacity: number;
    temperatureOpacity: number;
  },
) {
  if (!map.getStyle()) return;
  syncRadar(
    map,
    options.radarFrame,
    options.radarOpacity,
    options.radarVisible,
  );
  if (options.active && options.alertsVisible) {
    installStormAlerts(map);
    syncStormAlerts(map, options.alerts, null, true, options.alertLabels);
  } else if (map.getSource("storm-alert-areas")) {
    syncStormAlerts(map, options.alerts, null, false, false);
  }
  syncStormAtmosphere(map, {
    layers: options.layers,
    field: options.field,
    satellite: options.satellite,
    enabled: [
      ...(options.satelliteEnabled ? ["satellite_geocolor"] : []),
      ...(options.temperatureEnabled ? ["temperature"] : []),
    ],
    opacity: {
      satellite_geocolor: options.satelliteOpacity,
      temperature: options.temperatureOpacity,
    },
    selectedTime: options.field?.valid_times[0] ?? null,
    satelliteTime: null,
    active: options.active,
  });
  orderWeather(map);
}

export function isSkylineWeatherSource(sourceId: string | undefined) {
  return (
    sourceId === RADAR_SOURCE ||
    Boolean(sourceId?.startsWith("storm-atmo-")) ||
    sourceId === "storm-alert-areas"
  );
}
