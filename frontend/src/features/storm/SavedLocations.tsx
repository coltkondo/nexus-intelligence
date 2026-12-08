import { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  MapPin,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
} from "lucide-react";
import {
  useCreateStormLocation,
  useDeleteStormLocation,
  useReorderStormLocations,
  useStormComparisons,
  useUpdateStormLocation,
  type StormComparison,
  type StormIntel,
  type StormLocation,
} from "./api";
import {
  ageText,
  localTime,
  temperatureText,
  timezoneLabel,
  weatherKind,
  weatherLabel,
  type StormUnits,
} from "./intel";
import { useStorm } from "./store";
import WeatherIcon from "./WeatherIcon";

function ComparisonRow({
  item,
  units,
  first,
  last,
  busy,
  onOpen,
  onMove,
  onRename,
  onDelete,
}: {
  item: StormComparison;
  units: StormUnits;
  first: boolean;
  last: boolean;
  busy: boolean;
  onOpen: () => void;
  onMove: (direction: -1 | 1) => void;
  onRename: (name: string) => void;
  onDelete: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(item.name);
  const [confirming, setConfirming] = useState(false);
  const editable = item.origin === "user";
  const modeledKind = weatherKind(item.modeled_weather_code);
  const modeledCondition =
    item.modeled_temperature_c == null
      ? "No model condition"
      : weatherLabel(item.modeled_weather_code);
  const modeledStamp = item.modeled_at
    ? localTime(item.modeled_at, item.timezone)
    : null;

  return (
    <article className={`storm-compare${editable ? "" : " built-in"}`}>
      <div className="storm-compare-head">
        <div>
          <h3>{item.name}</h3>
          <p className="storm-note">
            {item.timezone && timezoneLabel(item.timezone)} ·{" "}
            {localTime(new Date().toISOString(), item.timezone)}
            {editable ? " · saved" : " · built-in"}
          </p>
        </div>
        <span className={`storm-chip ${item.state}`}>{item.state}</span>
      </div>

      {editing ? (
        <form
          className="storm-compare-rename"
          onSubmit={(event) => {
            event.preventDefault();
            if (draft.trim()) {
              onRename(draft.trim());
              setEditing(false);
            }
          }}
        >
          <label>
            <span>Location name</span>
            <input
              value={draft}
              maxLength={64}
              onChange={(event) => setDraft(event.target.value)}
              aria-label={`Rename ${item.name}`}
            />
          </label>
          <button type="submit" disabled={busy || !draft.trim()}>
            Save
          </button>
          <button type="button" onClick={() => setEditing(false)}>
            Cancel
          </button>
        </form>
      ) : (
        <div className="storm-compare-grid">
          <div>
            <span className="storm-compare-label">Measured</span>
            <b>
              {item.observed_temperature_c == null
                ? "—"
                : temperatureText(item.observed_temperature_c, units)}
            </b>
            <small>
              {item.station_identifier
                ? `${item.station_identifier} · ${item.station_distance_km?.toFixed(0) ?? "?"} km`
                : "No nearby station"}
            </small>
            <small className={item.observed_stale ? "warning" : ""}>
              {item.observed_at
                ? `${ageText(item.observed_age_seconds)}${item.observed_stale ? " · stale" : ""}`
                : "No observation"}
            </small>
          </div>
          <div>
            <span className="storm-compare-label">Modeled</span>
            <b>
              <WeatherIcon kind={modeledKind} size={16} />{" "}
              {temperatureText(item.modeled_temperature_c, units)}
            </b>
            <small>{modeledCondition}</small>
            <small>
              {item.modeled_provider
                ? `${item.modeled_provider}${modeledStamp ? ` · ${modeledStamp}` : ""}`
                : "No model run"}
            </small>
          </div>
          <div>
            <span className="storm-compare-label">Today</span>
            <b>
              {temperatureText(item.today_max_c, units)} /{" "}
              {temperatureText(item.today_min_c, units)}
            </b>
            <small>
              {item.today_precipitation_probability_pct == null
                ? "—"
                : `${Math.round(item.today_precipitation_probability_pct)}% precip`}
            </small>
            <small>{item.today_provider ?? "No daily run"}</small>
          </div>
          <div>
            <span className="storm-compare-label">Alerts</span>
            <b>{item.alerts_active}</b>
            <small>Active NWS matches</small>
          </div>
        </div>
      )}

      <div className="storm-compare-actions">
        <button type="button" onClick={onOpen}>
          <MapPin size={13} aria-hidden="true" /> Open
        </button>
        <button
          type="button"
          aria-label={`Move ${item.name} up`}
          disabled={first || busy || !editable}
          onClick={() => onMove(-1)}
        >
          <ArrowUp size={13} />
        </button>
        <button
          type="button"
          aria-label={`Move ${item.name} down`}
          disabled={last || busy || !editable}
          onClick={() => onMove(1)}
        >
          <ArrowDown size={13} />
        </button>
        {editable && (
          <button
            type="button"
            aria-label={`Rename ${item.name}`}
            onClick={() => {
              setDraft(item.name);
              setEditing((value) => !value);
            }}
          >
            <Pencil size={13} />
          </button>
        )}
        {editable &&
          (confirming ? (
            <button
              type="button"
              className="danger"
              aria-label={`Confirm delete ${item.name}`}
              disabled={busy}
              onClick={onDelete}
            >
              <Trash2 size={13} /> Confirm
            </button>
          ) : (
            <button
              type="button"
              aria-label={`Delete ${item.name}`}
              disabled={busy}
              onClick={() => setConfirming(true)}
            >
              <Trash2 size={13} />
            </button>
          ))}
      </div>
    </article>
  );
}

export default function SavedLocations({
  intel,
  locations,
  onSelectLocation,
}: {
  intel: StormIntel | null;
  locations: StormLocation[];
  onSelectLocation: (location: StormLocation) => void;
}) {
  const units = useStorm((state) => state.units);
  const comparisons = useStormComparisons();
  const create = useCreateStormLocation();
  const update = useUpdateStormLocation();
  const remove = useDeleteStormLocation();
  const reorder = useReorderStormLocations();
  const [message, setMessage] = useState<string | null>(null);
  const items = comparisons.data?.items ?? [];
  const busy =
    create.isPending ||
    update.isPending ||
    remove.isPending ||
    reorder.isPending;
  const currentSaved = Boolean(
    intel?.place.slug && items.some((item) => item.slug === intel.place.slug),
  );
  const nearbySaved = Boolean(
    intel &&
    items.some(
      (item) =>
        Math.abs(item.latitude - intel.place.latitude) < 0.005 &&
        Math.abs(item.longitude - intel.place.longitude) < 0.005,
    ),
  );
  const alreadySaved = currentSaved || nearbySaved;

  function move(slug: string, direction: -1 | 1) {
    const index = items.findIndex((item) => item.slug === slug);
    const target = index + direction;
    if (index < 0 || target < 0 || target >= items.length) return;
    const next = [...items];
    [next[index], next[target]] = [next[target], next[index]];
    reorder.mutate(next.map((item) => item.slug));
  }

  return (
    <div className="storm-saved">
      <div className="storm-saved-head">
        <div>
          <h3>Saved monitoring locations</h3>
          <p className="storm-note">
            The worker refreshes each enabled location on its bounded forecast
            schedule. Comparisons read stored runs; they do not trigger provider
            collection.
          </p>
        </div>
        <button
          type="button"
          className="storm-link-button"
          onClick={() => void comparisons.refetch()}
          disabled={comparisons.isFetching}
        >
          <RefreshCw size={12} aria-hidden="true" /> Refresh
        </button>
      </div>

      {intel && !alreadySaved && (
        <form
          className="storm-save-form"
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            const name = String(data.get("name") ?? "").trim();
            if (!name) return;
            setMessage(null);
            create.mutate(
              {
                name,
                latitude: intel.place.latitude,
                longitude: intel.place.longitude,
                timezone: intel.place.timezone,
              },
              {
                onSuccess: () => {
                  setMessage(
                    `Saved ${name}. The next forecast cycle will collect it.`,
                  );
                  void comparisons.refetch();
                },
                onError: (error) =>
                  setMessage(
                    error instanceof Error ? error.message : "Save failed.",
                  ),
              },
            );
          }}
        >
          <label>
            <span>Save the selected point</span>
            <input
              key={`${intel.place.name}-${intel.place.latitude.toFixed(3)}-${intel.place.longitude.toFixed(3)}`}
              name="name"
              defaultValue={intel.place.name}
              maxLength={64}
              placeholder="Location name"
              aria-label="New saved location name"
            />
          </label>
          <button type="submit" disabled={busy}>
            <Plus size={14} aria-hidden="true" /> Add location
          </button>
          <span className="storm-note">
            {intel.place.latitude.toFixed(3)},{" "}
            {intel.place.longitude.toFixed(3)} · {intel.place.timezone}
          </span>
        </form>
      )}

      {intel && alreadySaved && (
        <p className="storm-note">This point is already in saved monitoring.</p>
      )}
      {message && <p className="storm-note">{message}</p>}
      {comparisons.isError && (
        <p className="storm-note storm-warning-note">
          Saved location summaries are unavailable.
        </p>
      )}
      {comparisons.isPending && (
        <p className="storm-note">Loading saved locations…</p>
      )}
      {!comparisons.isPending && !items.length && (
        <p className="storm-note">No saved locations yet.</p>
      )}

      <div className="storm-compare-list">
        {items.map((item, index) => (
          <ComparisonRow
            key={item.slug}
            item={item}
            units={units}
            first={index === 0}
            last={index === items.length - 1}
            busy={busy}
            onOpen={() => {
              const location = locations.find(
                (entry) => entry.slug === item.slug,
              );
              if (location) onSelectLocation(location);
            }}
            onMove={(direction) => move(item.slug, direction)}
            onRename={(value) => {
              setMessage(null);
              update.mutate(
                { slug: item.slug, name: value },
                {
                  onError: (error) =>
                    setMessage(
                      error instanceof Error ? error.message : "Rename failed.",
                    ),
                },
              );
            }}
            onDelete={() => {
              setMessage(null);
              remove.mutate(item.slug, {
                onError: (error) =>
                  setMessage(
                    error instanceof Error ? error.message : "Delete failed.",
                  ),
              });
            }}
          />
        ))}
      </div>
      <p className="storm-note">
        Built-in locations come from operator configuration and cannot be
        renamed or removed here. Units follow the analysis toggle.
      </p>
    </div>
  );
}
