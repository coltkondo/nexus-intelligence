import { ChevronRight, Layers3 } from "lucide-react";
import { presetIds, presets } from "../features/map/geography";
import { useWorkspace, type Layer } from "../features/map/store";
import { navigateToMap, routes } from "../navigation";
import { useSkyline } from "../features/skyline/api";
import { usePath } from "../navigation";
import { RouteLink } from "./RouteLink";

export function ModuleLinks({
  path,
  afterNavigate,
}: {
  path: string;
  afterNavigate?: () => void;
}) {
  return (
    <nav aria-label="Modules" className="module-links">
      {routes.map(({ path: href, name, icon: Icon }) => (
        <RouteLink
          key={href}
          href={href}
          aria-current={path === href ? "page" : undefined}
          onClick={afterNavigate}
        >
          <Icon size={15} aria-hidden="true" />
          <span>{name}</span>
          {path === href && (
            <ChevronRight
              className="active-arrow"
              size={13}
              aria-hidden="true"
            />
          )}
        </RouteLink>
      ))}
    </nav>
  );
}

export function PresetList({ afterSelect }: { afterSelect?: () => void }) {
  const preset = useWorkspace((state) => state.preset);
  const choosePreset = useWorkspace((state) => state.choosePreset);
  return (
    <div className="preset-list" aria-label="Geographic presets" role="group">
      {presetIds.map((id) => (
        <button
          key={id}
          type="button"
          aria-pressed={id === preset}
          onClick={() => {
            choosePreset(id);
            navigateToMap();
            afterSelect?.();
          }}
        >
          <span className="preset-mark" aria-hidden="true" />
          {presets[id].name}
        </button>
      ))}
    </div>
  );
}

const layerNames: [Layer, string, string][] = [
  ["grid", "Coordinate grid", "grid-key"],
  ["places", "Reference cities", "place-key"],
  ["events", "Demo events", "event-key"],
  ["earthquakes", "USGS earthquakes", "event-key"],
];

function layerApplies(layer: Layer, demo: boolean) {
  return layer === "events" ? demo : layer !== "earthquakes" || !demo;
}

export function LayerControls() {
  const aircraftVisible = useSkyline((s) => s.visible);
  const path = usePath();
  const layers = useWorkspace((state) => state.layers);
  const basemap = useWorkspace((state) => state.basemap);
  const demo = useWorkspace((state) => state.demo);
  return (
    <div className="layer-controls">
      <label className="basemap-label">
        <Layers3 size={15} aria-hidden="true" />
        <span>Basemap</span>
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
      {!demo && path !== "/atlas" && (
        <label className="layer-row">
          <span className="place-key" />
          <span>Aircraft observations</span>
          <input
            type="checkbox"
            checked={aircraftVisible}
            onChange={(e) =>
              useSkyline.getState().set({ visible: e.target.checked })
            }
          />
        </label>
      )}
      {layerNames
        .filter(([key]) => layerApplies(key, demo))
        .map(([key, label, css]) => (
          <label className="layer-row" key={key}>
            <span className={`legend-mark ${css}`} aria-hidden="true" />
            <span>{label}</span>
            <input
              type="checkbox"
              checked={layers[key]}
              onChange={() => useWorkspace.getState().toggleLayer(key)}
            />
          </label>
        ))}
    </div>
  );
}

export function MapLegend() {
  const aircraftVisible = useSkyline((s) => s.visible);
  const path = usePath();
  const layers = useWorkspace((state) => state.layers);
  const demo = useWorkspace((state) => state.demo);
  const items = layerNames.filter(
    ([key]) => layers[key] && layerApplies(key, demo),
  );
  if (!items.length) return null;
  return (
    <ul className="map-legend" aria-label="Map legend">
      {aircraftVisible && !demo && path !== "/atlas" && (
        <li>
          <span className="place-key" />
          Aircraft · altitude colors / amber ground
        </li>
      )}
      {items.map(([key, label, css]) => (
        <li key={key}>
          <span className={`legend-mark ${css}`} aria-hidden="true" />
          {label}
        </li>
      ))}
    </ul>
  );
}
