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

SKYLINE aircraft use cyan below 3,000 meters barometric altitude, blue from 3,000 to below 9,000 meters, violet at 9,000 meters and above, and slate for unknown altitude. Ground observations use amber. Stale markers use half opacity and the inspector and table also label freshness in text. A circular marker denotes unavailable ground track. Silhouettes rotate to reported track and retain their recorded positions.

Aircraft cluster through zoom 6. MapLibre draws cluster counts, callsign or address labels, and airport codes using local fonts on the fallback map. Dashed trails join stored fixes only when their separation is at most twenty minutes and they do not cross the antimeridian. Optional trail colors use the endpoint altitude band. Measurement charts plot individual stored values on a UTC time axis with a numeric range and an insufficient-data state.

Phase 4B.1 adds confirmed, estimated, aging, stale and unavailable position states. Estimates use an amber halo and EST label, with optional hollow confirmed-fix markers and dashed amber extrapolation segments. The halo remains visible when optional connectors are hidden. Aging observations reduce opacity, and stale observations fade further. The inspector labels confirmed and estimated coordinates, source age and estimation duration explicitly. These indicators describe display state and provide no statistical confidence claim.

The synchronization disclosure distinguishes frontend cache refresh from provider collection cadence. Reduced-motion settings show confirmed coordinates and disable animated reconciliation. The quality selector caps update frequency, and actual rendering cadence depends on client performance.

Phase 4C airport intelligence reuses the same workspace tokens and typography. Airport markers use the aviation weather category palette: VFR green, MVFR blue, IFR red, LIFR magenta, and neutral gray for unknown. Every color is paired with text. Runways use thin light lines when width is unpublished, a centerline for missing width, and muted styling for published closures. The selected airport ring, dashed nearby-coverage circle, runway labels, and thresholds are lightweight MapLibre layers rather than DOM markers. Airport cards and the comparison table use compact tabular values, dim stale rows, and show missing measurements as an em dash instead of zero. Airport detail tabs stay within the existing inspector surface; the mobile layout keeps a full-width map, a horizontally scrollable airport strip, and a capped bottom sheet. The airport source footer uses the same state tones as other source health indicators.
