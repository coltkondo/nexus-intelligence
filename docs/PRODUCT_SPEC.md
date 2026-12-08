# Product specification

NEXUS Intelligence gives a self-hosting operator one console for inspecting geographic context, monitoring configured data sources, and eventually reviewing historical observations and alerts.

## Phase 1 user experience

- Open a local operations overview and pan, zoom, reset, or toggle the world map grid.
- Check API reachability and whether PostgreSQL, PostGIS, and the migration revision are ready.
- See which modules are planned and whether a data feed is configured.
- Run the full stack from one Compose project, with the browser calling the API on the same origin.

## Acceptance criteria

- Development and production images can be built from pinned dependencies and image references.
- Development starts and renders the world map. Production uses Nginx on `127.0.0.1:8090`.
- The readiness endpoint reaches PostgreSQL, invokes PostGIS, and verifies the Alembic head.
- A dedicated worker records a single scheduler heartbeat per interval across competing processes or restarts.
- Local quality checks and CI cover both build paths, API contracts, database readiness, and browser behavior.

## Scope

The foundation uses a bundled basemap, health endpoints, and a scheduler heartbeat. See the [roadmap](ROADMAP.md).

## Geospatial workspace phase

- Provide an Overview operations console with a resizable map, collapsible desktop panels, mobile bottom sheets, and fullscreen and wallboard views.
- Load the configurable OpenFreeMap Dark basemap with source attribution. Keep the interactive map usable via bundled Natural Earth geography when the external map service fails.
- Support local geographic search, six camera presets, layer visibility, map and stream selection, and a keyboard command palette. Persist display settings in the browser.
- Route to each future module page. Clearly label synthetic data in opt-in demo mode and keep it out of the default event stream.
- Keep the Phase 1 API, database, and worker contracts operational.

## ATLAS earthquake intelligence

- Display genuine recent USGS earthquake observations in ATLAS and Overview, with time, magnitude, depth, and text filters. Provide map clustering, event inspection, original source links, and archive statistics.
- Collect and normalize source snapshots in the worker. Retain events as the upstream rolling window advances, and preserve history across restarts. Show the last successful synchronization and stale-data warnings.
- Label statistics by the selected occurrence window and the records captured by this installation. Keep exercise data in opt-in demo mode. User accounts, alerts, playback, and deployment remain separate work.

## Phase 4A SKYLINE aviation infrastructure

- Collect real regional aircraft fixes from adsb.lol through opt-in worker polling. Default to Washington and Atlanta at ten-minute intervals.
- Provide a read-only API for positions, regional traffic, search, recent observation trails, and collection health. Include source attribution, observation time, synchronization time, and stale status.
- Share the request budget across collection attempts and restarts. Retain seven days of detailed fixes by default. Aircraft identities can appear across multiple flights.
- Add aircraft visualization and inspection in a later phase. Phase 4A serves reported observations without route, destination, or arrival estimates.

## Phase 4B SKYLINE aviation radar

- Open SKYLINE to explore observed regional traffic on the shared map. Filter by monitoring region, barometric altitude, ground speed, ground state, aircraft type and freshness. Search callsigns and addresses, sort the results and select aircraft from the table or map.
- Display reported ground track through rotated silhouettes, altitude through color, ground observations in amber and stale observations with reduced opacity. Unknown track uses a circular marker.
- Inspect source measurements with explicit units, observation timestamps and unknown fields. Follow the newest stored fix, copy attributed details, and inspect six hours of history with measurement charts. Trails break across gaps over twenty minutes and across the antimeridian.
- Retain one observed-aircraft count per successful regional snapshot and chart recent regional history with explicit empty, single-snapshot and receiver-coverage states.
- Show region circles and airport reference centers for DCA, IAD, BWI and ATL. Keep display preferences locally, support mobile inspection, fullscreen and wallboard, and include aircraft in Overview.
- Identify collection status, quota, capped snapshot coverage and the provider's attribution. Treat the display as informational and unsuitable for flight navigation.

## Phase 4B.1 synchronization and motion

- Synchronize cached observations automatically with a configurable ten-second default. Preserve selection, filters and camera state, pause hidden-tab work, and recover after focus or reconnection.
- Offer optional, bounded geodesic estimates with sixty-second airborne and twenty-second low-altitude defaults. Ground, invalid, stale and expired observations use confirmed coordinates.
- Distinguish estimates from confirmed fixes through marker state, labels, inspector coordinates and optional extrapolation segments. Retain authoritative historical observations in trails and charts.
- Provide motion, quality, limits and synchronization controls with persisted preferences. Measure isolated simulated workloads at 100, 500 and 1,000 aircraft.

## Phase 4C airport intelligence

- Open **Airports** inside SKYLINE to compare cached conditions for KDCA, KIAD, KBWI and KATL, inspect validated runway geometry, read decoded METAR and TAF groups, calculate true-reference runway wind components, and explore confirmed nearby traffic and bounded history.
- Airport weather is collected by the worker from the NOAA Aviation Weather Center on an independent schedule and stored locally. The browser never contacts the weather or aircraft provider.
- Airport reference records are versioned OurAirports data. Published runway closure and lighting describe the retrieved dataset, not live airport status.
- Nearby counts and traffic history use confirmed stored aircraft positions within a selected geodesic radius. They are observations within receiver coverage, not official traffic, passenger volumes, or arrival/departure counts.
- Experimental runway inference uses multiple confirmed airborne fixes and returns qualitative evidence labels, including insufficient evidence. It is never official runway status and does not select a runway.
- Multi-airport comparison and wind components are informational, not operational safety rankings or flight-planning recommendations.

## Phase 5A STORM weather data foundation

- Collect official NWS alerts, station metadata, latest station observations and hourly/daily forecasts for the configured stations and states. Collect global Open-Meteo model forecasts for configured saved locations. Both run in the existing worker on independent persisted schedules.
- Present model output as forecast, never as a measured observation. Mean-sea-level and surface pressure are separate values, and missing measurements stay unknown rather than zero.
- Expose saved locations, forecast runs with provenance and freshness, alert lifecycle, provider health and radar catalog metadata through read-only `/api/storm/*` routes. Provider failures appear as degraded responses with issues, not as empty success.
- Survey NOAA nowCOAST and Iowa Environmental Mesonet radar services and store product, frame-time, coverage, attribution and retrieval metadata. Imagery downloads and the radar map are out of scope for this phase.
- Reuse SKYLINE METAR, TAF and airport data through an optional ICAO link instead of a second aviation weather pipeline.
- Keep the browser free of provider requests. A hundred open tabs must not produce a hundred upstream calls.

## Phase 5B STORM radar workspace

- Open **Storm** as a top-level module with a regional status bar, layer panel, MapLibre map, context inspector and radar timeline. Panels collapse, the map expands, and mobile uses sheets without losing global navigation.
- Render genuine provider imagery with visibility, opacity, timestamp, coverage, stale and unavailable states, the reflectivity legend and attribution. Do not invent imagery, storm cells or precipitation; an area outside coverage is never presented as clear.
- Animate stored provider frames in order: play and pause, step, scrub, live, speed, loop, a one- or two-hour range and return to latest. Missing frames are gaps, timestamps come from the provider, and playback never extrapolates radar into the future.
- Serve tiles through a bounded local proxy that accepts only stored frames and allowlisted hosts. The browser stays off provider hosts and provider outages remain visible and recoverable.
- Playback must not request frames the user did not select, must not rerender the workspace per frame, and must stop on unmount. ATLAS and SKYLINE keep their existing maps and navigation.
- Present the sharpened interface as informational situational awareness, not a warning service or a substitute for official weather guidance.

## Phase 5C STORM location intelligence

- Select a location by map click, verified geocoding search, saved location, weather station or URL parameters. Debounce search, normalize coordinates for cache reuse, and never poll forecasts on map movement alone.
- Show a location inspector with name, coordinates, local timezone, measured conditions when a station is available, modeled fallback, apparent temperature, humidity, dew point, wind and gusts, pressure type, visibility, clouds, precipitation, forecast summary, nearby stations, active alerts, source, timestamps, distance, freshness and coverage. Measured and modeled values stay visibly separate.
- Provide a 24/48-hour hourly timeline, seven-day outlook, condition icons, high/low, precipitation probability and amount, wind and gusts, and sunrise/sunset. Store UTC and display the location's local time.
- Provide seven coordinated charts for temperature/apparent, precipitation probability, precipitation amount, wind/gusts, pressure, humidity and cloud cover. Share one cursor, show units and gaps, distinguish measured history from model forecasts, and never present interpolated points as additional observations.
- Render clustered weather stations with selection, latest measured conditions, observation time, distance and stale/incomplete flags.
- Add, rename, remove and reorder saved locations with persisted preferences and a compact comparison of latest conditions and the upcoming forecast. Include user locations in the bounded worker refresh schedule. Do not add push notifications.
- Serve location summaries, cached point forecasts, nearby stations, bounded histories, saved-location CRUD and freshness from the local API. Do not duplicate provider calls across inspector, charts and comparison.
- Keep radar playback and imagery available when forecasts fail. Do not invent weather values or station observations.

## Phase 5D STORM severe weather intelligence

- Render genuine official NWS alert areas on the STORM map with severity styling, warning/watch differentiation, selection, optional labels, expiration emphasis and overlap-aware translucent fills. Alerts without usable geometry stay in the event list; never substitute a bounding box or circle.
- Resolve missing direct geometry from cached official NWS zone boundaries, preserve whether geometry is provider-supplied or zone-derived, mark partial coverage honestly and keep the original alert text unchanged.
- Provide a dedicated severe weather console with active warnings, watches/advisories, recent issuances, expired/cancelled history, significant regional events, saved-location intersections and filters for event, severity, office, region, status and time. Search official headlines and affected-area descriptions.
- Inspect an alert's official event, severity, urgency, certainty, issuing office, affected areas, description, instructions, active period, stored update history, source link, intersecting saved locations and relevant archived radar context. Do not generate an LLM summary.
- Use PostGIS intersections for saved locations and never claim a precise location is affected when only absent or partial geometry is available. Deduplicate alerts across list, map and intersection queries.
- Preserve withdrawn, cancelled and expired alerts through retention; a provider outage must never delete stored alerts or be presented as an all-clear. The interface must state that NEXUS is not a replacement for official emergency warning channels.
- Do not implement WATCHTOWER notifications or delivery in this phase.

## Phase 5E STORM atmospheric visualization

- Provide a shared atmospheric layer registry with provider, product, coverage, source and display resolution, units, forecast/observation classification, available times, legend, opacity, availability and time controls. Support independent activation and complete source/layer cleanup.
- Render wind direction and speed only from genuine atmospheric vectors. Use meteorological direction-from for the label and the opposite travel bearing for the drawn vector; handle east/west and north/south components and the antimeridian without drawing false world-spanning lines. Do not generate animated particles or a dense fabricated field when only a sampled lattice exists.
- Render temperature, MSL pressure, surface pressure, precipitation, cloud cover, humidity and wind gusts as genuine sampled model fields. Support Celsius/Fahrenheit, hPa/inHg and m/s/mph display; show the retrieved-grid range, source resolution, request lattice, valid time and sampling caveat. Do not imply street-level precision.
- Keep mean sea-level pressure and surface pressure distinct. Draw contours only from the sampled MSL field and mark labels as derived. Do not draw high/low markers without a documented, validated classification.
- Integrate verified NASA GIBS / NOAA GOES-East GeoColor, clean infrared and visible imagery with actual image timestamps, historical frame selection, attribution, loading and unavailable states. Visible imagery is daylight-only; satellite imagery is never labelled precipitation radar.
- Keep radar time, satellite observation time and forecast valid time separate. Offer a unified selected forecast time and optional satellite alignment, but disclose every layer's resolved timestamp and any mismatch rather than silently mixing observations and forecasts.
- Bound field requests by viewport and quality, cache them, limit satellite tiles by zoom and provider frame, avoid continuous global ingestion, and keep the deployment practical without the RTX desktop. Remove atmospheric resources when switching layers or leaving STORM.
- Do not add a database migration, provider write path or new worker schedule in this phase.

## Phase 5F cross-module weather intelligence

- Add optional SKYLINE aircraft positions, existing estimated-motion indicators, selection, airport locations and flight category, trails and links back to the SKYLINE inspector inside STORM. Reuse the existing aircraft snapshot; do not introduce another ADS-B polling pipeline.
- Add opt-in STORM radar, official alert, satellite and supported atmospheric layers to SKYLINE through shared map components. Keep every aviation layer above weather and display the actual provider or valid time of each active weather layer beside aircraft observation freshness.
- For a selected aircraft, show official alert proximity, nearby airport weather, a stored surface forecast, a recent confirmed track and radar context when available. Clearly separate surface conditions, radar reflectivity and aircraft-altitude conditions. Do not infer encounters, turbulence, route deviations or avoidance from map overlap, estimate reflectivity from image pixels, or provide flight-planning advice.
- In SKYLINE airport inspection, add STORM radar context, nearby alerts, location forecasts, station observations and existing METAR/TAF. Label a general surface forecast as not official aviation weather and support same-airport navigation in both directions.
- Add a STORM regional analytics workspace for active alerts by event and severity, station temperature and wind distributions, pressure trends, forecast summaries, saved-location comparisons and recent events. Distinguish station-based statistics from area-weighted statistics, expose sample counts, coverage, source and window, and do not calculate regional precipitation coverage without a validated raster mapping.
- Extend the Overview with STORM provider status, active warning count, saved-location summaries, latest radar time, significant alerts and quick access to `/storm`. Do not show placeholder counts or fabricate metrics.
- Define reusable contracts for normalized geospatial events, alert lifecycle events, data-source health, saved-location intersections, historical weather queries and timestamped map layers. Prepare for WATCHTOWER and ARCHIVE without implementing them or adding a broker.
- Preserve ATLAS and the existing Overview architecture; weather failures must not break aviation selection, radar playback or airport inspection.

Model values are forecasts, not observations. Satellite imagery is contextual, not an official warning or navigation product. Map overlap is not evidence that an aircraft encountered a storm.
