import { create } from "zustand";
import {
  satelliteLayerIds,
  type AtmosphereInspection,
  type AtmosphereQuality,
} from "./atmosphere";

type Bbox = [number, number, number, number];

interface AtmosphereState {
  enabled: string[];
  opacity: Record<string, number>;
  selectedTime: string | null;
  satelliteTime: string | null;
  quality: AtmosphereQuality;
  fahrenheit: boolean;
  inHg: boolean;
  imperialWind: boolean;
  panelOpen: boolean;
  fieldBbox: Bbox | null;
  inspection: AtmosphereInspection | null;
  satelliteError: boolean;
  toggleLayer: (id: string) => void;
  setEnabled: (id: string, on: boolean) => void;
  setOpacity: (id: string, value: number) => void;
  setSelectedTime: (time: string | null) => void;
  setSatelliteTime: (time: string | null) => void;
  setQuality: (quality: AtmosphereQuality) => void;
  setFahrenheit: (value: boolean) => void;
  setInHg: (value: boolean) => void;
  setImperialWind: (value: boolean) => void;
  setPanelOpen: (value: boolean) => void;
  setFieldBbox: (bbox: Bbox) => void;
  setInspection: (inspection: AtmosphereInspection | null) => void;
  setSatelliteError: (value: boolean) => void;
  clear: () => void;
}

function satelliteOnly(id: string): id is (typeof satelliteLayerIds)[number] {
  return satelliteLayerIds.includes(id as (typeof satelliteLayerIds)[number]);
}

export const useAtmosphereStore = create<AtmosphereState>((set) => ({
  enabled: [],
  opacity: {},
  selectedTime: null,
  satelliteTime: null,
  quality: "balanced",
  fahrenheit: false,
  inHg: false,
  imperialWind: false,
  panelOpen: false,
  fieldBbox: null,
  inspection: null,
  satelliteError: false,
  toggleLayer: (id) =>
    set((state) => {
      if (state.enabled.includes(id)) {
        return { enabled: state.enabled.filter((item) => item !== id) };
      }
      const enabled = satelliteOnly(id)
        ? [...state.enabled.filter((item) => !satelliteOnly(item)), id]
        : [...state.enabled, id];
      return { enabled };
    }),
  setEnabled: (id, on) =>
    set((state) => ({
      enabled: on
        ? satelliteOnly(id)
          ? [...state.enabled.filter((item) => !satelliteOnly(item)), id]
          : [...new Set([...state.enabled, id])]
        : state.enabled.filter((item) => item !== id),
    })),
  setOpacity: (id, value) =>
    set((state) => ({
      opacity: { ...state.opacity, [id]: Math.max(0, Math.min(1, value)) },
    })),
  setSelectedTime: (selectedTime) => set({ selectedTime }),
  setSatelliteTime: (satelliteTime) => set({ satelliteTime }),
  setQuality: (quality) => set({ quality }),
  setFahrenheit: (fahrenheit) => set({ fahrenheit }),
  setInHg: (inHg) => set({ inHg }),
  setImperialWind: (imperialWind) => set({ imperialWind }),
  setPanelOpen: (panelOpen) => set({ panelOpen }),
  setFieldBbox: (fieldBbox) =>
    set((state) => {
      const previous = state.fieldBbox;
      if (
        previous &&
        previous.every(
          (value, index) => Math.abs(value - fieldBbox[index]) < 0.02,
        )
      )
        return state;
      return { fieldBbox };
    }),
  setInspection: (inspection) => set({ inspection }),
  setSatelliteError: (satelliteError) => set({ satelliteError }),
  clear: () =>
    set({
      enabled: [],
      selectedTime: null,
      satelliteTime: null,
      inspection: null,
    }),
}));

export function atmosphereIsActive() {
  return useAtmosphereStore.getState().enabled.length > 0;
}
