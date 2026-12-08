import type { LngLatBoundsLike, LngLatLike } from "maplibre-gl";
import type { EarthquakeItem } from "../atlas/api";

type Camera =
  { bounds: LngLatBoundsLike } | { center: LngLatLike; zoom: number };

export const presets = {
  world: {
    name: "World",
    camera: {
      bounds: [
        [-172, -57],
        [172, 75],
      ],
    },
  },
  northAmerica: {
    name: "North America",
    camera: {
      bounds: [
        [-168, 12],
        [-51, 73],
      ],
    },
  },
  conus: {
    name: "CONUS",
    camera: {
      bounds: [
        [-126, 23],
        [-66, 50],
      ],
    },
  },
  washington: {
    name: "Washington DC",
    camera: { center: [-77.0365, 38.8977], zoom: 10 },
  },
  atlanta: { name: "Atlanta", camera: { center: [-84.388, 33.749], zoom: 10 } },
  europe: {
    name: "Europe",
    camera: {
      bounds: [
        [-24, 33],
        [43, 70],
      ],
    },
  },
  asiaPacific: {
    name: "Asia-Pacific",
    camera: {
      bounds: [
        [65, -47],
        [179, 62],
      ],
    },
  },
} satisfies Record<string, { name: string; camera: Camera }>;

export type Preset = keyof typeof presets;
export const presetIds = Object.keys(presets) as Preset[];

export interface ReferencePlace {
  kind: "place";
  id: string;
  title: string;
  region: string;
  coordinates: [number, number];
}

export const places: ReferencePlace[] = [
  {
    kind: "place",
    id: "dc",
    title: "Washington DC",
    region: "United States",
    coordinates: [-77.0365, 38.8977],
  },
  {
    kind: "place",
    id: "atl",
    title: "Atlanta",
    region: "United States",
    coordinates: [-84.388, 33.749],
  },
  {
    kind: "place",
    id: "lon",
    title: "London",
    region: "United Kingdom",
    coordinates: [-0.1276, 51.5072],
  },
  {
    kind: "place",
    id: "cpt",
    title: "Cape Town",
    region: "South Africa",
    coordinates: [18.4241, -33.9249],
  },
  {
    kind: "place",
    id: "tok",
    title: "Tokyo",
    region: "Japan",
    coordinates: [139.6917, 35.6895],
  },
  {
    kind: "place",
    id: "syd",
    title: "Sydney",
    region: "Australia",
    coordinates: [151.2093, -33.8688],
  },
  {
    kind: "place",
    id: "lim",
    title: "Lima",
    region: "Peru",
    coordinates: [-77.0428, -12.0464],
  },
];

export interface DemoEvent {
  kind: "event";
  id: string;
  title: string;
  category: "Seismic" | "Weather";
  region: string;
  coordinates: [number, number];
  description: string;
}

export type MapItem = ReferencePlace | DemoEvent | EarthquakeItem;

export const demoEvents: DemoEvent[] = [
  {
    kind: "event",
    id: "demo-seismic",
    title: "Seismic exercise",
    category: "Seismic",
    region: "North Atlantic",
    coordinates: [-29.85, 45.1],
    description:
      "Synthetic point for testing seismic event selection and inspection.",
  },
  {
    kind: "event",
    id: "demo-weather",
    title: "Weather exercise",
    category: "Weather",
    region: "South Pacific",
    coordinates: [165.5, -18.6],
    description:
      "Synthetic point for testing weather event filtering and inspection.",
  },
];

export function formatCoordinate(
  value: number,
  positive: string,
  negative: string,
) {
  const degrees = Math.abs(value).toFixed(2);
  return `${degrees}° ${value < 0 && degrees !== "0.00" ? negative : positive}`;
}
