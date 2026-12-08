import { AlertTriangle, Layers3, MapPin } from "lucide-react";
import { useWorkspace } from "../map/store";
import { presets, type Preset } from "../map/geography";
import { navigateToMap } from "../../navigation";
import { rangeOptions, useStorm, type StormProvider } from "./store";
import {
  coverageLabel,
  formatDayUtc,
  formatUtc,
  legendFor,
  type StormCoverage,
  type StormProduct,
} from "./timeline";
import type { StormLocation } from "./api";

const regionPresets: Preset[] = ["conus", "washington", "atlanta"];

const providerDefaults: Record<StormProvider, string> = {
  nowcoast: "conus_base_reflectivity_mosaic",
  iem: "n0q",
};

function stormProductLegend(product: StormProduct | undefined) {
  const legend = product ? legendFor(product.product) : null;
  if (!legend) return null;
  const stops = legend.stops;
  const gradient = stops
    .map(
      (stop, index) =>
        `${stop.color} ${(index / Math.max(1, stops.length - 1)) * 100}%`,
    )
    .join(", ");
  return (
    <div className="storm-legend-block">
      <div className="storm-legend-head">
        <span>{legend.title}</span>
        <span className="storm-legend-unit">{legend.unit}</span>
      </div>
      <div
        className="storm-legend-bar"
        style={{ background: `linear-gradient(90deg, ${gradient})` }}
        role="img"
        aria-label={`${legend.title} color scale from ${stops[0].dbz} to ${stops.at(-1)!.dbz} ${legend.unit}`}
      />
      <div className="storm-legend-scale" aria-hidden="true">
        <span>{stops[0].dbz}</span>
        <span>{stops[4]?.dbz}</span>
        <span>{stops[8]?.dbz}</span>
        <span>{stops.at(-1)!.dbz}+</span>
      </div>
      <p className="storm-note">{legend.note}</p>
    </div>
  );
}

export function StormLegend({
  product,
}: {
  product: StormProduct | undefined;
}) {
  return stormProductLegend(product);
}

export default function StormLayers({
  products,
  coverage,
  locations,
  onSelectLocation,
  onDone,
}: {
  products: StormProduct[];
  coverage: StormCoverage | null;
  locations: StormLocation[];
  onSelectLocation: (location: StormLocation) => void;
  onDone?: () => void;
}) {
  const provider = useStorm((state) => state.provider);
  const product = useStorm((state) => state.product);
  const visible = useStorm((state) => state.visible);
  const opacity = useStorm((state) => state.opacity);
  const rangeMinutes = useStorm((state) => state.rangeMinutes);
  const selectedLocation = useStorm((state) => state.selectedLocation);
  const alertsVisible = useStorm((state) => state.alertsVisible);
  const alertLabels = useStorm((state) => state.alertLabels);
  const aircraftVisible = useStorm((state) => state.aircraftVisible);
  const aircraftLabels = useStorm((state) => state.aircraftLabels);
  const aircraftTrails = useStorm((state) => state.aircraftTrails);
  const airportsVisible = useStorm((state) => state.airportsVisible);
  const activePreset = useWorkspace((state) => state.preset);
  const basemap = useWorkspace((state) => state.basemap);
  const store = useStorm.getState;
  const current = products.find((item) => item.product === product);
  const legend = stormProductLegend(current);

  return (
    <div className="storm-layers-body">
      <section>
        <h2 className="sheet-heading">Official alerts</h2>
        <label className="storm-toggle">
          <span>Show official alert areas</span>
          <input
            type="checkbox"
            checked={alertsVisible}
            onChange={(event) =>
              store().set({ alertsVisible: event.target.checked })
            }
          />
        </label>
        <label className="storm-toggle">
          <span>Show alert labels</span>
          <input
            type="checkbox"
            checked={alertLabels}
            onChange={(event) =>
              store().set({ alertLabels: event.target.checked })
            }
          />
        </label>
        <div
          className="storm-alert-layer-legend"
          aria-label="Alert area colors"
        >
          <span>
            <i className="extreme" /> Extreme
          </span>
          <span>
            <i className="severe" /> Severe
          </span>
          <span>
            <i className="moderate" /> Moderate
          </span>
          <span>
            <i className="minor" /> Minor
          </span>
        </div>
        <p className="storm-note">
          Warning areas have a stronger fill than watches and advisories.
          Selected areas are outlined in white. Official alert text is never
          altered.
        </p>
        <button
          type="button"
          className="storm-secondary-button full"
          onClick={() => {
            store().openAlerts();
            onDone?.();
          }}
        >
          <AlertTriangle size={13} aria-hidden="true" /> Open severe weather
          console
        </button>
      </section>

      <section>
        <h2 className="sheet-heading">Aviation overlays</h2>
        <label className="storm-toggle">
          <span>Observed aircraft</span>
          <input
            type="checkbox"
            checked={aircraftVisible}
            onChange={(event) =>
              store().set({ aircraftVisible: event.target.checked })
            }
          />
        </label>
        <label className="storm-toggle">
          <span>Aircraft labels</span>
          <input
            type="checkbox"
            checked={aircraftLabels}
            disabled={!aircraftVisible}
            onChange={(event) =>
              store().set({ aircraftLabels: event.target.checked })
            }
          />
        </label>
        <label className="storm-toggle">
          <span>Stored aircraft trails</span>
          <input
            type="checkbox"
            checked={aircraftTrails}
            disabled={!aircraftVisible}
            onChange={(event) =>
              store().set({ aircraftTrails: event.target.checked })
            }
          />
        </label>
        <label className="storm-toggle">
          <span>Airports and flight category</span>
          <input
            type="checkbox"
            checked={airportsVisible}
            onChange={(event) =>
              store().set({ airportsVisible: event.target.checked })
            }
          />
        </label>
        <p className="storm-note">
          These are the existing SKYLINE aircraft and airport caches, not a
          second ADS-B pipeline. Select an aircraft or airport on the map for
          its stored weather context and a link to the original SKYLINE
          inspector.
        </p>
      </section>

      <section>
        <h2 className="sheet-heading">Radar imagery</h2>
        <label className="storm-toggle">
          <span>Show radar layer</span>
          <input
            type="checkbox"
            checked={visible}
            onChange={(event) => store().set({ visible: event.target.checked })}
          />
        </label>
        <label className="storm-slider">
          <span>
            Opacity <b>{Math.round(opacity * 100)}%</b>
          </span>
          <input
            type="range"
            min={0.2}
            max={1}
            step={0.05}
            value={opacity}
            aria-label="Radar opacity"
            onChange={(event) =>
              store().set({ opacity: Number(event.target.value) })
            }
          />
        </label>
        <label className="storm-field">
          <span>Provider</span>
          <select
            value={provider}
            onChange={(event) => {
              const next = event.target.value as StormProvider;
              store().chooseProvider(next, providerDefaults[next]);
            }}
          >
            <option value="nowcoast">NOAA nowCOAST</option>
            <option value="iem">Iowa Mesonet (IEM)</option>
          </select>
        </label>
        <label className="storm-field">
          <span>Product</span>
          <select
            value={product}
            onChange={(event) =>
              store().chooseProvider(provider, event.target.value)
            }
          >
            {products.map((item) => (
              <option key={item.product} value={item.product}>
                {item.title}
              </option>
            ))}
            {!products.length && <option value={product}>No products</option>}
          </select>
        </label>
        <label className="storm-field">
          <span>History</span>
          <select
            value={rangeMinutes}
            onChange={(event) =>
              store().set({ rangeMinutes: Number(event.target.value) })
            }
          >
            {rangeOptions.map((option) => (
              <option key={option.minutes} value={option.minutes}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </section>

      <section>
        <h2 className="sheet-heading">Reflectivity</h2>
        {legend ?? (
          <p className="storm-note">
            No local color scale for this product. Imagery is rendered with the
            provider palette.
          </p>
        )}
        <dl className="storm-facts">
          <div>
            <dt>Coverage</dt>
            <dd>{coverageLabel(coverage)}</dd>
          </div>
          <div>
            <dt>Frames</dt>
            <dd>{current?.frame_count ?? 0} stored</dd>
          </div>
          <div>
            <dt>Newest</dt>
            <dd>
              {current?.newest_frame_at
                ? `${formatDayUtc(current.newest_frame_at)} ${formatUtc(current.newest_frame_at)}`
                : "Unavailable"}
            </dd>
          </div>
        </dl>
        {current?.attribution && (
          <p className="storm-attribution">
            {current.homepage ? (
              <a href={current.homepage} target="_blank" rel="noreferrer">
                {current.attribution}
              </a>
            ) : (
              current.attribution
            )}
            {current.license_name ? ` · ${current.license_name}` : ""}
          </p>
        )}
      </section>

      <section>
        <h2 className="sheet-heading">Regions</h2>
        <div className="preset-list" role="group" aria-label="Radar regions">
          {regionPresets.map((preset) => (
            <button
              key={preset}
              type="button"
              aria-pressed={activePreset === preset}
              onClick={() => {
                useWorkspace.getState().choosePreset(preset);
                navigateToMap();
                onDone?.();
              }}
            >
              <span className="preset-mark" aria-hidden="true" />
              {presets[preset].name}
            </button>
          ))}
        </div>
      </section>

      <section>
        <h2 className="sheet-heading">Saved locations</h2>
        {locations.length ? (
          <div className="storm-locations">
            {locations.map((location) => (
              <button
                key={location.slug}
                type="button"
                aria-pressed={location.slug === selectedLocation}
                onClick={() => onSelectLocation(location)}
              >
                <MapPin size={13} aria-hidden="true" />
                <span>{location.name}</span>
                <small>{location.timezone}</small>
              </button>
            ))}
          </div>
        ) : (
          <p className="storm-note">No saved STORM locations.</p>
        )}
      </section>

      <section>
        <h2 className="sheet-heading">Basemap</h2>
        <label className="storm-field">
          <span>
            <Layers3 size={14} aria-hidden="true" /> Base style
          </span>
          <select
            value={basemap}
            onChange={(event) =>
              useWorkspace
                .getState()
                .setBasemap(event.target.value === "local" ? "local" : "online")
            }
          >
            <option value="online">OpenFreeMap Dark</option>
            <option value="local">Local geography</option>
          </select>
        </label>
        <p className="storm-note">
          Radar tiles load through the NEXUS API from archived frames. Panning
          and zooming never contact a provider directly.
        </p>
      </section>
    </div>
  );
}
