import { RefreshCw } from "lucide-react";
import {
  useAtmosphereField,
  useAtmosphereLayers,
  useAtmosphereSatellite,
} from "./api";
import {
  fieldRange,
  layerIsSatellite,
  nearestTimeIndex,
  pressureDisplay,
  sampledLayerIds,
  satelliteLayerIds,
  satelliteProductId,
  scalarRangeLabel,
  speedDisplay,
  temperatureDisplay,
  windTravelBearing,
  type AtmosphereLayer,
  type AtmosphereField,
} from "./atmosphere";
import { useAtmosphereStore } from "./atmosphereStore";
import { useStorm } from "./store";
import { formatUtc } from "./timeline";

function ageLabel(value: string | null | undefined) {
  if (!value) return "not retrieved";
  const seconds = Math.max(0, (Date.now() - Date.parse(value)) / 1000);
  if (seconds < 90) return `${Math.round(seconds)} s ago`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} min ago`;
  return `${(seconds / 3600).toFixed(1)} h ago`;
}

function legendGradient(layer: AtmosphereLayer) {
  const stops = layer.legend?.stops ?? [];
  if (!stops.length) return "transparent";
  const min = stops[0].value;
  const max = stops[stops.length - 1].value;
  return stops
    .map(
      (stop) =>
        `${stop.color} ${((stop.value - min) / Math.max(1e-6, max - min)) * 100}%`,
    )
    .join(", ");
}

function LayerLegend({
  layer,
  field,
  timeIndex,
  fahrenheit,
  inHg,
  imperialWind,
}: {
  layer: AtmosphereLayer;
  field: AtmosphereField | undefined;
  timeIndex: number;
  fahrenheit: boolean;
  inHg: boolean;
  imperialWind: boolean;
}) {
  if (!layer.legend) return null;
  const range = field
    ? fieldRange(field, timeIndex, layer.variable ?? layer.id)
    : null;
  const stops = layer.legend.stops;
  return (
    <div className="storm-atmo-legend">
      <div className="storm-legend-head">
        <span>{layer.legend.title}</span>
        <span className="storm-legend-unit">{layer.legend.unit}</span>
      </div>
      <div
        className="storm-legend-bar"
        style={{
          background: `linear-gradient(90deg, ${legendGradient(layer)})`,
        }}
        role="img"
        aria-label={`${layer.legend.title} colour scale`}
      />
      <div className="storm-legend-scale" aria-hidden="true">
        <span>{stops[0]?.label}</span>
        <span>{stops[Math.floor(stops.length / 2)]?.label}</span>
        <span>{stops.at(-1)?.label}</span>
      </div>
      {layer.id === "wind" ? (
        <p className="storm-note">
          Vectors point in travel direction (wind from +180°). Range over the
          retrieved grid:{" "}
          {range
            ? `${speedDisplay(range.min, imperialWind)!.toFixed(1)}–${speedDisplay(
                range.max,
                imperialWind,
              )!.toFixed(1)} ${imperialWind ? "mph" : "m/s"}`
            : "not loaded"}
          . {layer.legend.note}
        </p>
      ) : (
        <p className="storm-note">
          {scalarRangeLabel(layer, range, fahrenheit, inHg)} over the retrieved
          grid. {layer.legend.note}
        </p>
      )}
    </div>
  );
}

function LayerRow({ layer }: { layer: AtmosphereLayer }) {
  const enabled = useAtmosphereStore((state) =>
    state.enabled.includes(layer.id),
  );
  const opacity = useAtmosphereStore((state) => state.opacity[layer.id]);
  const toggle = useAtmosphereStore((state) => state.toggleLayer);
  const setOpacity = useAtmosphereStore((state) => state.setOpacity);
  return (
    <div className={`storm-atmo-layer${enabled ? " active" : ""}`}>
      <label className="storm-toggle">
        <span>
          {layer.name}
          <small>
            {layer.provider === "nasa_gibs"
              ? "GOES-East · observation"
              : `ECMWF IFS · ${layer.units}`}
          </small>
        </span>
        <input
          type="checkbox"
          checked={enabled}
          disabled={!layer.available}
          onChange={() => toggle(layer.id)}
        />
      </label>
      {enabled && (
        <label className="storm-slider compact">
          <span>
            Opacity{" "}
            <b>{Math.round((opacity ?? layer.default_opacity) * 100)}%</b>
          </span>
          <input
            type="range"
            min={0.1}
            max={1}
            step={0.05}
            value={opacity ?? layer.default_opacity}
            aria-label={`${layer.name} opacity`}
            onChange={(event) =>
              setOpacity(layer.id, Number(event.target.value))
            }
          />
        </label>
      )}
    </div>
  );
}

export default function AtmospherePanel({
  compact = false,
}: {
  compact?: boolean;
}) {
  const layersQuery = useAtmosphereLayers();
  const enabled = useAtmosphereStore((state) => state.enabled);
  const quality = useAtmosphereStore((state) => state.quality);
  const selectedTime = useAtmosphereStore((state) => state.selectedTime);
  const satelliteTime = useAtmosphereStore((state) => state.satelliteTime);
  const fahrenheit = useAtmosphereStore((state) => state.fahrenheit);
  const inHg = useAtmosphereStore((state) => state.inHg);
  const imperialWind = useAtmosphereStore((state) => state.imperialWind);
  const fieldBbox = useAtmosphereStore((state) => state.fieldBbox);
  const inspection = useAtmosphereStore((state) => state.inspection);
  const satelliteError = useAtmosphereStore((state) => state.satelliteError);
  const setQuality = useAtmosphereStore((state) => state.setQuality);
  const setSelectedTime = useAtmosphereStore((state) => state.setSelectedTime);
  const setSatelliteTime = useAtmosphereStore(
    (state) => state.setSatelliteTime,
  );
  const setFahrenheit = useAtmosphereStore((state) => state.setFahrenheit);
  const setInHg = useAtmosphereStore((state) => state.setInHg);
  const setImperialWind = useAtmosphereStore((state) => state.setImperialWind);
  const setInspection = useAtmosphereStore((state) => state.setInspection);
  const sampledActive = enabled.some((id) =>
    sampledLayerIds.includes(id as (typeof sampledLayerIds)[number]),
  );
  const satelliteActive = enabled.find((id) =>
    satelliteLayerIds.includes(id as (typeof satelliteLayerIds)[number]),
  );
  const fieldQuery = useAtmosphereField(fieldBbox, quality, sampledActive);
  const satelliteQuery = useAtmosphereSatellite(Boolean(satelliteActive));
  const field = sampledActive ? fieldQuery.data : undefined;
  const satellite = satelliteActive ? satelliteQuery.data : undefined;
  const registry = layersQuery.data?.items ?? [];
  const activeLayers = registry.filter((layer) => enabled.includes(layer.id));
  const modelLayers = registry.filter((layer) => !layerIsSatellite(layer));
  const satelliteLayers = registry.filter((layer) => layerIsSatellite(layer));
  const timeIndex = field
    ? nearestTimeIndex(field.valid_times, selectedTime)
    : 0;
  const fieldTime = field?.valid_times[timeIndex] ?? null;
  const satelliteProduct = satellite?.products.find(
    (product) => product.id === satelliteProductId(satelliteActive),
  );
  const satelliteFrameIndex = satelliteProduct
    ? nearestTimeIndex(satelliteProduct.frames, satelliteTime)
    : 0;
  const satelliteFrame = satelliteProduct?.frames[satelliteFrameIndex] ?? null;
  const radarFrame = useStorm(
    (state) => state.frames[state.frameIndex] ?? null,
  );
  const mismatchMinutes =
    fieldTime && satelliteFrame
      ? Math.round(
          Math.abs(Date.parse(fieldTime) - Date.parse(satelliteFrame)) / 60000,
        )
      : null;
  const legendLayers = activeLayers.filter(
    (layer) => layer.kind === "vector" || layer.kind === "scalar",
  );
  const providerIssue =
    fieldQuery.isError || satelliteQuery.isError || layersQuery.isError;

  return (
    <div className="storm-atmosphere-body">
      <section>
        <div className="storm-atmo-heading">
          <h2 className="sheet-heading">Atmosphere</h2>
          <span className="storm-atmo-badge">sampled model + satellite</span>
        </div>
        <p className="storm-note">
          Wind, temperature and pressure are sampled ECMWF IFS 0.25° forecasts
          on a viewport lattice. They are not a continuous high-resolution
          raster. Satellite imagery is a provider-rendered GOES-East product.
        </p>
        <div className="storm-atmo-status">
          <span className={`storm-chip ${field?.state ?? "unavailable"}`}>
            {field?.state ?? "no field"}
          </span>
          <span>
            {field ? `valid ${formatUtc(fieldTime ?? "")}` : "No field loaded"}
          </span>
          <span>{field ? `${field.sample_count} samples` : "—"}</span>
        </div>
        {providerIssue && (
          <p className="storm-note warn">
            An atmospheric provider is unavailable. Existing verified layers
            remain usable; no synthetic field is substituted.
          </p>
        )}
      </section>

      <section>
        <h2 className="sheet-heading">Model fields</h2>
        {modelLayers.map((layer) => (
          <LayerRow key={layer.id} layer={layer} />
        ))}
        {!modelLayers.length && (
          <p className="storm-note">Atmospheric layer catalog unavailable.</p>
        )}
        <label className="storm-field">
          <span>Viewport grid</span>
          <select
            value={quality}
            onChange={(event) =>
              setQuality(event.target.value as typeof quality)
            }
          >
            <option value="low">Low · 7×7 max · homelab</option>
            <option value="balanced">Balanced · 11×11 max</option>
            <option value="high">High · 15×15 max</option>
          </select>
        </label>
        {!fieldBbox && sampledActive && (
          <p className="storm-note">Waiting for the map viewport bounds.</p>
        )}
        {field && (
          <>
            <label className="storm-slider">
              <span>
                Forecast valid time <b>{formatUtc(fieldTime ?? "")}</b>
              </span>
              <input
                type="range"
                min={0}
                max={Math.max(0, field.valid_times.length - 1)}
                step={1}
                value={timeIndex}
                aria-label="Forecast valid time"
                onChange={(event) =>
                  setSelectedTime(
                    field.valid_times[Number(event.target.value)] ?? null,
                  )
                }
              />
            </label>
            <div className="storm-atmo-time-actions">
              <button
                type="button"
                className="storm-secondary-button"
                onClick={() => setSelectedTime(field.valid_times[0] ?? null)}
              >
                Analysis hour
              </button>
              <button
                type="button"
                className="storm-secondary-button"
                onClick={() =>
                  setSelectedTime(field.valid_times.at(-1) ?? null)
                }
              >
                +{field.forecast_hours - 1} h
              </button>
            </div>
            <dl className="storm-facts">
              <div>
                <dt>Source grid</dt>
                <dd>{field.source_resolution_deg.toFixed(2)}° ECMWF IFS</dd>
              </div>
              <div>
                <dt>Request lattice</dt>
                <dd>
                  {field.nx}×{field.ny} · {field.spacing_lon_deg.toFixed(1)}° ×{" "}
                  {field.spacing_lat_deg.toFixed(1)}°
                </dd>
              </div>
              <div>
                <dt>Forecast run</dt>
                <dd>not exposed by Open-Meteo</dd>
              </div>
              <div>
                <dt>Freshness</dt>
                <dd>
                  {field.cached ? "cached" : "fresh"} ·{" "}
                  {ageLabel(field.fetched_at)}
                </dd>
              </div>
            </dl>
            <p className="storm-note">
              Valid times are forecast valid times, not model issuance. No model
              run timestamp is invented. {field.caveat}
            </p>
            {field.stale && (
              <p className="storm-note warn">
                Provider refresh failed; showing the last bounded field with its
                original retrieval time.
              </p>
            )}
          </>
        )}
        {fieldQuery.isError && (
          <button
            type="button"
            className="storm-secondary-button full"
            onClick={() => void fieldQuery.refetch()}
          >
            <RefreshCw size={13} aria-hidden="true" /> Retry model field
          </button>
        )}
      </section>

      <section>
        <h2 className="sheet-heading">Satellite</h2>
        {satelliteLayers.map((layer) => (
          <LayerRow key={layer.id} layer={layer} />
        ))}
        {satelliteProduct && (
          <>
            <div className="storm-atmo-status">
              <span className={`storm-chip ${satelliteProduct.state}`}>
                {satelliteProduct.state}
              </span>
              <span>observed {formatUtc(satelliteFrame ?? "")}</span>
              <span>{ageLabel(satelliteFrame)}</span>
            </div>
            <label className="storm-slider">
              <span>
                Satellite frame <b>{formatUtc(satelliteFrame ?? "")}</b>
              </span>
              <input
                type="range"
                min={0}
                max={Math.max(0, satelliteProduct.frames.length - 1)}
                step={1}
                value={satelliteFrameIndex}
                aria-label="Satellite frame time"
                onChange={(event) =>
                  setSatelliteTime(
                    satelliteProduct.frames[Number(event.target.value)] ?? null,
                  )
                }
              />
            </label>
            <div className="storm-atmo-time-actions">
              <button
                type="button"
                className="storm-secondary-button"
                onClick={() =>
                  setSatelliteTime(satelliteProduct.frames[0] ?? null)
                }
              >
                Latest image
              </button>
              {fieldTime && satelliteProduct.frames.length > 0 && (
                <button
                  type="button"
                  className="storm-secondary-button"
                  onClick={() =>
                    setSatelliteTime(
                      satelliteProduct.frames[
                        nearestTimeIndex(satelliteProduct.frames, fieldTime)
                      ] ?? null,
                    )
                  }
                >
                  Align to model time
                </button>
              )}
            </div>
            <p className="storm-note">
              {satelliteProduct.temporal_support}.{" "}
              {satelliteProduct.attribution}. Visible imagery is daylight-only
              and is not precipitation radar.
            </p>
          </>
        )}
        {satelliteError && (
          <p className="storm-note warn">
            Satellite tiles failed to load. The imagery is unavailable rather
            than being replaced by a placeholder.
          </p>
        )}
        {satelliteQuery.isError && (
          <button
            type="button"
            className="storm-secondary-button full"
            onClick={() => void satelliteQuery.refetch()}
          >
            <RefreshCw size={13} aria-hidden="true" /> Retry satellite
          </button>
        )}
      </section>

      {legendLayers.length > 0 && (
        <section>
          <h2 className="sheet-heading">Legends</h2>
          {legendLayers.map((layer) => (
            <LayerLegend
              key={layer.id}
              layer={layer}
              field={field}
              timeIndex={timeIndex}
              fahrenheit={fahrenheit}
              inHg={inHg}
              imperialWind={imperialWind}
            />
          ))}
          <div className="storm-atmo-units">
            <label>
              <input
                type="checkbox"
                checked={fahrenheit}
                onChange={(event) => setFahrenheit(event.target.checked)}
              />
              °F
            </label>
            <label>
              <input
                type="checkbox"
                checked={inHg}
                onChange={(event) => setInHg(event.target.checked)}
              />
              inHg
            </label>
            <label>
              <input
                type="checkbox"
                checked={imperialWind}
                onChange={(event) => setImperialWind(event.target.checked)}
              />
              mph
            </label>
          </div>
        </section>
      )}

      <section>
        <h2 className="sheet-heading">Time coordination</h2>
        <dl className="storm-facts">
          <div>
            <dt>Radar frame</dt>
            <dd>{formatUtc(radarFrame?.frame_time ?? "")}</dd>
          </div>
          <div>
            <dt>Model valid</dt>
            <dd>{fieldTime ? formatUtc(fieldTime) : "not loaded"}</dd>
          </div>
          <div>
            <dt>Satellite image</dt>
            <dd>{satelliteFrame ? formatUtc(satelliteFrame) : "not loaded"}</dd>
          </div>
        </dl>
        {mismatchMinutes !== null && mismatchMinutes > 5 && (
          <p className="storm-note warn">
            Model and satellite differ by {mismatchMinutes} min. Layers are not
            presented as simultaneous.
          </p>
        )}
        <p className="storm-note">
          Radar is an observed provider frame. Satellite timestamps are the
          provider&apos;s actual image times. Model times are forecast valid
          times; the provider does not expose an issuance time here.
        </p>
      </section>

      {inspection && (
        <section>
          <div className="storm-atmo-heading">
            <h2 className="sheet-heading">Point sample</h2>
            <button
              type="button"
              className="storm-text-button"
              onClick={() => setInspection(null)}
            >
              Clear
            </button>
          </div>
          <p className="storm-note">
            {inspection.latitude.toFixed(2)}°, {inspection.longitude.toFixed(2)}
            ° → nearest sample {inspection.sampleLatitude.toFixed(2)}°,{" "}
            {inspection.sampleLongitude.toFixed(2)}° ·{" "}
            {inspection.distanceKm.toFixed(0)} km · valid{" "}
            {formatUtc(inspection.time)}
          </p>
          <dl className="storm-facts">
            {inspection.values.temperature !== undefined && (
              <div>
                <dt>Temperature</dt>
                <dd>
                  {temperatureDisplay(
                    inspection.values.temperature,
                    fahrenheit,
                  ) === null
                    ? "missing"
                    : `${temperatureDisplay(
                        inspection.values.temperature,
                        fahrenheit,
                      )!.toFixed(1)} ${fahrenheit ? "°F" : "°C"}`}
                </dd>
              </div>
            )}
            {inspection.values.wind_speed !== undefined && (
              <div>
                <dt>Wind</dt>
                <dd>
                  {inspection.values.wind_speed === null
                    ? "missing"
                    : `${speedDisplay(
                        inspection.values.wind_speed,
                        imperialWind,
                      )!.toFixed(1)} ${imperialWind ? "mph" : "m/s"} from ${
                        inspection.values.wind_direction?.toFixed(0) ?? "—"
                      }°`}
                </dd>
              </div>
            )}
            {inspection.values.wind_direction !== undefined && (
              <div>
                <dt>Travel direction</dt>
                <dd>
                  {inspection.values.wind_direction === null
                    ? "missing"
                    : `${windTravelBearing(
                        inspection.values.wind_direction,
                      ).toFixed(0)}°`}
                </dd>
              </div>
            )}
            {inspection.values.pressure_msl !== undefined && (
              <div>
                <dt>MSL pressure</dt>
                <dd>
                  {pressureDisplay(
                    inspection.values.pressure_msl,
                    inHg,
                  )?.toFixed(inHg ? 2 : 1) ?? "missing"}{" "}
                  {inHg ? "inHg" : "hPa"}
                </dd>
              </div>
            )}
            {inspection.values.surface_pressure !== undefined && (
              <div>
                <dt>Surface pressure</dt>
                <dd>
                  {pressureDisplay(
                    inspection.values.surface_pressure,
                    inHg,
                  )?.toFixed(inHg ? 2 : 1) ?? "missing"}{" "}
                  {inHg ? "inHg" : "hPa"}
                </dd>
              </div>
            )}
            {inspection.values.relative_humidity !== undefined && (
              <div>
                <dt>Humidity</dt>
                <dd>
                  {inspection.values.relative_humidity === null
                    ? "missing"
                    : `${inspection.values.relative_humidity.toFixed(0)}%`}
                </dd>
              </div>
            )}
            {inspection.values.precipitation !== undefined && (
              <div>
                <dt>Precipitation</dt>
                <dd>
                  {inspection.values.precipitation === null
                    ? "missing"
                    : `${inspection.values.precipitation.toFixed(1)} mm in valid hour`}
                </dd>
              </div>
            )}
            {inspection.values.wind_gusts !== undefined && (
              <div>
                <dt>Gusts</dt>
                <dd>
                  {inspection.values.wind_gusts === null
                    ? "missing"
                    : `${speedDisplay(
                        inspection.values.wind_gusts,
                        imperialWind,
                      )!.toFixed(1)} ${imperialWind ? "mph" : "m/s"}`}
                </dd>
              </div>
            )}
            {inspection.values.cloud_cover !== undefined && (
              <div>
                <dt>Cloud</dt>
                <dd>
                  {inspection.values.cloud_cover === null
                    ? "missing"
                    : `${inspection.values.cloud_cover.toFixed(0)}%`}
                </dd>
              </div>
            )}
          </dl>
        </section>
      )}

      {!compact && (
        <p className="storm-note storm-attribution">
          ECMWF IFS via Open-Meteo (CC BY 4.0) · NASA GIBS / NOAA GOES-East.
          Sampled fields are interpolated for display only; hover/click
          inspection reports the nearest model sample.
        </p>
      )}
    </div>
  );
}
