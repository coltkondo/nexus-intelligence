# Roadmap

## Phase 1 foundation

Establish the local map console, API, spatial database, schema migrations, scheduler, container builds, and automated checks. See [progress](PROGRESS.md) for the latest verification.

## Geospatial workspace

Build the responsive Overview around an interactive basemap and the layer, command, and inspection workflows. Add future-module routes and an opt-in demo. The first real ingestion connector is a separate milestone.

## ATLAS earthquake intelligence

Collect and retain USGS earthquake snapshots through the worker, expose read and freshness endpoints, and display real observations in ATLAS and Overview. Use this collector as the starting point for subsequent reviewed data sources.

## Phase 4A SKYLINE aviation infrastructure

Collect recent adsb.lol positions for operator-configured regions, with Washington and Atlanta as defaults. Use a shared request budget and provider cooldown, retain a bounded archive, and expose regional observations, traffic, trails and health through the read-only API. [SKYLINE API](SKYLINE_API.md)

Phase 4B adds the radar workspace described below. Route or ETA inference requires supporting data and a separate review.

## Phase 4B SKYLINE aviation radar

Use the shared MapLibre workspace for observed aircraft positions, altitude colors, clustering, selectable aircraft, region circles and airport reference presets. Explore the cached regional snapshot in a searchable and sortable table, inspect reported measurements, and review six hours of retained fixes with gap-aware trails and measurement charts. Overview includes aircraft observations and shared selection.

The interface labels freshness, collection cadence, source attribution and limited receiver coverage. Regional traffic history charts the per-region counts retained with each successful snapshot, with an explicit empty state before collections accumulate. [Verification](PROGRESS.md#phase-4b-skyline-aviation-radar)

## Phase 4B.1 synchronization and motion

Refresh the local SKYLINE cache every ten seconds by default, preserving map state, selection and filters. Pause background work, recover on focus and reconnection, and keep provider polling in the worker.

Optional client projections use source observation time, reported ground speed and track, a sixty-second airborne limit and a twenty-second limit below 5,000 feet. Estimated positions have distinct markers, labels and optional connectors to the confirmed fix. Recorded trails and charts retain confirmed observations. [Verification and measured performance](PROGRESS.md#phase-4b1-synchronization-and-motion)

## Phase 4B.2 regional traffic history

Retain one observed-aircraft count per successful regional snapshot, prune it with the configured retention window, serve a bounded same-origin read endpoint, and chart recent history with explicit empty, single-snapshot and receiver-coverage states. [Verification](PROGRESS.md#phase-4b2-regional-traffic-history)

## Phase 4C SKYLINE airport intelligence

Add validated OurAirports reference records and true-heading runway geometry for KDCA, KIAD, KBWI, and KATL. Collect batched METAR and TAF reports through the existing worker, with a separate provider ledger, offline-safe persistence, conservative weather interpretation, and structured forecast groups. Expand SKYLINE into coordinated Radar, Airports, and airport-detail views with a runway wind-component table, nearby observed traffic, weather and traffic history, multi-airport comparison, favorites, source health, and an explicitly experimental observed-track runway inference.

The phase reuses the stored aircraft archive and confirms that airport analytics never treat client-side motion estimates as observations. Provider requests remain bounded and separate from adsb.lol. Browser reads remain same-origin and cannot trigger collection. [Verification](PROGRESS.md#phase-4c-skyline-airport-intelligence)

Phase 4D should reconcile the complete SKYLINE module before work moves to ARCHIVE.

## Phase 5A STORM weather data foundation

Adds NWS alerts, station metadata, observations and grid forecasts, Open-Meteo model forecasts, radar catalog metadata from nowCOAST and IEM, and eleven PostGIS tables behind read-only `/api/storm/*` routes. Collection stays in the existing worker with independent schedules, quotas, cooldowns and retention. No weather interface is added in this phase. [Verification](PROGRESS.md#phase-5a-storm-weather-data-foundation) · [API](STORM_API.md) · [Data](STORM_DATA.md)

## Phase 5B STORM interactive radar

Adds the `/storm` workspace and a bounded radar tile proxy: status bar, layer panel, MapLibre radar, context inspector and a provider-timestamped timeline with playback, scrubbing, live return, speed, loop and a one- or two-hour range. Real imagery is positioned through the provider's CRS, missing frames remain gaps, and live, historical, stale and unavailable states are distinct. ATLAS and SKYLINE maps are unchanged. [Verification](PROGRESS.md#phase-5b-storm-interactive-radar) · [Radar workspace](STORM_RADAR.md) · [API](STORM_API.md)

## Phase 5C STORM location intelligence

Adds map, geocoding-search, saved-location, station and URL selection; a measured-versus-modeled location inspector; 24/48-hour and seven-day timelines; coordinated observation/forecast charts; a clustered station layer; and saved-location CRUD and comparison. Browser-added locations join the bounded worker forecast refresh. The API adds cached geocoding and point forecasts, location summaries, nearby stations and saved-location writes while the database adds user/configured location ownership through migration `0007_storm_saved_locations`. [Verification](PROGRESS.md#phase-5c-storm-location-intelligence) · [API](STORM_API.md) · [Data](STORM_DATA.md)

## Phase 5D STORM severe weather intelligence

Adds official alert geometry and lifecycle intelligence: direct Polygon/MultiPolygon support, cached official zone resolution for alerts without polygons, an interactive severity-styled alert layer, a severe weather event console, an alert inspector with update history and radar context, PostGIS saved-location intersections, and explicit stale/degraded feed states. Migration `0008_storm_alert_intelligence` adds alert provenance, version snapshots and zone cache tables. WATCHTOWER notification delivery remains a future phase. [Verification](PROGRESS.md#phase-5d-storm-severe-weather-intelligence) · [API](STORM_API.md) · [Data](STORM_DATA.md)

## Phase 5E STORM atmospheric visualization

Adds a shared atmospheric layer registry and map rendering for genuine ECMWF IFS 0.25° sampled wind, temperature, MSL and surface pressure, precipitation, cloud cover, humidity and gusts, plus NASA GIBS / NOAA GOES-East GeoColor, clean infrared and visible satellite imagery. Includes pressure contours derived only where meteorologically meaningful, wind direction/speed vectors, Celsius/Fahrenheit and hPa/inHg display, point inspection, independent model/satellite time controls, mismatch disclosure and resource cleanup. No global model ingestion, animated particles, synthetic pressure markers or database migration. [Verification](PROGRESS.md#phase-5e-storm-atmospheric-visualization) · [Atmosphere](ATMOSPHERE.md) · [API](STORM_API.md) · [Data](STORM_DATA.md)

## Phase 5F cross-module weather intelligence

Connects STORM and SKYLINE through optional aircraft, airport and weather overlays without another ingestion path. Adds aircraft and airport weather context panels, station-based regional analytics, a compact Overview summary and reusable contracts for future WATCHTOWER and ARCHIVE work. No migration, broker or ATLAS change. [Verification](PROGRESS.md#phase-5f-cross-module-weather-intelligence) · [API](STORM_API.md#cross-module-integration) · [Architecture](ARCHITECTURE.md)

## Future modules

| Module | Intended capability |
| --- | --- |
| SKYLINE | Airport intelligence and expanded aviation research (Phase 4C implemented) |
| ATLAS | Earthquakes and natural events |
| STORM | Weather observations, forecasts, alerts, interactive radar, atmospheric layers and cross-module aircraft/airport context (Phase 5F implemented) |
| SIGNAL | News and public information |
| QUANT | Financial and economic data |
| SENTINEL | Personal infrastructure telemetry |
| ARCHIVE | Historical playback and research |
| WATCHTOWER | Custom alerts and notifications |

Review each new external data source before integrating it. Establish data ownership, request limits, reproducible fixtures, and idempotent ingestion before enabling a feed. Plan retention, operator authentication, and access controls as the application starts handling additional data or users.
