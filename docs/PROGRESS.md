# Phase 1 progress

## Implemented

- React/Vite overview with local MapLibre basemap, map controls, and live API and database status.
- FastAPI service, validated database configuration, PostgreSQL/PostGIS bootstrap, and Alembic migration.
- Dedicated heartbeat worker with transactional per-slot deduplication and retention.
- Development and production Compose, digest-pinned base images, locked dependencies, tests, and CI.
- Product, architecture, data, design, roadmap, and deployment documentation.

## Verification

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

## Remaining risks

- Vite reports that the lazy-loaded MapLibre JavaScript and its worker exceed the default chunk-size warning threshold. Both were served and exercised in the production browser checks.
- Measure sustained load and disk usage on the HP ENVY when deployment is authorized and representative feeds are selected.
- Confirm the target's Tailscale Serve routing and access controls during the deployment phase.
- Design outbound network access, ingestion retries, and source-specific retention when the first connector is selected.
