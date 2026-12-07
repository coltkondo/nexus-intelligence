# Implementation progress

## Phase 1 foundation

### Implemented

- React/Vite overview with local MapLibre basemap, map controls, and live API and database status.
- FastAPI service, validated database configuration, PostgreSQL/PostGIS bootstrap, and Alembic migration.
- Dedicated heartbeat worker with transactional per-slot deduplication and retention.
- Development and production Compose, digest-pinned base images, locked dependencies, tests, and CI.
- Product, architecture, data, design, roadmap, and deployment documentation.

### Verification

Verified on Windows with Docker Desktop using Linux containers on December 6, 2026.

| Check | Result |
| --- | --- |
| Development Compose | Built and started on `127.0.0.1:5173` |
| Production Compose | Built and started locally on `127.0.0.1:8090`. Only Nginx had a host port mapping. |
| Liveness and readiness | Both returned HTTP 200 with the database running. Stopping it left liveness at 200 and changed readiness to 503. Readiness returned to 200 after restart and the database system identifier stayed the same. |
| Database and schema | PostgreSQL 18.7 and PostGIS 3.7.0. Alembic reached `0001_worker_runs` with no pending schema changes. |
| Worker | Fresh heartbeat in both stacks. Four concurrent calls produced one committed heartbeat for the probe slot. A repeat call skipped the slot. |
| Backend | Ruff lint and formatting passed. Pytest passed 7 tests using Python 3.14.9. |
| Frontend | ESLint, Prettier, TypeScript, and Vite build passed. Vitest passed 4 tests. |
| Browser | Playwright passed 3 tests on development and 3 on production. The production map was also inspected after rendering. |
| Production resource check | The four services used about 212 MiB combined in a local idle snapshot. Their configured limits sum to 1,664 MiB. |

Phase 1 is ready for review. See [README](../README.md) and the [deployment runbook](DEPLOYMENT.md) for the commands. The GitHub Actions workflow is committed. Hosted CI and deployment to the HP ENVY remain pending.

### Remaining risks

- Vite reports that the lazy-loaded MapLibre JavaScript and its worker exceed the default chunk-size warning threshold. Both were served and exercised in the production browser checks.
- Measure sustained load and disk usage on the HP ENVY when deployment is authorized and representative feeds are selected.
- Confirm the target's Tailscale Serve routing and access controls during the deployment phase.
- Design outbound network access, ingestion retries, and source-specific retention when the first connector is selected.

## Geospatial workspace

Implemented the Overview console, configurable OpenFreeMap Dark basemap with a Natural Earth fallback, local geographic search, map overlays and inspection, responsive panels, and all nine module routes. Synthetic events require an explicit demo opt-in. The first live event connector remains a separate milestone.

### Verification

Verified locally on Windows with Docker Desktop and Chromium on December 6, 2026.

| Check | Result |
| --- | --- |
| Development and production Compose | Both built and reached healthy state. Nginx served `/api/` and module deep links on `127.0.0.1:8090`. |
| Live basemap | Desktop and portrait mobile Chromium loaded the real OpenFreeMap style, tile metadata, and vector data through Nginx with visible attribution. The full World preset fit both viewports. |
| Browser tests | Playwright passed 8 tests on development and 8 on production. Coverage includes provider and local map failures, retry, zoom and pan, all presets, keyboard navigation, event selection and filtering, fullscreen, wallboard, and mobile sheets at 375 and 320 px. |
| Frontend | ESLint, Prettier, TypeScript, and the Vite build passed. Vitest passed 12 tests. |
| Backend | Ruff lint and formatting passed. Pytest passed 7 tests. The live database probe confirmed PostGIS, migration readiness, runtime grants, heartbeat freshness, and scheduler deduplication. The production configuration reported Alembic head `0001_worker_runs` and a healthy worker. |

Vite continues to report its chunk-size warning for the lazy-loaded MapLibre module and worker. Hosted CI and HP ENVY deployment remain pending.

## ATLAS earthquake intelligence

Implemented the USGS adapter, coordinated polling in the existing worker, the development collection command, and the retained PostGIS archive. ATLAS and Overview display stored earthquakes with clustering, shared selection, inspection, search and filters, statistics, and freshness information. [ATLAS API](ATLAS_API.md)

### Verification

Verified locally on Windows with Docker Desktop and Chromium on December 6, 2026.

| Check | Result |
| --- | --- |
| Backend quality | Ruff lint and formatting passed. Pytest passed 29 tests covering feed parsing, invalid coordinates, missing fields, revision deduplication, retries, validation, and deadlines. |
| PostGIS and API fixtures | Verified schema head `0002_earthquakes` with `alembic check`, idempotent upserts, older revision protection, history retention, simulated HTTP 503 recovery, list pagination, details, summary, GeoJSON, date, magnitude and depth filters, and antimeridian bounds. |
| Frontend quality | ESLint, Prettier, TypeScript, and Vite passed. Vitest passed 12 tests. The production Docker build passed with the existing MapLibre chunk-size warning. |
| Browser fixtures | Playwright passed 10 tests in development and 10 through production Nginx. The suite exercised rendering and selecting earthquake markers, expanding clusters, synchronized filters and statistics, and loading and stale states. |
| Real USGS smoke test | The first scheduled poll collected 224 genuine observations before the browser opened. The isolated archive held 225 observations after subsequent polls, with 224 matching the past-24-hour browser window at the smoke check. The manual development command succeeded, and an event kept the same internal ID and first-observed timestamp after PostgreSQL and the worker restarted. |
| Real observations in the browser | Desktop ATLAS rendered the attributed basemap, earthquake clusters, filtered statistics, and an original USGS event link. Mobile Overview displayed the real event stream and opened a USGS detail sheet. |

Archive coverage depends on the snapshots captured by this installation. Hosted CI and HP ENVY deployment remain pending.
