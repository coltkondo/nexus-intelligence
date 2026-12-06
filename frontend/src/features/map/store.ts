import { create } from "zustand";

interface MapView {
  longitude: number;
  latitude: number;
  zoom: number;
}

interface MapState {
  showGrid: boolean;
  view: MapView;
  toggleGrid: () => void;
  setView: (view: MapView) => void;
}

export const useMapStore = create<MapState>((set) => ({
  showGrid: true,
  view: { longitude: 0, latitude: 0, zoom: 0 },
  toggleGrid: () => set((state) => ({ showGrid: !state.showGrid })),
  setView: (view) => set({ view }),
}));
