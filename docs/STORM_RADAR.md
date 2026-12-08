# STORM radar workspace

Phase 5B adds an operational radar workspace at `/storm`. It reads stored
provider frames from the STORM catalog, renders them as MapLibre raster tiles
through a bounded local proxy, and plays the provider's own timestamps in order.
It never manufactures frames, interpolates missing weather or extrapolates
future radar.

## Workspace

| Region | Contents |
| --- | --- |
| Status bar | Mode chip, coverage, selected frame time and age, product, stored frames and gaps, active alerts, archive state, panel controls and workspace expansion |
| Left panel | Radar visibility and opacity, provider and product, history range, reflectivity legend, regions and saved locations, basemap |
| Map | Two MapLibre raster sources over the shared NEXUS basemap, clustered weather stations, zoom and pan controls, coordinate inspection, legend and attribution |
| Inspector | Place search, selected coordinates, coverage, measured station conditions, modeled fallback, alerts, nearby stations, freshness and forecast controls |
| Timeline | Play, previous, next, live, speed, loop, frame slider, provider timestamps, gap markers and frame position |

Panels collapse independently; the expanded mode hides the application sidebar
and both side panels. Below 760 px the layer and inspector panels become
dialogs, the timeline stays docked and the status strip keeps only the mode and
panel controls. Application navigation remains available, and `/storm` is a
top-level module.

## Location intelligence (Phase 5C)

Selecting a point, place, saved location or station loads one
`LocationIntel` response used by the inspector, hourly/daily timelines and seven
coordinated charts. Measured station values are rendered separately from model
values, and charts shade the observation period before “now” while breaking
lines at missing provider values. Saved locations open a comparison tab with
add, rename, reorder, delete and reload persistence; configured rows are
protected. Deep links accept `?location=slug`, `?station=IDENT` and
`?lat=&lon=&name=&tz=`; on mobile they open the relevant sheet.

## Data flow

1. `GET /api/storm/radar/frames?provider=…&hours=2` returns every enabled
   product for the provider and its frames. The client requests it once per
   provider and range, not per frame or scrub.
2. `orderFrames` sorts by provider timestamp, removes duplicates, and keeps the
   selected range. Gaps are derived from the median cadence; a missing step is
   marked, never filled.
3. The Zustand store holds the frame list, selected index, playback state and
   persisted preferences. Only leaf components subscribe to `frameIndex`, so
   playback does not rerender the workspace.
4. `radar.ts` subscribes to the store outside React and swaps MapLibre sources.
   A hidden source loads the target frame at opacity 0; when its tiles finish,
   the new source becomes visible and the old one is cleared. A six-second
   timeout keeps the previous frame visible and reports the delay.
5. `MapPanel` installs the radar layers beside the existing basemap and aviation
   layers, and removes them on teardown. ATLAS and SKYLINE never install them.

## Playback semantics

| State | Meaning |
| --- | --- |
| `LIVE` | The newest stored provider frame is selected and is not stale |
| `STALE` | The newest provider frame is older than `max(15 min, 3 × median cadence)` |
| `PLAYBACK` | The animation is running |
| `HISTORICAL` | An older provider frame is selected while paused |
| `NO FRAMES` | The provider has no stored frames for the product and range |

- Play advances with the provider cadence divided by the speed (0.5×, 1×, 2×,
  3×). At the end it loops to the first frame when loop is on, otherwise stops
  on the newest frame.
- Scrubbing changes the selected frame immediately. Intermediate values are
  coalesced: a burst of 24 updates in the verification run produced seven tile
  requests for one distinct frame.
- `Live` returns to the newest frame and pauses. It also clears the historical
  selection.
- Speeds and ranges are preferences, not clock-driven playback: the speed
  changes the interval between provider frames, never their timestamps.
- Shortcuts work outside form controls, open dialogs and the map canvas:
  `Space` play/pause, `←`/`→` step, `L` return to live, `Escape` leave expanded
  mode.

Persisted preferences: provider, product, history range (1 or 2 hours), opacity,
visibility, speed, loop and panel visibility. The selected location, basemap and
map camera use the existing workspace preferences.

## Imagery

MapLibre requests
`/api/storm/radar/tiles/{provider}/{product}/{z}/{x}/{y}.png?time=<provider time>`.
The API checks that the provider, product and timestamp match a stored
`storm_raster_frames` row before building the upstream URL:

- nowCOAST: WMS 1.3.0 `GetMap` with CRS:84 bounds derived from EPSG:3857 tile
  math, 256×256, `image/png`.
- IEM: the stored XYZ template with `{z}/{x}/{y}` substituted.

Only `nowcoast.noaa.gov` and `mesonet.agron.iastate.edu` are allowed; redirects
are refused. Zoom is capped at 10, responses at 2 MiB, concurrency at 8, each
fetch at 6 seconds, and the in-process cache at 512 tiles / 64 MiB for 6 hours.
Tiles are served with a one-day immutable cache header and `x-radar-frame`.

The reflectivity legend is the provider-rendered palette approximation, marked
as such. Coverage is shown in the status bar and panel: the CONUS mosaic covers
roughly 130°–60° W and 20°–55° N. An area outside coverage is reported as
unavailable, never as clear sky.

## Verification

Verified on December 7, 2026 against an isolated Compose project
(`nexus-storm-verify`) with live provider data. No production deployment was
performed.

- Real CONUS imagery rendered at the correct coordinates through the proxy:
  `200 image/png`, `cache-control: public, max-age=86400, immutable`,
  `x-radar-frame` set; unknown frame `404`; zoom 12 `422`.
- Playwright: 9 STORM tests and 8 workspace tests passed against the running
  stack, including real tiles, looping playback, rapid scrubbing, visibility and
  opacity, region changes, provider outage, stale radar, mobile sheets, expansion
  and ATLAS/SKYLINE navigation.
- A 6.2-second playback requested 89 tiles (244 KB); a 24-step rapid scrub
  requested 7 tiles for one distinct frame; no requests arrived after the module
  unmounted and 0 tile responses failed.
- Screenshots: [CONUS](screenshots/storm-radar-conus.png),
  [historical frame](screenshots/storm-radar-historical.png),
  [Washington region](screenshots/storm-radar-washington.png),
  [mobile](screenshots/storm-radar-mobile.png).

## Limits

- Coverage follows the provider mosaics. Alaska, Hawaii, the Caribbean and Guam
  are catalogued but only CONUS is configured by default; the map does not
  invent radar outside a product's footprint.
- nowCOAST supplies 36 frames per layer, about two hours at a four-minute
  cadence. IEM publishes one composition per collection, so its history grows
  only while the worker runs.
- The tile cache is per API process. Multiple API replicas would each keep their
  own copy.
- The API needs outbound access to the two allowlisted hosts; see
  [deployment](DEPLOYMENT.md#configure-storm).
- Location intelligence depends on stored NWS stations and forecasts. An
  international point has no measured station and correctly shows model values
  only. The station layer is the configured station set, not a national feed.
- Phase 5C adds no push notifications. Saved locations refresh through the
  bounded worker schedule and are read from stored runs.
