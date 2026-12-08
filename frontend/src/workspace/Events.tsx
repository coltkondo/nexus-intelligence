import { useAircraft, useSkyline } from "../features/skyline/api";
import { usePath } from "../navigation";
import { RouteLink } from "./RouteLink";
import {
  Activity,
  Crosshair,
  Filter,
  MapPin,
  PanelRightClose,
  ScanLine,
  X,
} from "lucide-react";
import { formatCoordinate, type MapItem } from "../features/map/geography";
import { visibleEvents } from "../features/map/overlays";
import { useWorkspace, type EventFilter } from "../features/map/store";
import {
  AtlasSummary,
  EarthquakeDetails,
  EarthquakeList,
} from "../features/atlas/Atlas";

function AircraftStream() {
  const selected = useSkyline((s) => s.selected);
  const aircraft = useAircraft();
  return (
    <section
      className="aircraft-stream"
      aria-label="Aircraft observation stream"
    >
      <div className="atlas-list-title">
        <strong>Aircraft observations</strong>
        <RouteLink href="/skyline">Open SKYLINE</RouteLink>
      </div>
      {aircraft.isError ? (
        <p className="empty-copy">Aircraft cache unavailable</p>
      ) : aircraft.isPending ? (
        <p className="empty-copy">Loading aircraft…</p>
      ) : !aircraft.data?.positions.length ? (
        <p className="empty-copy">No stored aircraft match aviation filters</p>
      ) : (
        <ul className="event-list">
          {aircraft.data.positions.slice(0, 6).map((p) => (
            <li key={p.identifier}>
              <button
                onClick={() =>
                  useSkyline.getState().set({ selected: p.identifier })
                }
                aria-pressed={selected === p.identifier}
              >
                <Activity size={14} />
                <strong>{p.callsign || p.identifier}</strong>
                <span>{p.aircraft_type || "Unknown type"}</span>
                <span>{p.stale ? "Stale" : "Recent"}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function EventList({ onSelect }: { onSelect: (item: MapItem) => void }) {
  const path = usePath();
  const demo = useWorkspace((state) => state.demo);
  const filter = useWorkspace((state) => state.filter);
  const selection = useWorkspace((state) => state.selection);
  const rows = visibleEvents(demo, filter);
  if (!demo)
    return (
      <>
        <EarthquakeList onSelect={onSelect} />
        {path === "/" && <AircraftStream />}
      </>
    );
  if (!rows.length)
    return <p className="empty-copy">No demo events match these filters.</p>;
  return (
    <ul className="event-list" aria-label="Synthetic demo events">
      {rows.map((item) => (
        <li key={item.id}>
          <button
            type="button"
            aria-pressed={selection?.id === item.id}
            onClick={() => onSelect(item)}
          >
            <Activity size={15} aria-hidden="true" />
            <strong>{item.title}</strong>
            <span>{item.category}</span>
            <span>{item.region}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

const eventFilters: EventFilter[] = ["All", "Seismic", "Weather"];

export function EventFilters() {
  const demo = useWorkspace((state) => state.demo);
  const filter = useWorkspace((state) => state.filter);
  return (
    <div className="filters-content">
      <label className="layer-row demo-option">
        <span>
          <strong>Demo mode</strong>
          <small>Show synthetic events to try the map and inspector.</small>
        </span>
        <input
          type="checkbox"
          checked={demo}
          onChange={(event) =>
            useWorkspace.getState().setDemo(event.target.checked)
          }
        />
      </label>
      {demo && (
        <fieldset>
          <legend>Event category</legend>
          <div className="filter-choices">
            {eventFilters.map((item) => (
              <button
                type="button"
                key={item}
                aria-pressed={filter === item}
                onClick={() => useWorkspace.getState().setFilter(item)}
              >
                {item}
              </button>
            ))}
          </div>
        </fieldset>
      )}
    </div>
  );
}

export function SelectionDetails({
  focusOnMap,
}: {
  focusOnMap: (item: MapItem) => void;
}) {
  const item = useWorkspace((state) => state.selection);
  if (!item)
    return (
      <div className="inspection-empty">
        <ScanLine size={27} aria-hidden="true" />
        <strong>No selection</strong>
        <p>Select a map feature or an event to inspect it.</p>
      </div>
    );
  const details =
    item.kind === "earthquake" ? (
      <EarthquakeDetails item={item} />
    ) : (
      <>
        <dl>
          <div>
            <dt>Region</dt>
            <dd>{item.region}</dd>
          </div>
          {item.kind === "event" && (
            <div>
              <dt>Category</dt>
              <dd>{item.category}</dd>
            </div>
          )}
          <div>
            <dt>Position</dt>
            <dd className="tabular">
              {formatCoordinate(item.coordinates[1], "N", "S")} /{" "}
              {formatCoordinate(item.coordinates[0], "E", "W")}
            </dd>
          </div>
        </dl>
        {item.kind === "event" && <p>{item.description}</p>}
      </>
    );
  return (
    <div className="selection-details">
      <p className={`selection-type ${item.kind !== "place" ? "warning" : ""}`}>
        {item.kind === "earthquake"
          ? "USGS earthquake"
          : item.kind === "event"
            ? "Synthetic demo event"
            : "Reference city"}
      </p>
      {item.kind !== "earthquake" && <h3>{item.title}</h3>}
      {details}
      <div className="detail-actions">
        <button
          className="tool-button"
          type="button"
          onClick={() => focusOnMap(item)}
        >
          <Crosshair size={15} /> Focus on map
        </button>
        <button
          className="icon-button"
          type="button"
          title="Clear selection"
          aria-label="Clear selection"
          onClick={() => useWorkspace.getState().selectItem(null)}
        >
          <X size={16} />
        </button>
      </div>
    </div>
  );
}

export function Inspector({
  focusOnMap,
  atlas,
}: {
  focusOnMap: (item: MapItem) => void;
  atlas: boolean;
}) {
  return (
    <aside className="inspector" aria-labelledby="inspection-title">
      <header className="panel-heading">
        <h2 id="inspection-title">
          <Crosshair size={16} aria-hidden="true" /> Inspector
        </h2>
        <button
          className="icon-button"
          type="button"
          title="Collapse inspector"
          aria-label="Collapse inspector"
          onClick={() => useWorkspace.getState().togglePanel("inspector")}
        >
          <PanelRightClose size={17} />
        </button>
      </header>
      <SelectionDetails focusOnMap={focusOnMap} />
      {atlas && <AtlasSummary />}
      <footer className="inspector-tip">
        <MapPin size={14} aria-hidden="true" />
        <span>Reference cities can be selected directly on the map.</span>
      </footer>
    </aside>
  );
}

export function FiltersButton({ onClick }: { onClick: () => void }) {
  const filter = useWorkspace((state) => state.filter);
  return (
    <button
      className="tool-button"
      type="button"
      aria-label="Event filters"
      onClick={onClick}
    >
      <Filter size={15} /> <span>{filter === "All" ? "Filters" : filter}</span>
    </button>
  );
}
