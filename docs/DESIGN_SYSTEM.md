# Design system

The console uses a dark maritime palette with a geographic canvas and a persistent service status panel. Map controls occupy the upper right of the canvas and the lower edge shows the current coordinates, zoom, and basemap credit.

| Role | Color |
| --- | --- |
| Workspace canvas | `#0a101b` |
| Panels | `#111b29` |
| Borders | `#263749` |
| Primary text | `#eaf1f8` |
| Secondary text | `#9cafc2` |
| Ready and active UI | `#68dbc6` |
| Unavailable state | `#f2be78` |
| Map water | `#0a1724` |
| Map land | `#162e3d` |

Use Segoe UI or the system sans-serif for navigation and headings. Use the system monospace stack for coordinates and timestamps. Bundled styles avoid remote font requests. Keep readable status text adjacent to indicators. Use visible keyboard focus, semantic titles, labels for icon buttons, and a live region for readiness changes. On narrow screens, stack the map and status panels and hide the planned-module sidebar.
