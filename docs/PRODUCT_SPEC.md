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

The foundation uses a bundled basemap, health endpoints, and a scheduler heartbeat. External connectors, live observations, user accounts, alerts, playback, and deployment to the HP ENVY belong to later work. See the [roadmap](ROADMAP.md).
