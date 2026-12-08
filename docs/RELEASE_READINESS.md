# Phase 4 release readiness

**Status:** conditional go for an authorized incremental deployment. The release candidate was verified locally; the production installation at `/opt/homelab/nexus-intelligence` was not accessed, changed, or deployed. Production credentials, the 8443 listener, and the existing database volume therefore remain unverified on the target host.

**Assessment date:** 2026-12-07
**Scope:** Phase 4A aircraft infrastructure, Phase 4B radar, Phase 4B.1 synchronization/motion, Phase 4B.2 regional history, and Phase 4C airport intelligence. No new intelligence modules were added.

**Candidate revision:** uncommitted working tree. The release must be cut from a reviewed commit or tag before deployment; the runbook refuses a dirty tracked checkout and records `git rev-parse HEAD`. This report does not claim a reproducible repository revision yet.

## What was verified

The release candidate was exercised through a disposable, production-shaped Compose project named `nexus-release-check` on loopback port `18090`. It used the same Compose file, security settings, pinned images, migration job, Nginx image, and container command as the production stack. The existing `nexus-intelligence` project and port `8090` were not touched.

| Gate | Actual result |
| --- | --- |
| Backend unit tests | **128 passed** with `uv run --locked --directory backend pytest -q` |
| Backend lint/format | Ruff check passed; Ruff format check passed for 42 files |
| Frontend unit tests | **59 passed** with `npm test -- --run` |
| Frontend lint/format | ESLint passed; Prettier check passed |
| Frontend production build | `tsc --noEmit && vite build` passed |
| Browser suite | **25 passed** through the isolated production Nginx stack at `http://127.0.0.1:18090` |
| Fresh migration | Isolated database reached `0005_airport_intelligence`; `alembic check` reported no new operations |
| Migration round trip | Downgraded `0005 -> 0004`, then upgraded to `0005`; the PostgreSQL system identifier stayed `7716668939760173099`; 114 aircraft identities, 114 positions, 112 latest memberships, and 5 request-ledger rows survived |
| Restore rehearsal | A `pg_dump -Fc` archive of the isolated stack was listed with `pg_restore -l`, restored into a disposable `nexus_restore_check` database, and read back as `0005_airport_intelligence`, 114 aircraft, 114 positions, and 9 METAR rows; the disposable database was then dropped |
| Runtime grants | `nexus_app` could not create in schema `nexus`, update `alembic_version`, update aircraft positions, or update the request ledger; the migrator owned the new tables |
| Existing credential login | The isolated stack accepted both `nexus_app` and `nexus_migrator` logins through `psql -h 127.0.0.1` using the passwords from its protected environment; no values were printed |
| Credential preflight | The read-only script accepted a valid 24-plus-character set and rejected a short password, missing roles, and CRLF line endings without printing secret values |
| SKYLINE fixture | Recorded adsb.lol fixture passed worker exclusion, schedules, quota persistence, retries, shared 429 cooldown, stale snapshots, retention, deduplication, geographic filters, bounded reads, interval grouping, and coverage resets |
| 120-second interval | 12 snapshots formed 12 two-minute buckets; `limit=10` kept the newest ten and reported truncation; default 600-second API grouped the same rows into three buckets |
| Live AWC smoke | Exactly **2** requests returned **9 METAR observations** and **4 TAF forecasts** for all four configured airports; units, UTC times, ceilings, categories, and runway wind components were checked against the API |
| Live adsb.lol smoke | Exactly **1** request returned **112** Washington-area positions; the shared ledger then contained 5 rows (four fixture requests plus the live request) |
| Weather quota restart | With the persisted weather ledger at 2 requests, a forced budget of 1 blocked METAR collection before HTTP; after restarting the worker, the same forced collection was blocked again and the ledger stayed at 2 |
| Reference data | Bundled OurAirports `ourairports-2026-11-26+9cd57b5d5553` installed 4 airports and 16 runways with provenance; KDCA returned 3 runways |
| Browser, live data | 1440 × 900 Radar and airport views rendered with no page errors in the settled snapshot and no direct AWC/adsb.lol browser requests; transient connection-refused requests during container restarts are not counted. Desktop and 375 × 812 layouts had no page-level horizontal overflow |
| Browser, accessibility/routes | Radar header Airports link, radar airport-marker navigation, direct airport URLs, comparison, favorites, forecast, runway, traffic, and sources views passed browser checks |
| Container security | API and worker run as UID 10001 with read-only roots, `cap_drop: ALL`, and `no-new-privileges`; web runs as UID 101 with the same controls; Nginx emitted CSP, `nosniff`, and referrer headers |
| Network/port contract | The production Compose mapping is `127.0.0.1:8090`; the isolated verification override remapped web to `127.0.0.1:18090`, while API, worker, and database remained unpublished |

## Requirement matrix

| Requirement | Result | Evidence/limits |
| --- | --- | --- |
| Provider licensing and attribution | Pass | OurAirports public domain, NOAA AWC attribution, adsb.lol ODbL notice in API and UI; see `DATA_SOURCES.md` |
| API quota enforcement across restarts | Pass | Shared PostgreSQL ledgers; fixture restart, live one-request smoke, and weather budget rejection before and after worker restart |
| Backoff and outage handling | Pass | Bounded retries, jitter/Retry-After, persisted cooldown; fixture 429/503 tests and unit tests |
| Database migration safety | Pass locally | Fresh and round-trip migration; additive tables/index; production still requires backup |
| Existing database role permissions | Pass locally | `check_database.py` plus migration grant inspection; production role names and ownership not inspected |
| Existing credentials and volume compatibility | Pass locally | Isolated `nexus_app`/`nexus_migrator` logins and named-volume reuse; production `.env` and volume were not inspected |
| No database reinitialization | Pass locally | Volume identity was reused through the migration round trip; the runbook forbids `down -v` and volume removal. Production execution remains unverified |
| Historical observation retention | Partial | SKYLINE fixture removed an 8-day-old fix while retaining current rows; weather retention is configured at 30/14 days but has no checked-in DB prune test |
| Aircraft observation deduplication | Pass | Same identifier/time key across overlapping regions; 114 positions and 112 latest memberships in the round-trip check |
| Measurement units and timestamp accuracy | Pass | AWC normalization/API assertions for UTC, metric conversions, ceilings, and wind components |
| Map marker placement and rotation | Pass for tested paths | Dynamic reference coordinates replace the static radar layer on the airport workspace; longitude/latitude order, runway endpoints, track rotation unit contract, and live browser inspection |
| Aircraft trail accuracy | Pass for tested paths | Confirmed archive only, monotonic timestamps, 20-minute gap break, antimeridian split, bounded 1,000 points |
| Airport reference data | Pass | 4 airports/16 runways, geometry and true headings, provenance/checksums, no invented values |
| METAR and TAF decoding | Pass | Recorded fixtures plus live 9 METAR/4 TAF smoke; corrections, variable winds, TAF groups, and missing values covered |
| Regional traffic statistics | Pass for fixtures | Retained per-region counts, combined intervals, partial coverage, empty buckets, and disabled-region exclusion |
| Mobile responsiveness | Pass for tested viewports | 375 × 812 no page overflow; airport cards/map/inspector usable; 991 px regression test |
| Map rendering performance | Partial | Earlier 1,000-aircraft benchmark: desktop JS 0.95 ms mean/1.10 ms p95, mobile 1.01/1.30 ms; renderer idle 69.40/83 ms desktop and 74.56/91.7 ms mobile. No Phase 4C benchmark on the target host |
| Existing ATLAS functionality | Pass | Full browser suite includes ATLAS selection, filters, map fallback, and navigation; no live ATLAS archive was used in this pass |
| Container security | Pass | Non-root users, read-only roots, minimal capabilities, no host database/API ports, Nginx headers |
| Production Docker Compose compatibility | Pass locally | Production-shaped build and healthy stack; `/opt` installation and Tailscale 8443 remain unverified |

## P2 and P3 issues

### P2

1. **No production-host evidence.** The `/opt/homelab/nexus-intelligence` checkout, production `.env`, named volume identity, host port, and Tailscale Serve listener were not available from the development host. The runbook is exact, but an authorized operator must run its preflight and verification on the server.
2. **Modern browser bundle size.** The lazy MapLibre chunk is about 1.10 MB minified (302 kB gzip) and Vite emits its chunk-size warning. Initial airport code is split into an ~59 kB chunk. The 1,000-aircraft benchmark is a 4B.1 measurement, not a replacement for a 4C target-host benchmark.
3. **Unknown airport deep links remain a dead end.** A URL such as `/skyline/airports/ZZZZ` requests detail data and shows an unavailable state rather than returning to the list. This is a usability gap, not a data-integrity issue.
4. **Comparison status is not shown as a column.** `comparisonRow` carries `providerState`, but the table does not display it; source health is available in the Sources tab.
5. **Weather retention lacks a repository DB test.** The prune path is configured and exercised indirectly, but no checked-in integration script inserts an expired METAR/TAF and asserts deletion.
6. **The migration builds a GiST expression index online.** On a very large existing SKYLINE archive this can take a write-blocking table lock. The default seven-day archive and target host are small, but schedule a maintenance window and take a backup.
7. **Production credentials and the named volume remain uninspected.** The new read-only preflight rejects missing, duplicate, CRLF, and under-24-character passwords without printing values. The authoritative runbook also proves `nexus_app` and `nexus_migrator` logins before building. Both checks were rehearsed on the isolated stack, not against the production `.env`.
8. **The release candidate is uncommitted.** The deployment must first create and review an immutable commit or tag; the runbook intentionally does not invent a revision.

### P3

1. `backend/app/aviation/api.py` and `frontend/src/features/skyline/airportData.ts` are large mixed-concern modules.
2. Airport selection state mutation is duplicated in the two branches of `frontend/src/features/map/MapPanel.tsx`.
3. LiveATC is an external link only; feed availability and audio are not verified.
4. The ten-minute aircraft cadence is usually too sparse for directional runway inference; low/insufficient evidence is expected.
5. The archive contains receiver observations, not official airport movements, arrivals, or departures.
6. The newest-fix truncation boundary for runway inference was inspected and corrected but not exercised with a fixture above 2,000 fixes.

## Deployment and rollback

Use [DEPLOYMENT.md](DEPLOYMENT.md#production-upgrade-at-opthomelabnexus-intelligence) for the exact `/opt/homelab/nexus-intelligence` upgrade, backup, image-preservation, verification, downgrade, and restore commands. The procedure preserves the existing `.env` (or the existing `.env.production` if that is the installation's current protected file), project identity `nexus-intelligence`, named PostgreSQL volume, `127.0.0.1:8090`, and the existing Tailscale HTTPS listener on `8443`. It never requires database reinitialization and never uses `docker compose down -v`.

## Remaining decision

Local release verification is green. The release is conditional because production access, the existing environment/volume, and the 8443 listener were not inspected. An authorized deployment should stop if the password preflight, `config --quiet`, project identity check, port check, backup, or migration gate fails.
