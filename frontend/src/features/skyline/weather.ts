import { create } from "zustand";
import { persist } from "zustand/middleware";

type Bbox = [number, number, number, number];

interface SkylineWeatherState {
  radar: boolean;
  alerts: boolean;
  satellite: boolean;
  temperature: boolean;
  radarOpacity: number;
  alertLabels: boolean;
  satelliteOpacity: number;
  temperatureOpacity: number;
  fieldBbox: Bbox | null;
  set: (value: Partial<Omit<SkylineWeatherState, "set">>) => void;
  setFieldBbox: (bbox: Bbox) => void;
}

/**
 * Weather overlays are opt-in inside SKYLINE. They reuse the stored STORM
 * archive and never add an aviation or weather ingestion path.
 */
export const useSkylineWeather = create<SkylineWeatherState>()(
  persist(
    (set, get) => ({
      radar: false,
      alerts: false,
      satellite: false,
      temperature: false,
      radarOpacity: 0.55,
      alertLabels: false,
      satelliteOpacity: 0.7,
      temperatureOpacity: 0.5,
      fieldBbox: null,
      set: (value) => set(value),
      setFieldBbox: (fieldBbox) => {
        const previous = get().fieldBbox;
        if (
          previous &&
          previous.every(
            (value, index) => Math.abs(value - fieldBbox[index]) < 0.25,
          )
        )
          return;
        set({ fieldBbox });
      },
    }),
    {
      name: "nexus-skyline-weather-v1",
      partialize: ({
        radar,
        alerts,
        satellite,
        temperature,
        radarOpacity,
        alertLabels,
        satelliteOpacity,
        temperatureOpacity,
      }) => ({
        radar,
        alerts,
        satellite,
        temperature,
        radarOpacity,
        alertLabels,
        satelliteOpacity,
        temperatureOpacity,
      }),
      merge: (saved, current) => {
        const preferences = saved as Partial<SkylineWeatherState> | null;
        if (!preferences) return current;
        return {
          ...current,
          radar: preferences.radar === true,
          alerts: preferences.alerts === true,
          satellite: preferences.satellite === true,
          temperature: preferences.temperature === true,
          radarOpacity:
            typeof preferences.radarOpacity === "number"
              ? Math.min(1, Math.max(0.1, preferences.radarOpacity))
              : current.radarOpacity,
          alertLabels: preferences.alertLabels === true,
          satelliteOpacity:
            typeof preferences.satelliteOpacity === "number"
              ? Math.min(1, Math.max(0.1, preferences.satelliteOpacity))
              : current.satelliteOpacity,
          temperatureOpacity:
            typeof preferences.temperatureOpacity === "number"
              ? Math.min(1, Math.max(0.1, preferences.temperatureOpacity))
              : current.temperatureOpacity,
        };
      },
    },
  ),
);

export function skylineWeatherActive() {
  const state = useSkylineWeather.getState();
  return state.radar || state.alerts || state.satellite || state.temperature;
}
