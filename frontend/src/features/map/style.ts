import type {
  GeoJSONSourceSpecification,
  StyleSpecification,
} from "maplibre-gl";

function range(start: number, end: number, step: number) {
  return Array.from(
    { length: (end - start) / step + 1 },
    (_, index) => start + index * step,
  );
}

const longitudes = range(-180, 180, 10);
const latitudes = range(-80, 80, 10);
const grid: GeoJSONSourceSpecification["data"] = {
  type: "MultiLineString",
  coordinates: [
    ...range(-165, 165, 15).map((longitude) =>
      latitudes.map((latitude) => [longitude, latitude]),
    ),
    ...range(-75, 75, 15).map((latitude) =>
      longitudes.map((longitude) => [longitude, latitude]),
    ),
  ],
};

export const mapStyle: StyleSpecification = {
  version: 8,
  sources: {
    land: { type: "geojson", data: "/data/ne_110m_land.geojson" },
    grid: { type: "geojson", data: grid },
  },
  layers: [
    {
      id: "ocean",
      type: "background",
      paint: { "background-color": "#0a1724" },
    },
    {
      id: "land",
      type: "fill",
      source: "land",
      paint: { "fill-color": "#162e3d" },
    },
    {
      id: "grid",
      type: "line",
      source: "grid",
      paint: { "line-color": "#294252", "line-width": 1, "line-opacity": 0.62 },
    },
    {
      id: "coast",
      type: "line",
      source: "land",
      paint: { "line-color": "#365868", "line-width": 1 },
    },
  ],
};
