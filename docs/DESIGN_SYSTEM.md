# Design system

The console uses a deep navy workspace, dark slate panels, and cyan for interaction and selection. Keep the map dominant. Desktop navigation, the inspector, and the event stream collapse independently. Narrow workspaces use bottom sheets and a compact map toolbar.

| Role | Color |
| --- | --- |
| Workspace canvas | `#090f17` |
| Panels | `#111a25` |
| Borders | `#273646` |
| Primary text | `#e9f1f7` |
| Secondary text | `#a0b0c1` |
| Ready and active UI | `#83d7e4` |
| Warnings and natural events | `#f4bd72` |
| Local map water | `#08141f` |
| Local map land | `#1b2e3d` |

Use Segoe UI or the system sans-serif for navigation and headings. Use tabular monospace for coordinates, zoom, UTC, and freshness timestamps. Keep readable status text adjacent to indicators. Use visible keyboard focus, semantic titles, and labels for icon buttons. Keep attribution visible at the map edge and place the legend and camera readout on a solid dark surface. The default OpenFreeMap Dark style uses workspace colors for land, water, national boundaries, and key labels. Honor reduced-motion settings for camera transitions.

USGS marker radius in pixels is `clamp(5 + 1.8 × magnitude, 4, 17)`. Unknown magnitudes use a four-pixel slate marker. Colors follow bands below 2, 2 to below 4, 4 to below 6, and 6 or above. Color encodes reported magnitude. MapLibre clusters points through zoom 5 and interaction expands a cluster. The local fallback keeps cluster markers functional. Cluster count labels appear on basemaps with glyphs. Display filtered statistics with their occurrence window and a known-depth denominator.
