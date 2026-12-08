import { create } from "zustand";
import { persist } from "zustand/middleware";
import {
  presets,
  type DemoEvent,
  type MapItem,
  type Preset,
} from "./geography";

interface CameraPosition {
  longitude: number;
  latitude: number;
  zoom: number;
}
type CameraBounds = [number, number, number, number];
type CameraRequest =
  | { type: "preset"; preset: Preset }
  | { type: "focus"; item: MapItem; zoom?: number }
  | { type: "zoom"; direction: 1 | -1 };
export type Panel = "sidebar" | "inspector" | "stream";
export type Layer = "grid" | "places" | "events" | "earthquakes";

export function itemLayer(item: MapItem): Layer {
  if (item.kind === "place") return "places";
  return item.kind === "earthquake" ? "earthquakes" : "events";
}
export type Basemap = "online" | "local";
export type MapStatus =
  "loading" | "openfreemap" | "local" | "fallback" | "error";
export type EventFilter = "All" | DemoEvent["category"];

interface Workspace {
  preset: Preset;
  layers: Record<Layer, boolean>;
  panels: Record<Panel, boolean>;
  basemap: Basemap;
  mapStatus: MapStatus;
  position: CameraPosition | null;
  bounds: CameraBounds | null;
  cameraRequest: CameraRequest | null;
  retryVersion: number;
  selection: MapItem | null;
  filter: EventFilter;
  demo: boolean;
  wallboard: boolean;
  choosePreset: (preset: Preset) => void;
  setPosition: (position: CameraPosition | null) => void;
  setBounds: (bounds: CameraBounds) => void;
  zoom: (direction: 1 | -1) => void;
  focusItem: (item: MapItem, zoom?: number) => void;
  selectItem: (item: MapItem | null) => void;
  togglePanel: (panel: Panel) => void;
  toggleLayer: (layer: Layer) => void;
  setBasemap: (basemap: Basemap) => void;
  setMapStatus: (mapStatus: MapStatus) => void;
  retryMap: () => void;
  setDemo: (demo: boolean) => void;
  setFilter: (filter: EventFilter) => void;
  toggleWallboard: () => void;
}

export const useWorkspace = create<Workspace>()(
  persist(
    (set) => ({
      preset: "world",
      layers: { grid: true, places: true, events: true, earthquakes: true },
      panels: { sidebar: true, inspector: true, stream: true },
      basemap: "online",
      mapStatus: "loading",
      position: null,
      bounds: null,
      cameraRequest: null,
      retryVersion: 0,
      selection: null,
      filter: "All",
      demo: false,
      wallboard: false,
      choosePreset: (preset) =>
        set({ preset, cameraRequest: { type: "preset", preset } }),
      setPosition: (position) => set({ position }),
      setBounds: (bounds) =>
        set((state) => {
          const previous = state.bounds;
          if (
            previous &&
            previous.every(
              (value, index) => Math.abs(value - bounds[index]) < 0.02,
            )
          )
            return state;
          return { bounds };
        }),
      zoom: (direction) => set({ cameraRequest: { type: "zoom", direction } }),
      focusItem: (item, zoom) =>
        set((state) => ({
          selection: item,
          layers: {
            ...state.layers,
            [itemLayer(item)]: true,
          },
          cameraRequest: { type: "focus", item, zoom },
        })),
      selectItem: (item) => set({ selection: item }),
      togglePanel: (panel) =>
        set((state) => ({
          panels: { ...state.panels, [panel]: !state.panels[panel] },
        })),
      toggleLayer: (layer) =>
        set((state) => ({
          layers: { ...state.layers, [layer]: !state.layers[layer] },
        })),
      setBasemap: (basemap) => set({ basemap }),
      setMapStatus: (mapStatus) => set({ mapStatus }),
      retryMap: () =>
        set((state) => ({ retryVersion: state.retryVersion + 1 })),
      setDemo: (demo) =>
        set((state) => ({
          demo,
          filter: "All",
          selection:
            (!demo && state.selection?.kind === "event") ||
            (demo && state.selection?.kind === "earthquake")
              ? null
              : state.selection,
        })),
      setFilter: (filter) =>
        set((state) => ({
          filter,
          selection:
            state.selection?.kind === "event" &&
            filter !== "All" &&
            state.selection.category !== filter
              ? null
              : state.selection,
        })),
      toggleWallboard: () => set((state) => ({ wallboard: !state.wallboard })),
    }),
    {
      name: "nexus-workspace-v1",
      partialize: ({ preset, layers, panels, basemap }) => ({
        preset,
        layers,
        panels,
        basemap,
      }),
      merge: (saved, current) => {
        const preferences = saved as Partial<
          Pick<Workspace, "preset" | "layers" | "panels" | "basemap">
        > | null;
        if (!preferences) return current;
        const readFlags = <T extends string>(
          defaults: Record<T, boolean>,
          values?: Partial<Record<T, boolean>>,
        ) => {
          const result = { ...defaults };
          for (const key of Object.keys(defaults) as T[]) {
            const value = values?.[key];
            if (typeof value === "boolean") result[key] = value;
          }
          return result;
        };
        return {
          ...current,
          preset:
            preferences.preset && Object.hasOwn(presets, preferences.preset)
              ? preferences.preset
              : current.preset,
          layers: readFlags(current.layers, preferences.layers),
          panels: readFlags(current.panels, preferences.panels),
          basemap: preferences.basemap === "local" ? "local" : "online",
        };
      },
    },
  ),
);
