import { ArrowRight, MapPin, Search } from "lucide-react";
import { useId, useState, type KeyboardEvent } from "react";
import { places, presetIds, presets } from "../features/map/geography";
import { useWorkspace } from "../features/map/store";
import { navigate, navigateToMap, routes } from "../navigation";
import { Dialog } from "./Dialog";

export default function CommandPalette({
  mode,
  onClose,
  onPlace,
}: {
  mode: "commands" | "places";
  onClose: () => void;
  onPlace: () => void;
}) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const listId = useId();
  const commands = [
    ...(mode === "commands"
      ? routes.map((route) => ({
          id: route.path,
          name: route.name,
          description: "Module",
          icon: route.icon,
          run: () => navigate(route.path),
        }))
      : []),
    ...presetIds.map((id) => ({
      id,
      name: presets[id].name,
      description: "Geographic preset",
      icon: MapPin,
      run: () => {
        useWorkspace.getState().choosePreset(id);
        navigateToMap();
      },
    })),
    ...places.map((place) => ({
      id: place.id,
      name: place.title,
      description: place.region,
      icon: MapPin,
      run: () => {
        const state = useWorkspace.getState();
        if (!state.panels.inspector) state.togglePanel("inspector");
        state.focusItem(place);
        navigateToMap();
        onPlace();
      },
    })),
  ].filter(({ name, description }) =>
    `${name} ${description}`.toLowerCase().includes(query.trim().toLowerCase()),
  );

  const index = Math.min(active, commands.length - 1);
  function run(selected: number) {
    const command = commands[selected];
    if (!command) return;
    onClose();
    command.run();
  }

  function handleKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const next = Math.max(
        0,
        Math.min(
          commands.length - 1,
          index + (event.key === "ArrowDown" ? 1 : -1),
        ),
      );
      setActive(next);
      document
        .getElementById(`${listId}-${next}`)
        ?.scrollIntoView({ block: "nearest" });
    }
    if (event.key === "Enter") {
      event.preventDefault();
      run(index);
    }
  }

  return (
    <Dialog
      title={mode === "places" ? "Find a place" : "Command palette"}
      onClose={onClose}
      palette
    >
      <div className="palette-search">
        <Search size={17} aria-hidden="true" />
        <input
          data-initial-focus
          aria-label={
            mode === "places" ? "Search local places" : "Search commands"
          }
          role="combobox"
          aria-autocomplete="list"
          aria-expanded="true"
          aria-controls={listId}
          aria-activedescendant={index >= 0 ? `${listId}-${index}` : undefined}
          placeholder={
            mode === "places"
              ? "Search presets and reference cities"
              : "Search modules or places"
          }
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
          }}
          onKeyDown={handleKey}
        />
      </div>
      <ul
        className="command-list"
        role="listbox"
        id={listId}
        aria-label="Matches"
      >
        {commands.map(({ id, name, description, icon: Icon }, i) => (
          <li
            key={id}
            role="option"
            id={`${listId}-${i}`}
            aria-selected={i === index}
            onClick={() => run(i)}
          >
            <Icon size={16} aria-hidden="true" />
            <span>
              {name}
              <small>{description}</small>
            </span>
            {i === index && <ArrowRight size={14} aria-hidden="true" />}
          </li>
        ))}
      </ul>
      {commands.length === 0 && (
        <p className="empty-copy" role="status">
          No matches in the local catalog.
        </p>
      )}
    </Dialog>
  );
}
