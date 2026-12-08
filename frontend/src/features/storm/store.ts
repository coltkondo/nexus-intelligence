import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { StormUnits } from "./intel";
import { clampIndex, stepIndex, type StormFrame } from "./timeline";

export const providers = [
  { id: "nowcoast", name: "NOAA nowCOAST" },
  { id: "iem", name: "Iowa Mesonet (IEM)" },
] as const;

export type StormProvider = (typeof providers)[number]["id"];

export const speeds = [0.5, 1, 2, 3] as const;

export const rangeOptions = [
  { minutes: 60, label: "1 hour" },
  { minutes: 120, label: "2 hours" },
] as const;

export type StormPanel = "layers" | "inspector" | "timeline";
export type StormAnalysisTab =
  "hourly" | "daily" | "charts" | "saved" | "region";

export interface StormState {
  provider: StormProvider;
  product: string;
  rangeMinutes: number;
  opacity: number;
  visible: boolean;
  speed: number;
  loop: boolean;
  playing: boolean;
  live: boolean;
  frameIndex: number;
  frames: StormFrame[];
  selected: { longitude: number; latitude: number } | null;
  selectedLocation: string | null;
  selectedStation: string | null;
  selectedName: string | null;
  selectedTimezone: string | null;
  alertsOpen: boolean;
  selectedAlertId: number | null;
  alertsVisible: boolean;
  alertLabels: boolean;
  alertFocusBounds: [number, number, number, number] | null;
  aircraftVisible: boolean;
  aircraftLabels: boolean;
  aircraftTrails: boolean;
  airportsVisible: boolean;
  selectedAircraft: string | null;
  selectedAirport: string | null;
  units: StormUnits;
  analysis: StormAnalysisTab | null;
  panels: Record<StormPanel, boolean>;
  renderedFrame: string | null;
  pendingFrame: string | null;
  tilesFailed: boolean;
  set: (value: Partial<Omit<StormState, "set">>) => void;
  chooseProvider: (provider: StormProvider, product: string) => void;
  setFrames: (frames: StormFrame[]) => void;
  selectFrame: (index: number, playing?: boolean) => void;
  step: (delta: number) => void;
  play: () => void;
  pause: () => void;
  advance: () => void;
  goLive: () => void;
  selectPoint: (
    point: { longitude: number; latitude: number },
    meta?: { name?: string | null; timezone?: string | null },
  ) => void;
  selectLocation: (
    slug: string | null,
    point?: { longitude: number; latitude: number },
    meta?: { name?: string | null; timezone?: string | null },
  ) => void;
  selectStation: (
    identifier: string,
    point: { longitude: number; latitude: number },
    meta?: { name?: string | null; timezone?: string | null },
  ) => void;
  selectAlert: (
    id: number,
    bounds?: [number, number, number, number] | null,
  ) => void;
  selectAircraft: (identifier: string | null) => void;
  selectAirport: (icao: string | null) => void;
  openAlerts: () => void;
  closeAlerts: () => void;
  togglePanel: (panel: StormPanel) => void;
}

export const useStorm = create<StormState>()(
  persist(
    (set, get) => ({
      provider: "nowcoast",
      product: "conus_base_reflectivity_mosaic",
      rangeMinutes: 120,
      opacity: 0.82,
      visible: true,
      speed: 1,
      loop: true,
      playing: false,
      live: true,
      frameIndex: 0,
      frames: [],
      selected: null,
      selectedLocation: null,
      selectedStation: null,
      selectedName: null,
      selectedTimezone: null,
      alertsOpen: false,
      selectedAlertId: null,
      alertsVisible: true,
      alertLabels: false,
      alertFocusBounds: null,
      aircraftVisible: false,
      aircraftLabels: true,
      aircraftTrails: true,
      airportsVisible: false,
      selectedAircraft: null,
      selectedAirport: null,
      units: "metric",
      analysis: null,
      panels: { layers: true, inspector: true, timeline: true },
      renderedFrame: null,
      pendingFrame: null,
      tilesFailed: false,
      set: (value) => set(value),
      chooseProvider: (provider, product) => {
        if (get().provider === provider && get().product === product) return;
        set({
          provider,
          product,
          playing: false,
          live: true,
          frameIndex: 0,
          renderedFrame: null,
          pendingFrame: null,
          tilesFailed: false,
        });
      },
      setFrames: (frames) =>
        set((state) => {
          if (!frames.length)
            return { frames, frameIndex: 0, playing: false, live: true };
          const frameIndex = state.live
            ? frames.length - 1
            : clampIndex(state.frameIndex, frames.length);
          return { frames, frameIndex };
        }),
      selectFrame: (index, playing = false) =>
        set((state) => {
          if (!state.frames.length) return {};
          const frameIndex = clampIndex(index, state.frames.length);
          return {
            frameIndex,
            playing,
            live: frameIndex === state.frames.length - 1,
          };
        }),
      step: (delta) =>
        set((state) => {
          if (!state.frames.length) return {};
          const frameIndex = stepIndex(
            state.frameIndex,
            delta,
            state.frames.length,
            state.loop,
          );
          return {
            frameIndex,
            playing: false,
            live: frameIndex === state.frames.length - 1,
          };
        }),
      play: () =>
        set((state) => {
          if (!state.frames.length) return {};
          const atEnd = state.frameIndex >= state.frames.length - 1;
          return atEnd
            ? { playing: true, frameIndex: 0, live: false }
            : { playing: true };
        }),
      pause: () => set({ playing: false }),
      advance: () =>
        set((state) => {
          if (!state.frames.length) return { playing: false };
          const next = state.frameIndex + 1;
          if (next < state.frames.length)
            return {
              frameIndex: next,
              live: next === state.frames.length - 1,
            };
          if (state.loop) return { frameIndex: 0, live: false };
          return {
            frameIndex: state.frames.length - 1,
            live: true,
            playing: false,
          };
        }),
      goLive: () =>
        set((state) => ({
          frameIndex: Math.max(0, state.frames.length - 1),
          live: true,
          playing: false,
        })),
      selectPoint: (point, meta) =>
        set({
          selected: point,
          selectedLocation: null,
          selectedStation: null,
          selectedName: meta?.name ?? null,
          selectedTimezone: meta?.timezone ?? null,
          selectedAlertId: null,
          selectedAircraft: null,
          selectedAirport: null,
        }),
      selectStation: (identifier, point, meta) =>
        set({
          selectedLocation: null,
          selectedStation: identifier,
          selected: point,
          selectedName: meta?.name ?? null,
          selectedTimezone: meta?.timezone ?? null,
          selectedAlertId: null,
          selectedAircraft: null,
          selectedAirport: null,
        }),
      selectLocation: (slug, point, meta) =>
        set({
          selectedLocation: slug,
          selectedStation: null,
          selectedName: meta?.name ?? null,
          selectedTimezone: meta?.timezone ?? null,
          selectedAlertId: null,
          selected: point ?? null,
          playing: false,
          selectedAircraft: null,
          selectedAirport: null,
        }),
      selectAlert: (id, bounds = null) =>
        set({
          selectedAlertId: id,
          alertsOpen: true,
          alertFocusBounds: bounds,
          analysis: null,
          selectedAircraft: null,
          selectedAirport: null,
        }),
      selectAircraft: (selectedAircraft) =>
        set({
          selectedAircraft,
          aircraftVisible: selectedAircraft ? true : get().aircraftVisible,
          selectedAirport: null,
          selected: null,
          selectedLocation: null,
          selectedStation: null,
          analysis: null,
        }),
      selectAirport: (selectedAirport) =>
        set({
          selectedAirport,
          airportsVisible: selectedAirport ? true : get().airportsVisible,
          selectedAircraft: null,
          selected: null,
          selectedLocation: null,
          selectedStation: null,
          analysis: null,
        }),
      openAlerts: () => set({ alertsOpen: true, analysis: null }),
      closeAlerts: () => set({ alertsOpen: false }),
      togglePanel: (panel) =>
        set((state) => ({
          panels: { ...state.panels, [panel]: !state.panels[panel] },
        })),
    }),
    {
      name: "nexus-storm-v1",
      partialize: ({
        provider,
        product,
        rangeMinutes,
        opacity,
        visible,
        speed,
        loop,
        units,
        panels,
        alertsVisible,
        alertLabels,
        aircraftVisible,
        aircraftLabels,
        aircraftTrails,
        airportsVisible,
      }) => ({
        provider,
        product,
        rangeMinutes,
        opacity,
        visible,
        speed,
        loop,
        units,
        panels,
        alertsVisible,
        alertLabels,
        aircraftVisible,
        aircraftLabels,
        aircraftTrails,
        airportsVisible,
      }),
    },
  ),
);
