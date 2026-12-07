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
