import type { StyleSpecification } from "maplibre-gl";

export const localStyle: StyleSpecification = {
  version: 8,
  sources: {
    land: {
      type: "geojson",
      data: "/data/ne_110m_land.geojson",
      attribution:
        '<a href="https://www.naturalearthdata.com/" target="_blank" rel="noopener noreferrer">Natural Earth</a>',
    },
  },
  layers: [
    {
      id: "ocean",
      type: "background",
      paint: { "background-color": "#08141f" },
    },
    {
      id: "land",
      type: "fill",
      source: "land",
      paint: { "fill-color": "#1b2e3d" },
    },
    {
      id: "coast",
      type: "line",
      source: "land",
      paint: { "line-color": "#365868", "line-width": 1 },
    },
  ],
};

export const providerOrigin = "https://tiles.openfreemap.org";
const defaultDarkStyle = `${providerOrigin}/styles/dark`;

function tintDarkStyle(style: StyleSpecification): StyleSpecification {
  return {
    ...style,
    layers: style.layers.map((layer) => {
      if (layer.type === "background" && layer.id === "background")
        return {
          ...layer,
          paint: { ...layer.paint, "background-color": "#172634" },
        };
      if (layer.type === "fill" && layer.id === "water")
        return { ...layer, paint: { ...layer.paint, "fill-color": "#091420" } };
      if (layer.type === "line" && layer.id.startsWith("boundary_country"))
        return { ...layer, paint: { ...layer.paint, "line-color": "#425467" } };
      if (
        layer.type === "symbol" &&
        (layer.id.startsWith("place_country") || layer.id === "water_name")
      )
        return {
          ...layer,
          paint: {
            ...layer.paint,
            "text-color": "#a4b5c4",
            "text-halo-color": "#0a1420",
          },
        };
      return layer;
    }),
  };
}

export function styleUrl(value: unknown, origin: string): string {
  if (typeof value !== "string" || !value)
    throw new Error("Missing basemap URL");
  const url = new URL(value, origin);
  const allowed =
    (url.origin === providerOrigin && url.pathname.startsWith("/styles/")) ||
    (url.origin === origin &&
      url.pathname.startsWith("/data/") &&
      url.pathname.endsWith(".json"));
  if (!allowed || url.username || url.password || url.search || url.hash)
    throw new Error("Unsupported basemap URL");
  return url.href;
}

export async function loadOpenFreeMap(
  signal: AbortSignal,
): Promise<StyleSpecification> {
  const response = await fetch("/map-config.json", {
    signal,
    cache: "no-cache",
  });
  if (!response.ok) throw new Error("Map configuration unavailable");
  const config = await response.json();
  const url = styleUrl(config?.openFreeMapStyle, window.location.origin);
  const styleResponse = await fetch(url, {
    signal,
    redirect: "error",
    credentials: "omit",
  });
  if (!styleResponse.ok) throw new Error("Basemap style unavailable");
  const style: StyleSpecification = await styleResponse.json();
  if (style.version !== 8 || !Array.isArray(style.layers) || !style.sources)
    throw new Error("Invalid map style");
  return url === defaultDarkStyle ? tintDarkStyle(style) : style;
}
