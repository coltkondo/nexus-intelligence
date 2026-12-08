import { CloudSun, Radar, Satellite, TriangleAlert } from "lucide-react";
import {
  useAtmosphereField,
  useAtmosphereLayers,
  useAtmosphereSatellite,
  useStormAlertGeojson,
  useStormFrames,
} from "../storm/api";
import { formatUtc, type StormFrame } from "../storm/timeline";
import { useHealth, useSkyline, useTrail } from "./api";
import { useSkylineWeather } from "./weather";

function stamp(value: string | null | undefined) {
  return value
    ? `${formatUtc(value, false).replace(/Z$/, "")} UTC`
    : "Unavailable";
}

function latestRadarFrame(
  data: ReturnType<typeof useStormFrames>["data"],
): StormFrame | null {
  return (data?.frames ?? [])
    .filter(
      (frame) =>
        frame.provider === "nowcoast" &&
        frame.product === "conus_base_reflectivity_mosaic",
    )
    .reduce<StormFrame | null>(
      (latest, frame) =>
        !latest || Date.parse(frame.frame_time) > Date.parse(latest.frame_time)
          ? frame
          : latest,
      null,
    );
}

/**
 * Every active weather layer shows its own resolved time. Aviation freshness
 * is displayed beside it, never substituted for it.
 */
export function SkylineWeatherTimestamps() {
  const prefs = useSkylineWeather();
  const health = useHealth();
  const selected = useSkyline((state) => state.selected);
  const trail = useTrail();
  const frames = useStormFrames("nowcoast", 1, prefs.radar);
  const alerts = useStormAlertGeojson(prefs.alerts);
  const satellite = useAtmosphereSatellite(prefs.satellite);
  const layers = useAtmosphereLayers(prefs.satellite || prefs.temperature);
  const field = useAtmosphereField(
    prefs.fieldBbox,
    "balanced",
    prefs.temperature,
  );
  const radar = latestRadarFrame(frames.data);
  const geocolor = satellite.data?.products.find(
    (product) => product.id === "geocolor",
  );
  const alertSent = (alerts.data?.features ?? []).reduce<string | null>(
    (latest, feature) => {
      const value = feature.properties.sent_at;
      if (!value) return latest;
      return !latest || Date.parse(value) > Date.parse(latest) ? value : latest;
    },
    null,
  );
  const latestTrail = trail.data?.points.at(-1);
  const rows: { id: string; label: string; time: string; state?: string }[] = [
    {
      id: "aviation",
      label: "Aircraft collection",
      time: stamp(health.data?.last_success_at),
      state: health.data?.state,
    },
  ];
  if (selected) {
    rows.push({
      id: "aircraft",
      label: `Selected aircraft · ${selected}`,
      time: stamp(latestTrail?.observed_at),
      state: latestTrail?.stale ? "stale" : "observed",
    });
  }
  if (prefs.radar) {
    rows.push({
      id: "radar",
      label: "Radar frame",
      time: radar ? stamp(radar.frame_time) : "No archived frame",
      state: frames.isError ? "unavailable" : radar ? "observation" : "empty",
    });
  }
  if (prefs.alerts) {
    rows.push({
      id: "alerts",
      label: "Official alerts",
      time: alerts.data
        ? `feed ${stamp(alerts.data.generated_at)}${alertSent ? ` · newest issued ${stamp(alertSent)}` : ""}`
        : "Official alert feed unavailable",
      state: alerts.data?.feed_state ?? "unavailable",
    });
  }
  if (prefs.satellite) {
    rows.push({
      id: "satellite",
      label: `Satellite · ${geocolor?.name ?? "GeoColor"}`,
      time: geocolor
        ? stamp(geocolor.latest_time)
        : "No provider frame available",
      state: geocolor?.state ?? "unavailable",
    });
  }
  if (prefs.temperature) {
    const valid = field.data?.valid_times[0];
    rows.push({
      id: "temperature",
      label: "Surface temperature",
      time: valid ? `${stamp(valid)} valid` : "Model field not loaded",
      state: field.data?.state ?? "unavailable",
    });
  }
  if (!prefs.radar && !prefs.alerts && !prefs.satellite && !prefs.temperature)
    return null;
  return (
    <dl className="skyline-weather-times" aria-label="Weather layer timestamps">
      {rows.map((row) => (
        <div key={row.id}>
          <dt>{row.label}</dt>
          <dd>
            {row.time}
            {row.state ? <small> · {row.state}</small> : null}
          </dd>
        </div>
      ))}
      {layers.isError && (
        <div className="warning">
          <dt>Atmosphere registry</dt>
          <dd>Unavailable</dd>
        </div>
      )}
    </dl>
  );
}

export function SkylineWeatherControls() {
  const prefs = useSkylineWeather();
  return (
    <section className="skyline-weather-controls" aria-label="Weather overlays">
      <header>
        <h2>
          <CloudSun size={15} aria-hidden="true" /> Weather overlays
        </h2>
        <small>Stored STORM archive · timestamps stay separate</small>
      </header>
      <div className="skyline-weather-toggles">
        <label>
          <input
            type="checkbox"
            checked={prefs.radar}
            onChange={(event) => prefs.set({ radar: event.target.checked })}
          />
          <Radar size={13} aria-hidden="true" /> Radar
        </label>
        <label>
          <input
            type="checkbox"
            checked={prefs.alerts}
            onChange={(event) => prefs.set({ alerts: event.target.checked })}
          />
          <TriangleAlert size={13} aria-hidden="true" /> Official alerts
        </label>
        <label>
          <input
            type="checkbox"
            checked={prefs.satellite}
            onChange={(event) => prefs.set({ satellite: event.target.checked })}
          />
          <Satellite size={13} aria-hidden="true" /> Satellite
        </label>
        <label>
          <input
            type="checkbox"
            checked={prefs.temperature}
            onChange={(event) =>
              prefs.set({ temperature: event.target.checked })
            }
          />
          Surface temperature
        </label>
        <label>
          <input
            type="checkbox"
            checked={prefs.alertLabels}
            disabled={!prefs.alerts}
            onChange={(event) =>
              prefs.set({ alertLabels: event.target.checked })
            }
          />
          Alert labels
        </label>
      </div>
      <label className="skyline-weather-opacity">
        Radar opacity <b>{Math.round(prefs.radarOpacity * 100)}%</b>
        <input
          type="range"
          min={0.15}
          max={0.9}
          step={0.05}
          value={prefs.radarOpacity}
          aria-label="Radar opacity"
          onChange={(event) =>
            prefs.set({ radarOpacity: Number(event.target.value) })
          }
        />
      </label>
      <p>
        Weather renders beneath aircraft symbols and labels. Click an official
        alert area to open it in the STORM console.
      </p>
      <SkylineWeatherTimestamps />
    </section>
  );
}
