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

## Phase 4A SKYLINE aviation infrastructure

Implemented the adsb.lol adapter, persisted regional schedules, a shared rolling request ledger and provider cooldown, a retained PostGIS archive and latest snapshots, and seven same-origin read endpoints. Scheduled collection is opt-in. With the two default regions the ten-minute cadence schedules 288 requests per day against a shared 350-request budget. Detailed fixes are retained for seven days by default. [SKYLINE API](SKYLINE_API.md) · [Configuration](DEPLOYMENT.md#configure-skyline)

### Verification

Verified locally on Windows with Docker Desktop and Chromium on December 6, 2026.

| Check | Result |
| --- | --- |
| Fresh database | Fresh isolated Compose databases reached `0003_skyline`. Alembic schema checks reported no drift. |
| Existing database upgrade | Upgraded an isolated database from `0002_earthquakes` to `0003_skyline`. The PostgreSQL system identifier and a pre-existing ATLAS row were preserved, and the row remained readable through the ATLAS API. |
| Backend | Ruff lint and formatting passed. Pytest passed 49 tests, including 20 SKYLINE cases. |
| PostgreSQL and API fixtures | Verified the recorded adsb.lol fixture on real PostGIS and FastAPI, including worker exclusion, per-region due checks, deduplication across overlapping snapshots, retry debits, restart persistence, provider-wide HTTP 429 cooldown, stale metadata, expiry, restricted grants, API pagination, search and antimeridian bounds. The database heartbeat and ATLAS fixture regressions passed. |
| Bounded provider smoke | Exactly two keyless requests returned 63 Washington-area and 109 Atlanta-area fixes. All 172 fixes and both ledger entries survived restarting the isolated PostgreSQL and worker containers. A subsequent manual invocation at the two-request test cap was blocked as `quota_exhausted` before making a provider request. |
| Compose and security | Development and production builds started healthy. The development test used spare loopback port 5174 and confirmed custom region environment settings and worker-only key placement. Production published only `127.0.0.1:8090`, exposed all seven SKYLINE OpenAPI routes through Nginx, and rejected the development-only manual command. |
| Frontend | ESLint, Prettier, TypeScript and Vite passed. Vitest passed 12 tests. The existing Vite chunk-size warning for MapLibre remains. |
| Browser fixtures | Playwright passed 10 tests in development and 10 through production Nginx, including ATLAS markers, filtering, and stale states. |

See [README](../README.md#run-the-checks) for the reproducible quality and fixture commands and the [Compose runbook](DEPLOYMENT.md#8-first-time-installation) for image builds and migration checks.

### Remaining risks

- adsb.lol coverage varies with receiver availability. Other clients behind the same public IP can consume keyless allowance outside the NEXUS ledger.
- The bounded real smoke tested keyless use. Credential scoping and the request header were exercised with a test value, while authenticated access with a provider-issued key remains unverified.
- Sustained resource usage on the HP ENVY and hosted CI remain unverified for Phase 4A. All work was performed on local projects.

## Phase 4B SKYLINE aviation radar

Implemented the SKYLINE route using the existing aircraft cache and shared MapLibre lifecycle. The map supports clustered, track-rotated aircraft, altitude and ground colors, stale styling, local-font labels, selection, airport markers and presets, monitoring circles, and dashed stored trails with optional altitude colors.

The table provides search, region, altitude, speed, ground status, type and freshness filters, sorting, bounded pages and result counts. The inspector shares selection with the table, map and Overview stream and shows source measurements, missing values, UTC timestamps, follow and copy actions, and six-hour altitude and speed charts. Display toggles persist locally. The interface supports fullscreen, wallboard and mobile inspection. [Usage](../README.md#use-the-workspace)

### Verification

Verified on Windows with Docker Desktop and Chromium on December 7, 2026.

| Check | Result |
| --- | --- |
| Frontend quality | ESLint, Prettier, TypeScript and the Vite production build passed. Vitest passed 16 tests, including longitude-first coordinates, altitude bands, ground styling, separate selected markers, local label layers, finite geodesic boundaries and trail gap handling. |
| Production Compose | The isolated local Nginx image built and reached healthy status on `127.0.0.1:8090`. Database, worker and API health remained ready. |
| Browser regression | Playwright passed 12 tests through production Nginx. Coverage includes ATLAS selection and filters, local basemap fallback, map-click and table selection, stale and missing values, search, ground filters, stored history charts, saved label preferences, loading, empty, unavailable and retry states, navigation, camera controls, fullscreen, wallboard and mobile layouts. |
| Recorded real observations | Inspected the DCA radar using the 172 genuine observations retained from the Phase 4A smoke test, with collection paused. Washington showed 63 observed aircraft, including 38 airborne and 25 ground observations. Aircraft silhouettes, labels, missing-track circles, source attribution and stale styling rendered without browser errors. |
| Provider quota and ATLAS | The isolated request ledger contained two entries before and after browser verification. The API continued serving all 172 retained aircraft positions and three existing ATLAS fixture events. Phase 4B verification made no provider collection requests. |

Run `npm.cmd run lint`, `npm.cmd run format:check`, `npm.cmd test` and `npm.cmd run build` from `frontend`. Run `npm.cmd run test:e2e` with `NEXUS_E2E_URL` pointing to the isolated development or production frontend. The Compose commands and credential setup are in [README](../README.md#run-the-checks).

### Scope and remaining limitations

- Regional traffic history begins with the first collection after Phase 4B.2; earlier regional snapshots are not reconstructed from retained fixes.
- The map and table use a bounded snapshot of at most 1,000 latest matches. Ground, type and freshness filtering and displayed distributions apply to that snapshot. The regional summary identifies its broader regional coverage separately.
- Trails contain at most 1,000 fixes from six hours and break across gaps over twenty minutes. Sparse history produces an insufficient-data chart state.
- The Vite MapLibre chunk-size warning remains. Target-host sustained load and hosted CI remain unverified for Phase 4B.

Phase 4B is ready for review. Phase 4C airport intelligence is implemented below. Changes were verified locally and the production homelab was not deployed to.

## Phase 4B.1 synchronization and motion

Implemented ten-second local cache synchronization with persisted controls, hidden-tab pause, focus and reconnect recovery, and independently paced detail, summary, health and trail queries. Selection, filters and camera state survive updates.

Optional geodesic projections use source observation age, reported speed and track, and confirmed airborne status. The defaults limit airborne estimates to sixty seconds and low or unknown altitude estimates to twenty seconds, with a 5,000-foot threshold. Invalid, ground, stationary, stale and expired observations use confirmed coordinates. Small estimated corrections can reconcile for 500 ms, while large corrections snap. Estimated points remain outside authoritative history and charts.

A single shared scheduler caps source submissions, waits for MapLibre worker completion, skips unchanged geometry, pauses when hidden and cleans up on map disposal. Estimated markers carry an amber halo and EST labels, with optional confirmed-fix markers and extrapolation segments. The inspector labels both coordinate sets, observation age and state. Follow mode preserves zoom and exits on manual camera interaction or missing/stale targets. Reduced-motion preferences disable projection and reconciliation.

### Verification

Verified locally on Windows with Docker Desktop and Chromium on December 7, 2026.

| Check | Result |
| --- | --- |
| Frontend quality | ESLint, Prettier, TypeScript and the production Vite build passed. Vitest passed 43 tests. Coverage includes heading and distance projection, missing and ground telemetry, expiry, low altitude, antimeridian crossing, small and large corrections, removal and reappearance, hidden-tab pause, camera zoom preservation, reduced motion, lifecycle cleanup and bounded trail deduplication. |
| Browser regression | Playwright passed all 14 tests on development and all 14 through isolated production Nginx. Controlled-clock motion tests verified periodic updates, selection persistence, automatic refresh controls, hidden-tab and offline recovery, estimation expiry, following, manual zoom exit and reduced motion. Existing ATLAS, SKYLINE and mobile regression tests passed. |
| Production Compose | The local frontend image built and became healthy on `127.0.0.1:8090`. The API readiness check passed. |
| Provider consumption | The isolated ledger remained at two requests before and after synchronization and motion verification. The cache retained 172 real aircraft observations. Browser tests observed no requests to `api.adsb.lol`. |
| Benchmark isolation | The simulated benchmark lives under `frontend/benchmarks/`, uses a local background style and makes no provider requests. The production output excludes this benchmark page. |
| Visual inspection | Inspected an explicitly labeled motion fixture through Nginx on desktop and a 375-pixel mobile viewport. Estimated and confirmed markers, the amber connector, EST label and inspector coordinate sets rendered without browser errors. Mobile had no horizontal overflow. |

### Measured rendering costs

Ran thirty source updates per density in Headless Chromium 159 on the Windows development host with software WebGL. Desktop used a 1280 × 900 viewport. Mobile emulation used 375 × 812 with pixel ratio two. The fixture enables estimated positions, confirmed-fix markers and extrapolation segments, with aircraft labels, trails and airports disabled. Symbol fade was disabled in the benchmark to measure settling without the default fade duration.

| Simulated aircraft | Desktop JS mean / p95 (ms) | Desktop renderer idle mean / p95 (ms) | Mobile JS mean / p95 (ms) | Mobile renderer idle mean / p95 (ms) |
| --- | --- | --- | --- | --- |
| 100 | 0.30 / 0.90 | 34.93 / 50.00 | 0.23 / 0.50 | 34.86 / 46.00 |
| 500 | 0.64 / 0.80 | 50.56 / 50.70 | 0.57 / 0.80 | 51.68 / 67.20 |
| 1,000 | 0.95 / 1.10 | 69.40 / 83.30 | 1.01 / 1.30 | 74.56 / 91.70 |

JS time includes projection and source submission. Renderer idle time also includes worker and rendering completion. These measurements describe this client and fixture configuration. They do not establish a frame-rate guarantee or physical phone performance.

Reproduce with `npm.cmd run dev` from `frontend`, then open `http://127.0.0.1:5173/benchmarks/skyline.html` on the development server. The page labels its data as simulated and reports results after completion. Run `npm.cmd test` for motion unit tests and `npm.cmd run test:e2e` with the isolated frontend in `NEXUS_E2E_URL` for browser regression.

### Remaining limitations

- The default provider interval is ten minutes. Estimates are useful only during the initial twenty or sixty seconds after an eligible observation, and delayed observations may already be outside those windows when collected.
- Client clock skew can make source observations unavailable or immediately aged. The API does not expose an exact next scheduled collection time.
- Actual animation cadence depends on client rendering cost. Low, Balanced and High are upper bounds of five, fifteen and thirty submissions per second. Target-host API load and physical mobile-device performance remain unverified.
- The existing MapLibre bundle-size warning remains.

Phase 4B.1 is ready for review and an authorized deployment. Verification used the isolated local stack. No production homelab deployment was performed.

## Phase 4B.1 follow-up corrections

Corrected three review findings without changing the API, schema, or stored data.

- Follow is disabled with an explicit reason when the selected aircraft is stale, unavailable, outside the filtered snapshot, or the snapshot is still loading, instead of silently reverting after a click.
- The inspector reports `Not estimated` for estimation duration when no estimate exists.
- Aircraft type, ground status and freshness filters apply to the cached snapshot without re-reading `/api/skyline/geojson` for each change.

### Verification

Verified on Windows against the isolated local stack on December 7, 2026.

| Check | Result |
| --- | --- |
| Frontend quality | Prettier, ESLint, TypeScript and the Vite production build passed. Vitest passed 44 tests, including the backend-request filter boundary. |
| Browser regression | Playwright passed all 16 tests through a Vite development server proxied to the isolated stack, including a successful follow, disabled Follow for snapshot rows marked stale, unavailable snapshots, and the corrected estimation row. |
| Backend | Ruff lint and formatting passed. Pytest passed 49 tests. |

## Phase 4B.2 regional traffic history

Added `nexus.skyline_region_snapshots` through migration `0004_skyline_history`. Each successful regional collection commits one row with the region, commit time, and total, airborne, ground, and unknown ground-status counts in the same transaction as positions and source status. The worker prunes rows outside the configured retention window with detailed fixes. The runtime role receives select, insert, and delete only.

`GET /api/skyline/history` reads the retained series for one region or, without a region, combines the newest snapshot from each enabled region within each configured collection interval. It accepts a 1–168 hour window and returns at most 2,000 points by default, keeping the newest when truncated. Region responses report `bucket_seconds` as null; combined responses report the interval so the chart can state how points are grouped. The interval and truncation contract is exercised through a second API service started at 120 seconds. Responses also report the enabled-region count, and every point reports how many regions contributed, so any interval with partial coverage is identified rather than presented as a traffic drop, including when only one interval exists or source health is unavailable. Disabled regions are excluded, and changing a region's coverage clears its retained counts. The SKYLINE analytics section charts total, airborne, and ground counts. It distinguishes loading, unavailable, no-history, single-snapshot, and plotted states, and labels counts as observed aircraft within receiver coverage.

### Verification

Verified on Windows with Docker Desktop using isolated Compose projects on December 7, 2026: a web-facing stack on `127.0.0.1:8091` for migrations, API, worker and browser checks, and a disposable no-web project for the 120-second interval check. Collection used the recorded adsb.lol fixture and a mock transport; no provider request was made.

| Check | Result |
| --- | --- |
| Migration | A fresh database reached `0004_skyline_history`. `alembic check` reported no drift. The migrator owned the table and `nexus_app` held only select, insert and delete. |
| Upgrade path | Downgrading to `0003_skyline` preserved both stored positions, and readiness returned 503 at the old head. Upgrading restored the table, readiness 200 and a clean schema check. |
| Worker persistence | The fixture collected two regions. Each produced one history row of 2 observed, 1 airborne and 1 ground. An inserted eight-day-old row was removed by retention while both current rows remained. |
| Read API | Single-region history returned its row with a null bucket and one contributing region, combined history returned the collection-interval total of 4 across both regions with a 600-second bucket, two monitored regions, and two contributing regions, and unknown regions or out-of-range windows returned 404 or 422. The route and `TrafficHistory` schema appear in `/api/openapi.json`. |
| History semantics | A disabled region and its stored count were excluded from combined history, two one-second-apart regional snapshots in the same collection interval combined into one point, `limit=10` kept the newest ten timestamp-ordered points and reported truncation, and a coverage change cleared both retained counts and snapshot memberships for the reconfigured regions while a disabled region kept its row for retention. |
| Non-default interval | Started a verification-only API from the same image with `NEXUS_SKYLINE_INTERVAL_SECONDS=120`. `/source` reported a 120-second poll interval; twelve two-minute-apart snapshots formed twelve buckets with `bucket_seconds=120`; `limit=10` returned the newest ten in order with `truncated=true`; `limit=12` returned all twelve without truncation. A region-specific request kept `bucket_seconds=null` and truncated at ten. The default 600-second API grouped the same rows into three buckets. |
| Backend quality | Ruff lint and formatting passed. Pytest passed 52 tests, including snapshot count classification and history filter bounds. |
| Frontend quality | Prettier, ESLint, TypeScript and the Vite production build passed. Vitest passed 44 tests. |
| Browser regression | Playwright passed all 18 tests through the Vite development server and all 18 through the isolated production Nginx, including combined intervals, region-specific snapshots, a single partial-coverage interval while source health was unavailable, and the honest empty state. |

See [SKYLINE API](SKYLINE_API.md) for the response contract and [decisions](DECISIONS.md) for the stored-count rationale.

## Phase 4C SKYLINE airport intelligence

Implemented validated OurAirports reference records and runway geometry for KDCA, KIAD, KBWI, and KATL; batched NOAA Aviation Weather Center METAR and TAF collection with an independent request ledger, persistence, retries and cooldown; conservative weather interpretation and ceiling/category logic; structured forecast groups and timeline; airport list, detail, comparison and favorite views; runway wind components; nearby and historical observed traffic; experimental observed-track runway inference; source freshness; migration `0005_airport_intelligence`; tests; and documentation.

The browser reads only `/api/skyline/airports*` from the local backend. Aircraft collection frequency and adsb.lol quota behavior are unchanged. Reference records are bundled and refreshed explicitly; startup never requires an OurAirports download. [Airport reference](AIRPORT_REFERENCE.md) · [Aviation weather](AVIATION_WEATHER.md) · [Airport analytics](AIRPORT_ANALYTICS.md) · [API](SKYLINE_API.md#airport-intelligence-routes)

### Verification

Verified on Windows with PostgreSQL 18.7/PostGIS 3.7 in a disposable local container, a host FastAPI process on `127.0.0.1:8099`, Vite proxy on loopback, and headless Chromium on December 7, 2026. No production deployment was performed.

| Check | Result |
| --- | --- |
| Backend quality | Ruff lint and formatting passed. Pytest passed **128 tests**, including airport reference normalization, weather normalization, category/ceiling/limitation boundaries, TAF groups, variable-wind components, geodesic traffic SQL and paging filters, inference ambiguity and continuity, request-budget behavior, and provider retry handling. |
| Frontend quality | ESLint, Prettier, TypeScript and the Vite production build passed. Vitest passed **59 tests**, including 15 airport tests for missing values, wind formatting, runway geometry, displaced thresholds, coverage rings, comparison sorting, and fixed external links. |
| Fresh database | A fresh isolated database reached `0005_airport_intelligence`; `alembic check` reported “No new upgrade operations detected.” |
| Existing database upgrade | Downgraded an isolated database to `0004_skyline_history`, inserted one ATLAS earthquake, one aircraft identity and one confirmed position, then upgraded to head. All three pre-existing rows remained with the airport tables added. |
| Least privilege | `nexus_app` had select/insert privileges on new tables, no delete on airports, and no `CREATE` privilege on schema `nexus`. The migrator owned the new tables. |
| Reference records | The bundled dataset (`ourairports-2026-11-26+9cd57b5d5553`, 4 airports/16 runways) was installed and returned by the API with provenance and checksums. |
| Live provider smoke | Exactly **2** requests in this reconciliation: one batched METAR request returned **9 reports for all 4 stations** and one batched TAF request returned **4 forecasts for all 4 stations**. The local ledger recorded one row per product. A separate bounded adsb.lol request returned **112 Washington-area positions**; the shared ledger recorded five total fixture/live requests. The previous Phase 4A smoke returned 8 METAR reports. |
| API behavior | All airport list/detail/weather/history/forecast/runways/traffic/traffic-history/inference/geojson/sources routes returned 200 against stored data. Unknown airports returned 404, invalid radius/window bounds returned 422, and a missing TAF returned 404 without affecting other airports. |
| Browser fixtures | The Playwright airport suite passed all **7** tests: cached conditions and runway components, forecast overlays and local time, traffic selection, sources, favorites persistence, comparison sorting, missing forecast and inference failure states, mobile and 991 px layouts without overflow, radar header and radar-marker access, remembered-airport persistence, no direct provider requests, and radar regression. Full Playwright suite passed **25 tests** through the isolated production Nginx stack. |
| Browser with real stored data | Inspected the live-data airport workspace at 1440 × 900 and 375 × 812. OpenFreeMap rendered the KDCA area with airport markers and runway geometry; all four airports showed VFR conditions and TAF availability; the forecast timeline, runway components, traffic, and sources tabs rendered without page errors or horizontal page overflow. |
| Resource snapshot | On this development host, the PostgreSQL container used 116.2 MiB, the FastAPI process 123.9 MiB, and the Vite dev server 160.4 MiB. Local API response times were 7–47 ms for airports, runways, traffic, traffic history, and inference. These are not HP ENVY measurements. |

### Measured local API timings

| Route | HTTP | Time | Body |
| --- | ---: | ---: | ---: |
| `/api/skyline/airports` | 200 | 11.4 ms | 5,787 B |
| `/api/skyline/airports/KDCA/runways` | 200 | 7.4 ms | 3,561 B |
| `/api/skyline/airports/KDCA/traffic?radius_nm=10&limit=200` | 200 | 14.8 ms | 4,662 B |
| `/api/skyline/airports/KDCA/traffic/history?hours=24&bucket_seconds=3600` | 200 | 45.4 ms | 751 B |
| `/api/skyline/airports/KDCA/runway-inference?hours=6` | 200 | 47.4 ms | 3,111 B |

### Known limitations

- The observed aircraft archive in the verification database contained 114 position rows from controlled fixtures plus bounded provider smoke checks, not sustained regional traffic. Traffic and inference behavior is exercised against controlled fixtures; sustained real-world coverage remains a deployment observation.
- The ten-minute aircraft collection cadence is usually too sparse for directional runway inference. The verified result was **low evidence** with directional inference disabled; insufficient evidence is an expected outcome, not a failed test.
- No barrier, ILS, procedure, magnetic-heading, official traffic, passenger, arrival, or departure data is included. Runway wind components are descriptive only.
- LiveATC links are external references; no audio is embedded, proxied, or recorded, and feed availability is not verified.
- The latest TAF is stored; arbitrary historical forecast comparison is limited to retained rows and the configured 14-day retention.
- No production HP ENVY resource or Tailscale browser verification was performed. The Vite MapLibre chunk-size warning remains.

The complete Phase 4 release reconciliation, requirement matrix, and deployment/rollback gate are in [RELEASE_READINESS.md](RELEASE_READINESS.md). It records what was actually run locally and what remains unverified on the production host.

## Phase 5A STORM weather data foundation

Implemented the STORM backend inside the existing FastAPI application and
ingestion worker: NOAA NWS alerts, grid resolution, station metadata, latest
observations and hourly/daily forecasts; Open-Meteo global model forecasts with
explicit mean-sea-level and surface pressure; radar catalog metadata from NOAA
nowCOAST and the Iowa Environmental Mesonet; and persistence in eleven new
PostGIS tables. The browser reads stored records only. SKYLINE METAR, TAF and
airport data are reused through an optional ICAO link, not re-ingested.

Migration `0006_storm` adds stations, observations, locations, forecast runs
and values, alerts and geometries, raster products and frames, provider health
and a rolling request ledger. Station, observation and forecast writes are
idempotent; a repeated forecast issuance updates `last_confirmed_at` instead of
inserting a duplicate run.

### Verification

Verified on Windows with Docker Desktop in an isolated Compose project
(`nexus-storm-verify`) on December 7, 2026, between 22:53 and 22:58 UTC. The
API was published on `127.0.0.1:8095`; the worker ran with manual collection
enabled and unrelated collectors disabled. No production deployment was
performed.

| Check | Result |
| --- | --- |
| Backend quality | Ruff lint and formatting passed. Pytest passed **221 tests** (the 128-test Phase 4C baseline plus 93 STORM tests) covering provider parsing, unit conversion, malformed and missing fields, coordinate validation, idempotent writes, issuance separation, alert merge and lifecycle, throttling, conditional requests, cache expiry, partial failures and API contracts. |
| Migration | A fresh database reached `0006_storm` with **11** STORM tables. Downgrading to `0005_airport_intelligence` removed all 11; upgrading restored them. `alembic check` reported “No new upgrade operations detected” after registering the STORM models in `migrations/env.py`. |
| Least privilege | `nexus_app` received select/insert/update on reference and health tables, delete where retention needs it (including `storm_alerts`), and no `CREATE` on schema `nexus`. The migrator owned all 11 tables. A live retention delete initially failed with `InsufficientPrivilege`; the grant was corrected and the migration re-applied from `0005`. |
| Live station metadata | **4** NWS stations at **2026-12-07T22:53:24Z**: KATL, KBWI, KDCA and KIAD, with distinct coordinates, timezones and county zones (`GAC063`, `MDC003`, `VAC013`, `VAC059`). |
| Live observations | **4** observations at **2026-12-07T22:55:55Z**, all for **2026-12-07T22:00:00Z**. KATL: 13.0 °C, 66.9 % humidity, 310° at 22.2 km/h, 31.5 km/h gust, 1,017.9 hPa, 16,093 m visibility, few clouds at 945 m. |
| Live alerts | **2** active NWS alerts for the configured `DC,MD,VA,GA` scope at **2026-12-07T22:55:58Z**, with **2** stored polygons. |
| Live forecasts | **8** runs and **316** values. NWS hourly: model `NWS grid LWX 96,72`, issued **2026-12-07T22:37:21Z**, **72** points through **2026-12-10T22:00:00Z**. NWS daily: **7** periods. Open-Meteo: **72** hourly and **7** daily values, `model_echoed: false`, `issued_at: null`. |
| Live radar catalogs | **7** products and **182** frames at **2026-12-07T22:55:43Z**: nowCOAST CONUS, Alaska, Hawaii, Caribbean and Guam mosaics with **180** frames, plus IEM `n0q` and `n0r` with **2** frames. Capabilities and catalog JSON only; no imagery downloaded. |
| Repeated ingestion | A second pass left stations at 4, observations at 4, alerts at 2, products at 7 and frames at 182. Re-collecting `washington-dc` twice kept **8** runs and **316** values: the NWS 304 responses and the identical Open-Meteo payloads advanced `last_confirmed_at` from **22:56:01Z** to **22:57:03Z** while `recorded_at` stayed unchanged. |
| Provider health | **9** provider/product rows, all `fresh`, with `last_invalid_count` 0 and `consecutive_failures` 0. |
| API contracts | All ten routes returned 200 against stored data, the STORM routes appear in `/api/openapi.json`, an inverted bbox and a too-short limit returned 422, and an unknown alert returned 404. |
| Failure vs empty | Forcing a stale `iem` health row produced `state: degraded`, `partial: true`, `provider: iem`, `code: provider_error`, `message: http_503` and provider state `failing`; a successful collection restored `state: ok` with no issues. |
| Local API timings | `status` 89 ms (cold), `providers` 21 ms, `stations` 36 ms, `observations` 6 ms, `locations` 26 ms, `forecast` 34 ms, `alerts` 10 ms, alert detail 26 ms, `radar/frames` 19 ms, `layers` 29 ms. |

### Measured local API timings

| Route | HTTP | Time |
| --- | ---: | ---: |
| `/api/storm/status` | 200 | 89 ms |
| `/api/storm/providers` | 200 | 21 ms |
| `/api/storm/stations?limit=5` | 200 | 36 ms |
| `/api/storm/stations/KATL/observations?limit=3` | 200 | 6 ms |
| `/api/storm/locations` | 200 | 26 ms |
| `/api/storm/forecast?location=washington-dc&limit=5` | 200 | 34 ms |
| `/api/storm/alerts?limit=5` | 200 | 10 ms |
| `/api/storm/alerts/1` | 200 | 26 ms |
| `/api/storm/radar/frames?limit=5` | 200 | 19 ms |
| `/api/storm/layers` | 200 | 29 ms |

### Known limitations

- A forecast cycle collects one saved location, so four default locations are
  refreshed across four cycles rather than in one burst.
- Alert collection covers the configured states only, not the national feed.
- Radar rows are availability metadata. No imagery, tile or mosaic is fetched,
  cached or proxied in Phase 5A.
- Open-Meteo does not report a model run, so `issued_at` stays null and the
  requested model is labelled as such.
- The live smoke used the public providers from a development host. Sustained
  coverage, provider quota behaviour under a full day of polling, and the
  production host remain deployment observations.
- The browser interface for STORM is not part of this phase.

See [STORM data](STORM_DATA.md) and [STORM API](STORM_API.md). Phase 5B builds the
radar workspace on the stored frames, layers, geometries and freshness fields.

## Phase 5B STORM interactive radar

Implemented the `/storm` workspace and the bounded radar tile proxy. The module
reuses the application shell, MapLibre map, basemap, region presets, shared
controls, workspace preferences and navigation. It adds no new application,
queue, dependency or schema migration.

`GET /api/storm/radar/tiles/{provider}/{product}/{z}/{x}/{y}.png?time=…` accepts
only stored provider frames and builds the upstream request itself: nowCOAST WMS
1.3.0 `GetMap` from EPSG:3857 tile bounds (CRS:84, 256×256) and IEM's stored XYZ
template. It allowlists `nowcoast.noaa.gov` and `mesonet.agron.iastate.edu`,
rejects redirects, caps zoom at 10, responses at 2 MiB, concurrency at 8, each
fetch at 6 seconds, and caches 512 tiles for 6 hours in a thread-safe LRU. The
frame lookup uses a short-lived connection so a slow provider cannot hold a
request-pool connection while MapLibre loads a frame.

The frontend lives in `frontend/src/features/storm/`: status bar, layer panel,
map integration, inspector, timeline, store, timeline math and API client. The
map uses two raster sources at `maxzoom: 10` and `raster-fade-duration: 0`; a
hidden source loads the next frame and the visible one is swapped only after its
tiles settle, or kept with a delay notice after six seconds. Frame playback is a
store timer outside React, and only leaf components subscribe to `frameIndex`.

The earlier Phase 5A `radar_frames` statistics were keyed by provider alone, so
`frame_count` and `newest_frame_at` were always zero. They are now keyed by
provider and product, and the live read returned 36 frames for each nowCOAST
layer.

### Verification

Verified on Windows with Docker Desktop in an isolated Compose project
(`nexus-storm-verify`) on December 7, 2026, between 23:00 and 23:35 UTC. The API
was published on `127.0.0.1:8095` and Vite on `127.0.0.1:5174`, proxying to it.
The pre-existing development server on 5173 was not touched. No production
deployment was performed.

| Check | Result |
| --- | --- |
| Backend quality | `ruff check` and `ruff format --check` passed after sorting `migrations/env.py` imports. Pytest passed **231 tests**, including 10 new tile-proxy tests for bounds, WMS construction, IEM templates, upstream allowlisting, LRU eviction and cached-frame reuse. |
| Frontend quality | `tsc --noEmit`, `eslint src`, `prettier --check src e2e` and `npm run build` passed. Vitest passed **73 tests**, 14 of them for frame ordering, gaps, cadence, stale thresholds, coverage, tile templates and the legend. |
| Live catalog | **5** nowCOAST products with **180** frames (36 each) and **2** IEM products at **2026-12-07T23:23:57Z**. The 2-hour CONUS query returned **29** frames. |
| Live proxy | `200 image/png` (1,538 bytes) with `cache-control: public, max-age=86400, immutable` and `x-radar-frame`; an unknown frame returned `404` and zoom 12 returned `422`. |
| Browser end-to-end | Playwright ran against the live stack: **9/9** STORM tests and **8/8** workspace tests passed. STORM covered real tiles and geographic placement, playback, looping, scrub, live return, visibility and opacity with no archive refetch, region changes, coordinate inspection, provider outage, stale radar, playback stop on unmount, mobile sheets, expansion and ATLAS/SKYLINE navigation. |
| Playback measurement | A 6.2-second run requested **89** radar tiles (**244 KB**) for consecutive provider frames. A 24-update burst scrub requested **7** tiles for **1** distinct frame. No radar requests arrived in the 2.5 seconds after navigating to ATLAS, no tile response failed and no console error was logged. |
| Mobile | At 390×844 the document width stayed **390 px**; the layer and inspector actions opened as dialogs and the timeline remained usable. |
| Regression | ATLAS, SKYLINE, airport and existing workspace suites still pass; `/storm` is in module navigation and `navigateToMap` preserves it. |

### Measured radar traffic

| Interaction | Duration | Radar tiles | Bytes | Distinct frames |
| --- | ---: | ---: | ---: | ---: |
| Initial CONUS load | 4.5 s after mount | 32 | 90.5 KB | 1 |
| Playback | 6.2 s | 89 | 244 KB | 6 |
| Rapid scrub | 24 updates | 7 | — | 1 |
| After unmount | 2.5 s | 0 | 0 | 0 |

Mean tile size was 2.9 KB. The CONUS view requests about 15 tiles per frame at
zoom 2.4; no frame is prefetched for other zoom levels.

Screenshots: [CONUS](screenshots/storm-radar-conus.png),
[historical](screenshots/storm-radar-historical.png),
[Washington](screenshots/storm-radar-washington.png),
[mobile](screenshots/storm-radar-mobile.png).

### Known limitations

- The default CONUS mosaic covers roughly 130°–60° W and 20°–55° N. The Alaska,
  Hawaii, Caribbean and Guam mosaics are catalogued but are not exposed as
  presets in this phase, and no radar is invented outside a product footprint.
- nowCOAST provides 36 frames per layer on a fresh install. IEM stores one
  composition per collection, so its two-hour history fills in only while the
  worker runs.
- The tile cache is in-process. Multiple API replicas would cache separately,
  and a restart starts cold.
- The API now joins `collector_egress` for the tile proxy. The proxy's host
  allowlist and redirect refusal are the control; the Docker network itself is
  not host-restricted.
- The workspace was verified against the isolated development stack, not the
  homelab deployment or its remote-access path. Provider coverage, sustained
  animation and the production host remain deployment observations.

See [STORM radar](STORM_RADAR.md), [STORM API](STORM_API.md) and
[STORM data](STORM_DATA.md).

## Phase 5C STORM location intelligence

Implemented location selection by map click, geocoding search, saved location,
station and URL parameters; a measured-versus-modeled inspector; 24/48-hour and
seven-day timelines; seven coordinated observation/forecast charts; a clustered
station layer; saved-location add/rename/reorder/delete and comparison; and the
supporting API and schema changes. The existing radar workspace, playback,
basemap, preferences and navigation remain in place.

`GET /api/storm/geocode` and `GET /api/storm/point` are the only provider calls
made outside the worker. They use Open-Meteo, allowlist hosts, refuse redirects,
validate payloads, cap bytes and time, and cache in process (24-hour geocoding,
10-minute point forecasts) with per-key locks. `/point` attaches the nearest
stored NWS station and bounded history without merging it into model values.
Stored-location summaries, comparisons, nearby stations and history make no
provider calls. Migration `0007_storm_saved_locations` adds `origin`, protects
configured rows from browser mutation, and grants delete for user rows.

The frontend adds `WeatherIcon`, `StormCharts`, `Analysis`, `SavedLocations`,
`useNow`, station clustering and MapPanel station selection. URL parameters
`location`, `station`, and `lat`/`lon`/`name`/`tz` hydrate a selection; mobile
deep links open the relevant sheet. The analysis drawer spans the map and
inspector on desktop and becomes a dialog on narrow screens. Saved locations
persist in PostgreSQL; units and analysis preferences use the existing browser
store.

### Verification

Verified on Windows with Docker Desktop in the isolated `nexus-storm-verify`
project on December 7–8, 2026. The API was published on `127.0.0.1:8095` and
Vite on `127.0.0.1:5174`. No production deployment was performed.

| Check | Result |
| --- | --- |
| Backend quality | `ruff check` and `ruff format --check` passed. Pytest passed **242 tests**, including **11** Phase 5C cases for geocode parsing and caching, timezone validation, point normalization and cache reuse, sun-time exposure and saved-location input validation. |
| Migration | The isolated database reported `0007_storm_saved_locations (head)`. The live API returned four configured locations with `origin: config`; configured rename/delete returned 409, and a browser-created row could be renamed, reordered and deleted. |
| Frontend quality | `tsc --noEmit`, ESLint with zero warnings, Prettier and `vite build` passed. Vitest passed **92 tests**, including 9 chart tests and 10 intel tests. |
| Browser regression | Playwright passed **24/24** tests against the live stack: **7** location-intelligence tests, **9** existing radar tests and **8** workspace tests (47.9 s). The radar suite still covers playback, scrubbing, outages and mobile. |
| International point | Paris resolved through geocoding and `/point` returned `Europe/Paris` / `GMT+1`, **49** hourly and **7** daily values, local sunrise **08:30** and sunset **16:53**, normalized coordinates `48.857, 2.352`, and explicitly no measured station within 100 km. |
| NWS location | Washington summary returned `America/New_York`, **49** hourly and **7** daily values, `KDCA` at **6.55 km**, measured **9 °C** (Clear, 46 % humidity) and modeled **6.8 °C**. Measured and modeled sections remained separate; the daily row included today after the date filter fix. |
| Alerts | A point at **30.53, -81.745** inside the active Duval/Nassau Flood Advisory returned the alert from `/point`; the browser inspector showed `Flood Advisory`, `1 matched`, severity and expiry. The point renderer never infers an alert when no stored geometry intersects. |
| Saved locations | Browser E2E added Boston, renamed it, reordered it, reloaded, confirmed persistence and deleted it. Earlier live checks also confirmed that a browser-added location survives a worker restart, is picked up by manual forecast collection, and does not overwrite configured priorities. |
| Failure isolation | A forced `/api/storm/point` 503 left radar tiles and playback working; the UI reported forecast data unavailable and continued to advance provider frames. |
| Units and time | The first hourly card was compared with the summary payload in °C and again after switching to °F; local clock labels and timezone names came from the location IANA zone. Daily wall-clock sunrise/sunset used provider strings. A raw Open-Meteo comparison exposed local hourly strings being treated as UTC; normalization now subtracts the provider offset for both hourly and daily values. Washington hourly began at **00:00Z** for **7 PM EST**, Paris at **00:00Z** for **1 AM CET**, and daily local midnights stored as **05:00Z** and **23:00Z** respectively. |
| No fabrication | Missing station values render as `—` or “Not reported by this station feed”. A point with no station shows modeled values only and a caveat. Pressure never substitutes station pressure into the mean-sea-level series. |
| Mobile | The live alert and analysis checks rendered at **1440×900**; the analysis dialog was inspected at **390×844**. The dialog, unit switch and close action stayed on-screen, the hourly rail scrolled horizontally, and the document width remained the viewport. |

### Measured local API timings

| Route | HTTP | Time | Body |
| --- | ---: | ---: | ---: |
| `/api/storm/status` | 200 | 9.3 ms | 7,842 B |
| `/api/storm/locations/summaries` | 200 | 28.6 ms | 3,726 B |
| `/api/storm/locations/washington-dc/summary` | 200 | 49.7 ms | 38,465 B |
| `/api/storm/point?…Paris` (cached) | 200 | 7.4 ms | 32,952 B |
| `/api/storm/geocode?q=Paris` (cold) | 200 | 640.5 ms | 977 B |
| `/api/storm/stations?limit=5` | 200 | 9.4 ms | 3,817 B |

At the final status read the archive held 4 stations, 20 observations, 4
locations, 27 forecast runs, 1,099 forecast values, 2 active alerts and 318 radar
frames; all providers reported `ok` with no issues.

Screenshots: [location and hourly](screenshots/storm-location-intelligence.png),
[measured inspector](screenshots/storm-location-inspector.png),
[seven-day](screenshots/storm-seven-day.png),
[charts](screenshots/storm-charts.png),
[saved comparison](screenshots/storm-saved-locations.png),
[live alert](screenshots/storm-alert-inspector.png),
[mobile analysis](screenshots/storm-intel-mobile.png) and
[mobile charts](screenshots/storm-charts-mobile.png).

### Known limitations

- The geocoding and point-forecast caches are process-local and are not charged
  against the worker request ledger. Multiple API replicas cache separately,
  and a restart starts cold; there is no server-side per-client throttle for
  distinct points.
- Measured conditions come only from the configured NWS stations within 100 km.
  International points, including Paris, correctly show modeled values only.
  Stale and incomplete station flags do not turn missing fields into model
  values.
- Active alerts are limited to the configured state scope and stored geometry.
  No intersecting alert is not evidence that no alert exists elsewhere.
- The seven-day outlook depends on what the provider returns; after the local
  day rolls over, fewer future daily rows are available until the next cycle.
- Configured locations are protected from rename/delete but can be reordered by
  the browser. Up to eight configured and 20 browser-added locations exist by
  default; changing the limit requires `NEXUS_STORM_SAVED_LOCATION_LIMIT`.
- The station map layer contains only stored NWS stations. Clusters expand on
  click; there is no national station download or push notification system.
- The Vite MapLibre chunk-size warning remains. The production homelab host and
  sustained provider quota behavior were not exercised in this phase.

Phase 5C is complete and stops here. [STORM API](STORM_API.md),
[STORM data](STORM_DATA.md) and [deployment](DEPLOYMENT.md#configure-storm)
carry the current contracts.

## Phase 5D STORM severe weather intelligence

Implemented official NWS alert intelligence on top of the existing STORM
archive. The adapter now preserves the issuing office, update/cancellation
references, provider source URL and affected-zone references alongside the
official event, headline, description, instructions, severity, urgency,
certainty and lifecycle timestamps. A display-only priority is derived without
changing any official field. Migration `0008_storm_alert_intelligence` adds
alert provenance, content-hash version snapshots, geometry quality/provenance
and a cached official NWS zone table.

Alerts with provider geometry are stored as supplied. Alerts without a direct
polygon resolve `affectedZones` (falling back to UGC identifiers) through
bounded official `/zones/{type}/{id}` requests, cache the boundaries, and store
the union as `zone_derived` or `zone_partial`. Alerts with no usable geometry
remain in the event list and are never given an invented box or circle. The
map layer uses subtle severity fills, stronger warning widths, optional labels,
an expiring outline, white selection outlines and hit testing. Selection,
visibility and zoom-to-alert are shared by the map and console.

The severe weather console adds active/warnings/watches/recent/ended/all views,
event, severity, office, region, status and time filters, headline/area search,
issuance/expiry/priority sorting, saved-location intersections and the official
safety notice. The inspector shows the complete official description and
instructions unchanged, active period, source link, update history, references,
geometry provenance, intersecting saved locations and archived radar context.
No LLM summary or notification engine was added.

### Verification

Verified on Windows with Docker Desktop in the isolated `nexus-storm-verify`
project on December 8, 2026. Vite remained on `127.0.0.1:5174` and the API on
`127.0.0.1:8095`. No production or homelab deployment was performed.

| Check | Result |
| --- | --- |
| Backend quality | `ruff check` and `ruff format --check` passed. Pytest passed **248 tests**, including new zone normalization, invalid geometry, content-hash, priority, geometry-plan, filter and configuration cases. |
| Migration | `alembic current` reported `0008_storm_alert_intelligence (head)` and `alembic check` reported no new upgrade operations. The API restarted against the migrated database and returned the extended alert list, detail and GeoJSON contracts. |
| Frontend quality | `tsc --noEmit`, ESLint with zero warnings, Prettier and `vite build` passed. Vitest passed **97 tests**, including 5 new alert filter/count/geometry tests. |
| Browser regression | Playwright passed **28/28** tests in 1.1 m: **4** new alert-console tests plus the existing **7** location, **9** radar and **8** workspace tests. |
| Live NWS alerts | The active feed returned **2** alerts in scope: Whitfield, GA Flood Warning (Severe, direct `MultiPolygon`) and Duval/Nassau Flood Advisory (Minor, direct `MultiPolygon`). `/alerts/geojson` returned both features with `feed_state: ok`; the detail response included the official description, instructions, office, references, one stored version, radar context, source link and safety notice. |
| Live zones | `https://api.weather.gov/zones/county/GAC313` returned Whitfield county as a 279-vertex Polygon. `normalize_zone` and `_geometry_plan` produced a `zone_derived` plan for an alert with no direct geometry, proving the official-boundary path without storing synthetic alert text. |
| Saved-location intersection | A temporary user location at **34.8, -84.9** inside the live Whitfield warning was created, appeared in `/alerts/73` as a direct-geometry intersection, and was deleted with `204`. No test location remains in the archive. |
| Filtering | `region=GA`, `kind=warning`, `q=flood`, office, lifecycle and sort queries returned matching rows; the extended office filter falls back to the preserved sender name for older rows. |
| Lifecycle | The stored archive contains active, withdrawn and expired states. Cancellation, withdrawal, scheduled and expired transitions are unit-tested; version snapshots and update references are returned in the inspector. |
| Feed failure | Browser tests forced both alert endpoints to `503`; the map displayed “Official alert feed unavailable … not all clear” and the console displayed “There is no all-clear signal.” Radar playback remained available. |
| Zone-derived and overlaps | Zone-derived and partial plans are unit-tested. An overlapping-pair fixture keeps both active areas in the shared map and list. The map uses translucent fills so coincident warning areas remain readable; no animation masks the geometry. |
| Timezone | The console displayed official times in the selected location’s IANA zone (`America/New_York` in the live Washington check) while the footer kept the provider timestamps explicitly UTC. |
| No fabrication | Alert text, instructions, classifications and geometry come from NWS or official zone boundaries. Missing geometry stays absent; zone failures produce `none` or `zone_partial`; empty or failed feeds never render as clear weather. |
| Mobile | The alert console was exercised at **375×812** with the document width remaining 375 px; the selected alert, filters and official text remained usable inside the dialog. |

### Known limitations

- Zone resolution is bounded by `NEXUS_STORM_ZONE_FETCH_LIMIT` (24 by default).
  A collection with more missing zones than the cap can leave later alerts
  `zone_partial` until a later collection caches the remaining boundaries.
- Version history begins when migration 0008 is deployed. Pre-existing alerts
  retain their current stored text but do not gain earlier provider revisions.
  Older rows without an office/source URL use the stored sender name and a
  derived official NWS alert URL where possible.
- The live archive contained direct-geometry Flood alerts during verification,
  not an active overlapping or zone-only event. Those scenarios are covered by
  the official-zone live check and by clearly labelled unit/E2E fixtures.
- Alerts remain limited to `NEXUS_STORM_ALERT_AREAS` and stored geometry. An
  empty alert list is not evidence that no warning exists elsewhere.
- No notification delivery, push subscription or WATCHTOWER integration exists.
  NEXUS is informational and does not replace official emergency channels.
- The Vite MapLibre chunk-size warning remains. The production homelab host and
  sustained NWS quota behavior were not exercised.

Phase 5D is complete and stops here. [STORM API](STORM_API.md),
[STORM data](STORM_DATA.md) and [deployment](DEPLOYMENT.md#configure-storm)
carry the current contracts.

## Phase 5E STORM atmospheric visualization

Implemented a bounded atmospheric visualization framework on top of the
existing STORM workspace. The layer registry publishes eight genuine ECMWF IFS
0.25° forecast products (wind, temperature, MSL pressure, surface pressure,
hourly precipitation, cloud cover, relative humidity and wind gusts) and three
verified GOES-East satellite products (GeoColor, clean infrared Band 13 and
visible Band 2). The model fields are point forecasts sampled on a
viewport-bounded lattice; they are not a downloaded global raster. Satellite
imagery is a provider-rendered NASA GIBS product, proxied by NEXUS.

The backend adds `backend/app/storm/atmosphere.py`, registry and field routes,
a GIBS metadata/tile proxy, bounded caches, request validation and provider
attribution. No database migration or worker schedule was added. The browser
adds an Atmosphere tab, shared layer activation, scalar and vector rendering,
pressure contours, independent satellite selection, unit conversion, point
inspection, time coordination and resource cleanup in the shared MapLibre map.

### Verification

Verified on Windows with Docker Desktop in the isolated `nexus-storm-verify`
project on December 8, 2026. Vite remained on `127.0.0.1:5174` and the API on
`127.0.0.1:8095`. No production or homelab deployment was performed.

| Check | Result |
| --- | --- |
| Backend quality | `ruff check` and `ruff format --check` passed. Pytest passed **257 tests**, including **9** atmosphere tests for the registry, bbox rejection, bounded row-major sampling, explicit model/units, missing values, unit mismatch, cache/stale behavior, GIBS URL/zoom rules and bounded/expiring disk cache pruning. |
| Frontend quality | `tsc --noEmit`, ESLint with zero warnings, Prettier and `vite build` passed. Vitest passed **109 tests**, including **12** atmosphere tests for wind convention/antimeridian handling, interpolation, missing data, unit conversion, time selection, nearest-sample inspection, ranges, contours and activation cleanup. |
| Browser | Playwright passed **51/51** tests: **6** atmosphere tests plus the existing location, radar, alert and workspace suites. The atmosphere cases cover one field request across stacked layers, Fahrenheit legends, contour installation, real GIBS tile bytes, cleanup to an empty map layer set, nearest-sample inspection with timestamp mismatch disclosure, mobile layout and installation of all eleven layers. |
| Registry and field | Live `/atmosphere/layers` returned **11** layers and both provider notices. A CONUS balanced request returned **11×7 = 77** samples, **24** valid forecast times, `ecmwf_ifs025`, **0.25°** source resolution and explicit `issued_at: null`. |
| Satellite | Live metadata returned **24** frames per product. GeoColor latest was `2026-12-08T02:10:00Z`; the local tile route returned a PNG larger than 1 KB with immutable caching and the actual frame time. Requesting the same tile twice left one file in the bounded API disk cache (about 100 KB). |
| Visual layers | The visible browser was inspected with wind and temperature, MSL pressure contours, surface pressure, precipitation, cloud cover, humidity, gusts, GeoColor, clean infrared and visible imagery active. Vectors were genuine sampled directions, scalar images covered the returned lattice, pressure labels appeared on MSL contours, and all three satellite products showed provider imagery. At **03:17 UTC** the visible product was correctly dark over CONUS. |
| Time coordination | The interface showed radar frame time, forecast valid time and satellite observation time separately. Enabling model and satellite layers disclosed their actual minute mismatch instead of presenting them as simultaneous. |
| Point inspection | A map click reported the nearest model sample, its distance, valid time, wind direction and travel bearing, MSL/surface pressure, humidity, precipitation and gusts. Values were not interpolated in the inspector. |
| Cleanup | Disabling every atmospheric layer left `data-atmosphere-layers` empty, removed all scalar, contour, wind and satellite sources, and restored the “No field loaded” state. Radar, alerts and the rest of the workspace stayed mounted. |
| Regression | The three initial full-suite failures were traced to the left panel accessible name changing from “Radar layers” during Atmosphere integration. Restoring the label fixed the existing location and expansion tests; the isolated reruns and the final full suite passed. |

### Known limitations

- Model fields are sampled forecasts, not a continuous high-resolution raster.
  The display lattice is capped at 7×7, 11×11 or 15×15 samples; values between
  samples are interpolated for rendering and the inspector reports the nearest
  original sample. Street-level precision is not implied.
- Open-Meteo does not expose an ECMWF model-run issuance time. The API returns
  `issued_at: null` and calls the selected times forecast valid times. Radar and
  satellite keep their actual observation timestamps.
- No animated wind particles or advected dense field were added. A 0.25°
  sampled lattice cannot support defensible particle motion at this scale, and
  no synthetic dense field was generated.
- Pressure contours are drawn only for mean sea-level pressure. Surface pressure
  follows terrain, so surface isobars would be dominated by elevation; surface
  pressure remains a distinct raster product without contours. No high/low
  markers are generated.
- Satellite availability and latency belong to NASA GIBS/NOAA. The latest image
  is intentionally later than real time, gaps remain unavailable, and visible
  Band 2 is daylight-only. It is labelled as satellite imagery, never radar.
- The atmospheric path is on demand. It does not archive historical model
  fields, continuously ingest global GRIB data or run an atmospheric worker
  schedule. Changing the viewport requires an explicit field refresh.
- The free Open-Meteo endpoint is non-commercial and rate-limited. NEXUS uses
  one bounded multi-coordinate request, a ten-minute cache and a six-hour stale
  fallback; the homelab deployment was not load-tested.
- The Vite MapLibre chunk-size warning remains. No production deployment,
  commit or push was performed.

Phase 5E is complete and stops here. [STORM atmosphere](ATMOSPHERE.md),
[STORM API](STORM_API.md), [STORM data](STORM_DATA.md) and
[deployment](DEPLOYMENT.md#configure-storm) carry the current contracts.

## Phase 5F cross-module weather intelligence

Connected STORM, SKYLINE and the NEXUS Overview through read-only composition of
the stored archives. No provider was added to the browser, no second ADS-B or
weather collector was created, and no database migration was required.

The backend adds `backend/app/storm/contracts.py` and
`backend/app/storm/integration.py`. The former defines the normalized geospatial
event, official-alert lifecycle event, data-source health, saved-location
intersection, historical weather query and timestamped map layer contracts for
future WATCHTOWER and ARCHIVE work. The latter exposes four read-only routes:
aircraft weather context, airport weather context, station-based regional
analytics and a compact Overview summary. All four compose existing STORM,
SKYLINE, airport, METAR and TAF records; none contacts a provider or writes to
the archive.

The STORM workspace adds optional SKYLINE aircraft, trail and airport overlays.
It reuses the existing aircraft snapshot and trail queries and adds no polling
pipeline. Selecting an aircraft or airport opens a weather context panel with
official alert proximity, nearby airport weather, station observations and a
stored surface forecast; each section carries its own time and caveats. The
panel states that surface observations, radar reflectivity and aircraft-altitude
conditions are different, and that map overlap does not establish an encounter,
turbulence, route deviation or avoidance. Aircraft weather context uses the
latest confirmed fix, never the optional estimated-motion render position.

SKYLINE gains opt-in radar, official-alert, satellite and surface-temperature
overlays through the shared MapLibre map. Weather is ordered beneath every
SKYLINE aviation layer, including the lowest estimate-segment layer, so markers,
labels and selected rings remain legible. A timestamp strip reports each active
weather layer's provider or valid time beside aircraft-collection freshness.
Aircraft inspectors include the same weather context and cross-link back to the
STORM panel; airport inspectors add a STORM tab with official METAR/TAF,
alerts, station observations, the general forecast and radar context. Both
directions preserve the aircraft identifier or ICAO in the URL.

The STORM Analysis drawer gains a region tab. It reports station-based
temperature and wind distributions with sample counts, percentiles and
histograms; hourly pressure means; alert counts by event and severity; saved
location comparisons; recent official alert history; region bounds, window,
source notices and caveats. It explicitly states that statistics are not
area-weighted and that regional precipitation coverage is not calculated because
the stored radar catalog has no validated reflectivity-to-rate mapping.

The Overview adds a compact STORM card over the existing map. It shows provider
state, active warning and alert counts, latest radar frame time, saved-location
count, the newest significant official alert and a link to `/storm`. Details are
available in an overlay without reducing the map height. No metric is fabricated
when the endpoint is unavailable.

### Verification

Verified on Windows with Docker Desktop in the isolated `nexus-storm-verify`
project on December 8, 2026. Vite remained on `127.0.0.1:5174` and the API on
`127.0.0.1:8095`. No production or homelab deployment was performed.

| Check | Result |
| --- | --- |
| Backend quality | Pytest passed **265 tests** (8 new integration/contract tests), including percentile, histogram boundary, distribution, count ordering, contract validation and timestamp separation. `ruff check` and `ruff format --check` passed. |
| Frontend quality | `tsc --noEmit`, ESLint with zero warnings, Prettier and `vite build` passed. Vitest passed **112 tests** (3 new registry tests). |
| Browser | Playwright passed **59 tests**: the existing 51 plus 8 cross-module cases covering the Overview card, STORM aviation controls, aircraft and airport deep links in both directions, SKYLINE weather timestamps, a weather-outage aviation regression and the regional analytics tab. The ATLAS suite remained unchanged and passed. |
| Aircraft context | Live `6334db` (N3054T) returned the latest confirmed fix, a stored trail, KIAD/KBWI/KDCA VFR weather, KIAD station conditions, a nearby surface forecast and a radar frame time. The panel labels the altitude limitation and does not infer encounters. |
| Airport context | Live `KDCA` returned official METAR/TAF, nearby alerts, a STORM station and radar frame, with the general forecast explicitly separated from official aviation weather. STORM and SKYLINE links preserve `KDCA`. |
| Analytics | A region around the two active Atlanta flood warnings returned exactly **2** active/intersecting alerts, 2 by event and 2 by severity, matching `/api/storm/alerts/geojson`. A Washington region returned 3 reporting stations, temperature and wind samples, 8 hourly pressure means and 3 saved-location comparisons. |
| Timestamp separation | Overview and panels showed distinct aircraft, radar, alert, satellite and forecast times (for example aircraft `15:18:42Z`, radar `15:25:00Z`, alert `15:33:00Z`, station `15:00:00Z`). No layer time was substituted for another. |
| Graceful degradation | Context and analytics panels render an explicit unavailable state on request failure; aviation selection, radar playback and existing SKYLINE inspectors remain mounted. |
| ATLAS regression | `e2e/atlas.spec.ts` passed both cases without modification. ATLAS assets, routes and map behavior were untouched. |

### Known limitations

- Aircraft weather context uses the latest confirmed position and nearby stored
  records, not a flight track or altitude-resolved weather product. NEXUS does
  not retrieve temperature, wind or turbulence at aircraft altitude.
- Official alert counts depend on stored geometry and the configured collection
  scope. Alerts without usable geometry are excluded from spatial counts and
  reported separately.
- Regional statistics are point-station statistics, not area-weighted fields.
  Coverage depends on the configured station set and the rolling window.
- Forecast summaries exist only for saved locations. They are general surface
  forecasts, not official aviation weather.
- No regional precipitation coverage is calculated. Radar reflectivity is not
  converted to precipitation rate.
- The STORM aircraft overlay reuses the existing SKYLINE snapshot interval; it
  does not poll ADS-B independently and may be stale relative to provider data.
- The Vite MapLibre chunk-size warning remains. No production deployment, commit
  or push was performed.

Phase 5F is complete and stops here. [STORM API](STORM_API.md) documents the
integration routes; [architecture](ARCHITECTURE.md) describes the composition
boundary.

## Phase 5G STORM reconciliation and production hardening

Independently reconciled Phases 5A–5F against live providers, the isolated
PostGIS archive, the API and the browser. Corrected fourteen defects, including
NWS multi-state alert filtering, CAP test-message exclusion, NULL alert
lifecycle predicates, per-product radar frame limits, bounded synchronous
provider fetches and caches, retention defaults, modelled-comparison
classification, Overview coverage metadata and Open-Meteo requested-model
provenance. Exact evidence, the 42-row requirement matrix, security findings,
performance and resource measurements, and deployment/rollback instructions are
in [PHASE_5G_RECONCILIATION.md](PHASE_5G_RECONCILIATION.md).

### Verification

Verified on Windows with Docker Desktop in the isolated `nexus-storm-verify`
project on December 8, 2026. API `127.0.0.1:8095`; Vite `127.0.0.1:5174`; no
production or homelab deployment was performed.

| Check | Result |
| --- | --- |
| Backend quality | Pytest passed **272 tests**; Ruff lint and formatting passed for the backend and repository scripts. |
| Frontend quality | `tsc --noEmit`, ESLint with zero warnings, Prettier and the Vite production build passed. Vitest passed **112 tests**. |
| Browser | Playwright passed **59 tests** in 1.7 m, including CORE, ATLAS, SKYLINE, airport, STORM radar, alerts, atmosphere, location, motion and cross-module integration. |
| Migration | `0008_storm_alert_intelligence (head)`; `alembic check` reported no new upgrade operations. |
| Live providers | 9/9 provider/product rows fresh, `state=ok`, `partial=false`. The upstream NWS feed had 4 features including one Test Message; exactly 3 operational Flood Warnings (GA and VA) are stored active. |
| Station data | Stored KDCA observation matched upstream NWS exactly: 15:00Z, 8.0 °C, 45.75 % humidity, 320° at 14.832 km/h, 1026.414 hPa, clear; correctly marked stale because the provider had no newer observation. |
| Radar | 7 products and 989 frames. `limit=2` returned 14 frames (2 per product) with `truncated=true`; `limit=500` returned 248 complete frames. Live IEM tile: 1,002-byte PNG with provider frame time and immutable cache. |
| Satellite | GeoColor latest 16:00Z and clean IR 16:20Z, 24 frames each. Live GeoColor tile: 161,874-byte PNG with `X-Satellite-Time: 16:00:00Z` and immutable cache. |
| Security | Coordinate/bbox/pagination/timestamp bounds returned 422; unlisted providers and products were rejected; host allowlists, redirect refusal, byte caps and private-network isolation verified. |
| Performance | API medians 2.3–44.5 ms on read routes (atmosphere cold calls up to 686 ms). Browser DOM load 162 ms, FCP 372 ms, 37.3 MB JS heap, 31 API requests / 33.8 KB API bodies, 0 console errors. |
| Resources | API 131.4 MiB/384 MiB, worker 91.68 MiB/256 MiB, database 67.57 MiB/896 MiB at idle; database 21 MB; all application containers non-root, read-only and loopback-published. |

Production configuration follow-up: Compose now forwards the documented STORM
forecast horizon/model, optional `NEXUS_STORM_LOCATIONS`, and all atmospheric
settings. `docker compose config` rendered both defaults and explicit overrides
for those values; the backend suite remained at **272 passed**. This closes a
configuration gap where setting those values in the environment file would not
have reached the API or worker.

### Readiness

Phase 5 core functionality is verified for local/private operation on the
CPU-only architecture. The homelab deployment and remote-access path remain
unverified because no deployment authorization or remote origin was available.
Zone-derived alert geometry is implemented and unit-tested but was not live-
exercised because the audit feed contained only direct polygons. CI browser
smoke still depends on live providers, and the radar per-product limit has live
but no route-level automated regression. These are recorded with minimum
remediation work; no SIGNAL, commit, push, deployment or homelab change was
performed.

## Production environment and release-handoff documentation

Documented the persistent production context, development isolation, the
fourteen-section release handoff and the operator verification procedure on
December 8, 2026. This was documentation and workflow preparation only. No
intelligence feature, dependency, Compose behavior, secret, deployment or
homelab change was made.

| File | Purpose |
| --- | --- |
| `docs/PRODUCTION_ENVIRONMENT.md` | Production target with evidence classes, architectural constraints, topology, ports, retention, provider egress, security boundary and unverified conditions. |
| `docs/DEVELOPMENT_WORKFLOW.md` | Environment isolation, first start, the standard change loop, verification commands, the 2026-12-08 baseline, change rules, production boundary, evidence discipline, secrets and definition of done. |
| `docs/RELEASE_HANDOFF.md` | The fourteen required release sections, guidance, copy-paste template, Phase 5G worked example, checklist and stop rule. |
| `docs/PRODUCTION_VERIFICATION.md` | Operator-run stages V0–V12, acceptance criteria, failure handling, evidence log template, current evidence status and outstanding requirements. |
| `AGENTS.md` | Added a production-context section requiring future sessions to read the four documents and preserve the production boundary. Existing instructions were retained. |
| `README.md` | Added the four documents to the repository guide. |

### Verification

Documentation review against the existing architecture, deployment runbook and
Phase 5G evidence. Relative links and fenced code blocks were checked with a
local script; no code, Compose file or dependency changed, so the test suites
were not rerun.

### Recorded conflicts and limitations

- `PRODUCTION_ENVIRONMENT.md` records that ATLAS has no repository retention
  setting. This conflicts with the documented bounded-database-growth
  constraint and remains an implementation gap, not a documentation defect.
- Production still has no application authentication. The documented boundary
  remains private Tailscale access plus a loopback-only publish.
- `RELEASE_READINESS.md` remains the historical Phase 4 assessment; the current
  verified baseline is Phase 5G (272 backend, 112 frontend, 59 browser tests).
- The production target values are documented or operator-provided. No
  production command, host reading or remote-access check was executed by this
  session.

## Phase 5H production release tooling

Prepared the release manifest, non-sensitive release API/UI, guarded deployment
tooling, sanitized diagnostics, failure-mode tests and operator handoff on
December 8, 2026. This was development work only. No commit, push, image
publication, production deployment or homelab change was made.

### Implemented

- Static `backend/app/release_manifest.json` with version, supported migration,
  upgrade origins, modules, required/recommended environment variable names and
  known limitations. Image builds overlay the Git commit and UTC build date.
- `backend/app/release.py` and `/api/release`, with `Cache-Control: no-store`;
  the existing System status dialog shows release identity and limitations.
- `scripts/release_tool.py` plus `preflight.sh`, `backup.sh`, `deploy.sh`,
  `verify.sh`, `rollback.sh` and `diagnostics.sh`.
- Preflight rejects a dirty tracked checkout, missing protected file, invalid
  Compose rendering, wrong loopback mapping, missing database volume,
  insufficient disk, failed database logins and unsupported migration origins.
- Deploy requires `--yes`, creates a checksummed and `pg_restore -l`-readable
  backup, preserves prior image IDs as `prior-release`, builds with release
  metadata, upgrades the schema, waits for health and verifies live modules.
- Application rollback requires recorded images and uses health checks that do
  not depend on the new release endpoint. Schema rollback additionally requires
  a verified backup and `--confirm-destructive`; no rollback runs automatically.
- Diagnostics emits sanitized text and JSON with release, containers, host,
  database, worker, provider budgets, collection times, errors and backups.

### Verification

Verified locally on Windows with Docker Desktop on December 8, 2026. Production
was not accessed.

| Check | Result |
| --- | --- |
| Backend | Pytest passed **295 tests**, including 18 release-tool cases. |
| Backend quality | Ruff lint and format check passed for 73 backend/script files. |
| Frontend | Vitest passed **114 tests**; ESLint, Prettier, TypeScript and Vite production build passed. |
| Browser | Playwright ran **60 tests**: **58 passed**, including the new release System-status test; 2 STORM tests failed because the shared live backend returned HTTP 503 for `/api/storm/point`, leaving the inspector loading. This is recorded as an environment/provider failure, not production evidence. |
| Docker images | Backend and production web images built. The backend image reported version `0.1.0`, migration `0008_storm_alert_intelligence`, the build commit and `source=image`. |
| Compose | `docker compose --env-file <temporary non-secret file> -f compose.yaml config --quiet` passed. |
| Migration | An isolated `nexus-phase5h-check` database upgraded through all migrations to `0008_storm_alert_intelligence`; `alembic check` reported no new operations. |
| Scripts | `py_compile`, `bash -n` and wrapper `--help` passed. Release tests cover missing configuration, dirty tree, disk, failed migration, unhealthy readiness/worker, failing provider, missing backup, upgrade origins, rollback guards and diagnostic sanitization. |
| Secrets | No tracked `.env`/`.env.production`; only example files are tracked. Pattern scan found no recognized private-key or provider-token pattern. No secret value was read or printed. |

### Readiness

Release tooling and the release manifest are development-verified. The workspace
is uncommitted, so deployment remains blocked until a reviewed commit exists.
Production preflight, backup, deployment, restore, browser access, resource
measurements and a 24–72 hour soak remain unverified. See
[PHASE_5H_RELEASE_READINESS.md](PHASE_5H_RELEASE_READINESS.md) and
[PHASE_5H_OPERATOR_HANDOFF.md](PHASE_5H_OPERATOR_HANDOFF.md).

## Standardized production deployment workflow

Formalized the Phase 5H release tooling into one permanent, module-independent
deployment workflow on December 8, 2026. This was development documentation and
tooling work only. No commit, tag, push, image publication, production
deployment or homelab change was made.

### Implemented

- Replaced the long mixed-purpose runbook with `docs/DEPLOYMENT.md` as the single
  authoritative guide. It separates first install, routine release,
  configuration-changing release, database-migration release, failed-deployment
  recovery, application rollback and database restoration, and includes the full
  development-to-production path: review, checks, commit, tag, push, SSH, fetch,
  detached checkout, checkout verification, environment delta, preflight,
  deploy, verify and diagnostics.
- Added `docs/QUICK_DEPLOY.md` with the minimum routine commands and links to the
  exceptional procedures. The full guide retains the current module
  configuration tables and the historical downgrade/restore commands in
  appendices, so no safety detail was dropped.
- Added `--expect-tag` and `--expect-commit` to `preflight.sh` and `deploy.sh`.
  Preflight now always verifies the full 40-character `HEAD`; a tag that does not
  exist or does not point at `HEAD` fails closed. Deployment metadata records the
  reviewed tag.
- Replaced the hardcoded ATLAS/SKYLINE/airport/STORM verification block with a
  manifest-driven registry. `backend/app/release_manifest.json` declares each
  module's `source_state`, `collection_present` or `provider_states` check;
  `scripts/release_tool.py` validates the registry and iterates it. Adding a
  module no longer requires editing `verify()` control flow, and a new response
  shape needs one handler plus a test.
- Kept the existing safety guarantees: clean tracked and untracked checkout,
  atomic deployment lock, verified checksummed backup before build/migration,
  last-good only after verification, Compose-hash and schema-compatibility
  checks on rollback, guarded retention and sanitized diagnostics.
- Updated `AGENTS.md` so future phases must maintain this workflow, keep the
  manifest synchronized with Alembic, register module verification and document
  configuration changes. Updated `README.md`, `RELEASE_HANDOFF.md`,
  `PRODUCTION_ENVIRONMENT.md`, `PRODUCTION_VERIFICATION.md` and
  `DEVELOPMENT_WORKFLOW.md` to treat `DEPLOYMENT.md` as authoritative; the Phase
  5H handoff is marked as the historical record.

### Verification

Verified locally on Windows with Docker Desktop on December 8, 2026. Production
was not accessed.

| Check | Result |
| --- | --- |
| Backend | Pytest passed **325 tests, 1 skipped**; the skip is the isolated PostgreSQL regression unless `NEXUS_TEST_DATABASE_URL` is set. |
| Release tooling | **37 release-tool cases passed**, including the manifest registry, tag/commit identity gates and a sequence covering initial deployment, a subsequent commit, a repeat of that release, a failed deployment and recovery to the recorded last-good images. |
| Backend quality | Ruff lint and format check passed for **78 backend and script files**. |
| Scripts | `bash -n` passed for every shell wrapper; `release_tool.py preflight --help` passed. |
| Compose | `docker compose -f compose.yaml -f compose.dev.yaml config --quiet` passed with placeholder database passwords; no real environment file was read. |
| Manifest | The manifest declares verification entries for ATLAS, SKYLINE, airport reference and STORM, and its migration still equals the Alembic head. |
| Workspace | `git diff --check` reported no whitespace errors; only existing CRLF advisories were printed. |
| Not run | Frontend suites, image builds and a real Compose deployment sequence were not rerun because this change adds no frontend or runtime dependency; no commit or release tag exists, so the deploy tooling cannot run against a clean checkout as designed. |

### Readiness

The workflow is development-verified at the release-tool and documentation
layer. A real isolated Compose deployment sequence was not executed: the tooling
requires a committed checkout and an existing database, and the workspace
remains uncommitted. Production preflight, deploy, rollback, restore, provider
freshness, Tailscale access, resource readings and a 24–72 hour soak remain
outstanding. The operator should follow
[DEPLOYMENT.md](DEPLOYMENT.md) and record evidence in
[PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md).

## Production hotfix — archive streaming in release tooling

Corrected the release tooling on December 9, 2026 after the production
`deploy.sh` failed in `create_backup()` with the database at schema
`0002_earthquakes`. Production was not accessed, and no production
configuration or deployment safeguard was changed.

### Corrected

- `Tool.run()` accepted only `input=`, which `subprocess.run` requires to be
  `str` or `bytes`. Passing an open binary archive raised
  `TypeError: memoryview: a bytes-like object is required, not
  '_io.BufferedReader'` before any image build or migration.
- Added a `stdin` parameter to `Tool.run()` and forwarded it to
  `subprocess.run(stdin=...)`, so `pg_restore -l` reads the archive through the
  file descriptor. The archive is never loaded into memory.
- `create_backup()` and `_verify_backup()` now pass the archive with `stdin=`.
  Backup verification, the SHA-256 sidecar, `0600` permissions, failure cleanup,
  metadata and the deployment lock are unchanged.
- `scripts/rehearse_restore.py` accepts the same `stdin` form for callers that
  stream an archive. Its normal text capture is unchanged.
- Audited every `subprocess` call in the release tooling and restore rehearsal.
  No other call passes a file handle; the restore rehearsal uses `docker cp`.
- The isolated upgrade rehearsal then found a second defect on the same path:
  `_tag_previous_images()` built `nexus-intelligence-backend:0.1.0:prior-release`,
  which Docker rejects as an invalid reference. The preservation tag now uses the
  repository name, `nexus-intelligence-backend:prior-release`, and the test
  asserts the exact tag target.
- The restore rehearsal now counts only tables that the archived revision has,
  so a pre-upgrade backup restores cleanly instead of failing on tables added by
  later migrations.

### Verification

Verified locally on Windows with Docker Desktop on December 9, 2026. Production
was not accessed.

| Check | Result |
| --- | --- |
| Release tooling | **55 cases passed** across the release-tool, restore-rehearsal, environment and manifest test files. |
| Real subprocess regression | New tests run `subprocess.run` directly: a 1 MiB binary file streamed through `stdin`, text `input=`, captured stdout, a non-zero exit with sanitized stderr, and a timeout. |
| Backup path | `create_backup()` and `_verify_backup()` stream a real archive into a real `pg_restore`-shaped child process through `stdin`. |
| Backend quality | Ruff lint and format check passed for the changed files. |

### Isolated deployment rehearsal

Run on Windows with Docker Desktop on December 9, 2026 in a disposable Compose
project `nexus-hotfix`, with a generated environment file outside the checkout,
volume `nexus-hotfix_postgres` and loopback port 18091. Production was not
accessed and no production value was used.

| Check | Result |
| --- | --- |
| Starting schema | A fresh volume was upgraded to `0002_earthquakes`, the production schema. |
| Preflight | Every check passed and printed `Upgrade path: 0002_earthquakes -> 0008_storm_alert_intelligence`. |
| Backup | `create_backup()` wrote a 13,702-byte archive, its SHA-256 sidecar and metadata. `pg_restore -l` read the archive through `stdin`; the `memoryview` failure did not recur. |
| Archive integrity | `sha256sum -c` reported OK for the sidecar. |
| Build and migration | Both images built with the reviewed commit and Alembic upgraded the database to `0008_storm_alert_intelligence`. |
| Startup and verification | `up -d --wait` succeeded. `verify()` reported `deployment: verified` with matching backend and web image revisions, healthy infrastructure and `live_data: fresh`: ATLAS, SKYLINE, 2 airports and four STORM providers. |
| Release endpoint | `/api/release` reported version `0.1.0`, migration `0008_storm_alert_intelligence`, `source: image` and the commit under test. |
| Prior images | `nexus-intelligence-backend:prior-release` and `nexus-intelligence-web:prior-release` were created from the pre-build images. |
| Restore rehearsal | The pre-upgrade archive restored into a disposable PostGIS container at `0002_earthquakes`. A post-upgrade archive restored at `0008_storm_alert_intelligence` with `worker_runs=3`, `airports=2`, `earthquakes=216`, `storm_stations=2` and `storm_raster_frames=182`. |

## Production hotfix — Linux checkout permissions and deployment resilience

Corrected the release on December 9, 2026 after production deployment of
`release-2026-12-08.4` failed during migration with the database at
`0002_earthquakes`. The production checkout was cloned under `umask 077`, so
application files were mode 0600 and source directories mode 0700. The backend
image copied those modes and ran as UID 10001, which could not read
`/app/alembic.ini` or `/app/app/__init__.py`; the web image copied `nginx.conf`
as mode 0600 while Nginx runs as UID 101. Production was not accessed and no
production configuration, database, volume or safeguard was changed.

### Corrected

- The backend Dockerfile normalizes `/app/app`, `/app/migrations`,
  `/app/alembic.ini` and `/app/.venv` with `chmod a+rX`/`a+r` before
  `USER 10001:10001`, and proves the three critical paths are readable during
  the build. Root ownership, the non-root runtime user and the read-only root
  filesystem are unchanged.
- The web Dockerfile copies `nginx.conf` with `--chmod=0644` and the compiled
  assets with `--chmod=0755`, then normalizes the configuration and the asset
  tree as root before restoring `USER 101:101`. Nginx never runs as root.
- Deployment now prints a named stage before every major operation:
  `preflight`, `database backup`, `preserve previous images`, `image build`,
  `database migration`, `startup` and `verification`.
- Build, migration and startup output is streamed to the operator and written
  line by line to `deploy-<stamp>.log` (mode 0600) in the protected backup
  directory. Every line is sanitized before storage.
- A failure names the stage and the real operation, for example `database
  migration failed: command failed (1): docker compose run --rm --no-deps
  migrate alembic upgrade head`, instead of only `docker compose
  --project-name`.
- `deploy-<stamp>.json` now records every stage with its status, start, finish
  and duration, plus `failed_stage` when an attempt stops.
- Recovery images are tagged from the image ID of the running container, not
  from the mutable `0.1.0` tag. If a build moved the tag and then failed, the
  container still proves which image is known-working.
- A retry never moves an existing `prior-release` image to a newer, unverified
  image. The deployment record keeps the preserved IDs and the observed
  running, tagged and recovery images.
- Preflight reports a replaced image tag while the old container still runs,
  and keeps every database login and schema compatibility check enabled. The
  check is read-only.
- `docs/DEPLOYMENT.md` and `docs/QUICK_DEPLOY.md` explain restrictive checkout
  permissions, the one readable database role bootstrap file on a new volume,
  the stage log, and failed-deployment recovery when image tags were replaced.
- `scripts/rehearse_linux_deploy.sh` repeats the Linux checkout, image build,
  runtime-user, upgrade and restore rehearsal without production names.

### Verification

Verified locally with Docker Desktop 29.1.3 using Linux containers on
December 9, 2026. Production was not accessed.

| Check | Result |
| --- | --- |
| Backend suite | **340 passed, 1 skipped, 2 warnings**. The skip is the isolated PostgreSQL regression unless `NEXUS_TEST_DATABASE_URL` is set. |
| Release tooling | **61 cases passed** across the release-tool, restore-rehearsal, environment and manifest files. New cases cover a failed deployment after the build moved the tags, a retry that must not move an existing recovery image, preflight reporting, real streamed output and log redaction. |
| Backend quality | Ruff lint and format check passed for **79 backend and script files**. |
| Frontend | The production image built from the restrictive checkout. The image was not run through the browser suite in this hotfix. |

### Real Linux rehearsal

The rehearsal ran in a disposable `docker:29-cli` container with the Docker
socket, a Linux volume and a real checkout cloned under `umask 077`. The
disposable Compose project was `nexus-5h-linux`, the volume
`nexus-5h-linux_postgres` and the loopback port 18091. No production name,
volume, port or environment value was used.

| Check | Result |
| --- | --- |
| Restrictive checkout | Every file was mode 0600 and every directory mode 0700. `backend/Dockerfile` and `backend/alembic.ini` were 0600; `scripts/deploy.sh` was 0700. |
| Images | The backend and web production Dockerfiles built from that checkout. The web build initially failed because the base image's `USER nginx` applied to the normalization step; an explicit temporary `USER root` before the modes step and `USER 101:101` after it corrected the build. |
| Python as UID 10001 | `import app.api, app.worker` passed. `alembic.ini` reported `script_location=/app/migrations`. The migration directory exposed 8 revisions. `uvicorn` 0.55.0 was importable. All runs used a read-only root filesystem, `/tmp` tmpfs, `--cap-drop ALL` and `no-new-privileges`. |
| Nginx as UID 101 | `nginx -t` passed. `default.conf` and `index.html` were readable. The server returned `index.html` and `assets/Airports-Dtlv3Wmv.js` at `127.0.0.1:18091`. |
| Starting schema | A disposable PostgreSQL/PostGIS volume was upgraded to `0002_earthquakes`, the production schema, and `nexus.worker_runs` was seeded with 2 rows. |
| Preflight | Every check passed against the restrictive checkout. |
| Deployment | All 7 stages passed: preflight 3.148 s, database backup 5.349 s, preserve previous images 0.394 s, image build 2.893 s, database migration 2.363 s, startup 25.250 s and verification 2.172 s. |
| Backup | `create_backup()` wrote a 13,754-byte archive, a SHA-256 sidecar and metadata. `pg_restore -l` read the archive through `stdin`. |
| Streamed log | `deploy-20261209T010457Z.log` is mode 0600, 12,756 bytes and contains seven stage markers plus BuildKit and Alembic lines. |
| Recovery images | The first deployment tagged `prior-release` from the ID of the running web container and from the current backend image. The second deployment kept both existing recovery images. |
| Verification | `deployment: verified`, version `0.1.0`, both image revisions equal to `36ad5543355852afcff69abcee54a2491a7b9521`, migration `0008_storm_alert_intelligence`, `live_data: fresh`. ATLAS and SKYLINE were fresh, 4 airports were present and all four STORM providers were fresh. |
| Security | `api` and `worker` ran as `10001:10001`; `web` ran as `101:101`. All three had `read_only=true`, `cap_drop=[ALL]` and `security_opt=[no-new-privileges:true]`. `compose config --quiet` passed. |
| Repeat deployment | A second deployment at `0008_storm_alert_intelligence` passed every stage in 2.671–26.295 s and kept the original recovery images. |
| Post-upgrade backup | 165,950 bytes with a verified SHA-256 sidecar. |
| Restore rehearsal at 0002 | Restored the pre-upgrade archive: `worker_runs=2`, `earthquakes=0`. |
| Restore rehearsal at 0008 | Restored the post-upgrade archive: `worker_runs=3`, `airports=4`, `earthquakes=232`, `storm_stations=4`, `storm_alerts=1`, `storm_raster_frames=182`. |

The rehearsal ran from a snapshot of the reviewed tree. The release commit
contains the same application, image and script files plus this evidence
section and the documentation changes above.

### Outstanding production checks

The production host was not accessed. The operator must run the deployment
from [QUICK_DEPLOY.md](QUICK_DEPLOY.md) at `release-2026-12-08.5`, confirm the
migration from `0002_earthquakes` to `0008_storm_alert_intelligence`, the
streamed stage output, the deployment log, the preserved recovery images and
the acceptance checks in
[PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md).
