# Phase 5H.1 — release safety and corrective reconciliation

**Audit date:** 2026-12-08
**Scope:** Phase 5G/5H STORM, release manifest, deployment wrappers,
`scripts/release_tool.py`, backups/restoration, provider request paths,
production preflight, diagnostics and operator handoff.
**Verdict:** **development-verified deployment candidate; not production
verified.** The reviewed tree must be committed before the release tool will
preflight it. No production host, volume, secret, Tailscale listener or live
production provider was accessed. No commit, push or deployment was made.

This report contains only local development evidence. The live smoke suite used
an isolated local Compose stack and public providers; it is not evidence about
the HP ENVY homelab.

## 1. Defects investigated

### STORM browser failures

The reported failures were on `storm-intel.spec.ts` and the radar coordinate
inspection path, with `/api/storm/point` returning HTTP 503. Investigation found
two separate facts:

1. The provider was genuinely unavailable on those runs. That is an external
   availability failure, not something a test timeout can honestly fix.
2. The frontend error path was also insufficient:
   - a failed refresh discarded the last useful forecast instead of keeping it
     visible with a stale marker;
   - errors were rendered as a generic failure without distinguishing 429,
     provider unavailability, malformed data or a timeout;
   - there was no explicit bounded retry control;
   - a response whose headers arrived but whose JSON body stalled had no
     remaining timeout, because the request timer was cleared after headers.

The request lifecycle now has a 15-second AbortController timeout covering the
body read, status-aware errors, one automatic retry only for network/timeout/5xx
(not for 429), stale-data retention and an explicit operator retry.

### Test-suite separation

The existing Playwright suite mixed provider-dependent checks with behavior that
can be made deterministic. That made a required regression suite depend on
public provider uptime, live warning existence and model timestamps. There was
also no PostgreSQL-backed per-product radar frame-limit test.

### Rollback and release identity

Inspection of the implementation, not just the markdown, identified these
failure modes:

- selecting the newest deployment metadata could select a failed attempt;
- schema compatibility was derived from the schema *before* a release, not the
  release's own target schema;
- a plain `docker compose up` could start the one-shot `migrate` service after a
  deliberate downgrade and re-upgrade the database;
- rollback did not bind the recorded images to the Compose configuration;
- backup retention could delete the archive referenced as the latest/last-good
  backup;
- image revision labels were not checked for both backend and frontend;
- a failed backup could leave an archive that looked usable;
- deployment and verification conflated container health with fresh provider
  data.

### Provider protection, diagnostics and activation

Browser-triggered geocoding, point forecasts, atmosphere fields, radar tiles and
satellite tiles could each create independent bursts. Process-local guards,
deduplication and bounded caches were added without Redis or another service.
Documentation implied a development session could read production paths; it
cannot. Preflight did not require every collector activation flag explicitly, so
a copied example environment could silently leave SKYLINE or a STORM collector
disabled.

## 2. Confirmed defects versus potential risks

### Confirmed defects corrected

| Defect | Evidence |
| --- | --- |
| Provider 503 produced a generic error and no stale retention | Deterministic browser test and code path |
| A stalled response body could remain pending after headers | `read()` timer was cleared in the `fetch()` `finally`; moved to cover parsing |
| No differentiated 429/timeout/malformed states | Deterministic tests for each |
| Required and live browser tests were one suite | Two configs and scripts now separate them |
| No PostgreSQL per-product radar limit test | New `test_storm_postgres.py` passes against isolated PostGIS |
| Failed deployment could be selected for rollback | `last-good.json` is written only after verification; `_latest_metadata` never accepts a failed record |
| Rollback compared against the wrong schema | Compatibility now uses the known-good release's `target_migration`; a newer database fails closed |
| Deliberate downgrade could be re-upgraded | Rollback starts only `api worker web` with `--no-deps`, never `migrate` |
| Missing/different Compose file was not checked | `compose_sha256` is recorded and rollback fails closed without a match; override is explicit |
| Retention could remove a referenced backup | Retention refuses to delete the last-good/latest archive |
| Backup could be valid-looking after failed validation | Archive is hidden as `.partial`, checked with `pg_restore -l`, then atomically renamed with checksum and metadata; failure removes all artifacts |
| Both image revisions were not enforced | `verify` checks backend and web OCI revision labels against the commit |
| Healthy infrastructure implied fresh data | `deployment`/`infrastructure` and `live_data` are separate; pending/degraded/unavailable states are explicit |
| Activation flags could be absent and silently default | `--require-activation` requires explicit flags and targets, and deploy always uses it |
| Diagnostics docs assumed filesystem access | Handoff now documents SSH/SCP transfer and best-effort sanitization |

### Potential/remaining risks

- A production provider outage can still make live data stale or unavailable.
  This is correctly reported as a live state, not a deployment failure.
- Process-local provider guards are per API process, not a cluster-wide quota.
  The existing PostgreSQL collector ledger remains the shared budget authority.
- Docker image garbage collection could remove a retained prior image. Rollback
  retains image IDs in metadata, but the operator must not prune images needed
  for the known-good release.
- A Compose change intentionally made after a release requires the explicit
  `--allow-compose-change` decision; the tool cannot prove semantic compatibility
  of arbitrary changes.
- Restore was rehearsed locally, not against a production-sized archive.
- No 24–72 hour soak, host memory/disk observation or production provider-budget
  observation was possible.

## 3. Files modified

**STORM/frontend**

- `frontend/src/features/storm/api.ts` — timeout, error classification,
  retry policy, exported reader.
- `frontend/src/features/storm/Storm.tsx` — stale/error/retry state.
- `frontend/src/features/storm/Inspector.tsx` — explicit unavailable/stale
  banners and retry/refresh controls.
- `frontend/src/features/storm/Analysis.tsx` — stale/error/retry presentation.
- `frontend/src/features/storm/api.test.ts` — timeout/503/malformed tests.
- `frontend/e2e/deterministic/storm-resilience.spec.ts` — required deterministic
  browser suite.
- `frontend/playwright.deterministic.config.ts`,
  `frontend/playwright.live.config.ts`, `frontend/package.json` — suite split.
- `frontend/e2e/storm-intel.spec.ts` — assertion updated to the explicit
  unavailable message; no timeout increase or assertion suppression.

**Provider protection/backend**

- `backend/app/storm/protection.py` — process-local concurrency, rate, budget
  and cooldown guards.
- `backend/app/storm/intel.py`, `tiles.py`, `atmosphere.py`, `api.py` — guard
  wiring, 429 classification and bounded retry behavior.
- `backend/tests/test_storm_protection.py` — guard tests.
- `backend/tests/test_storm_postgres.py` — PostgreSQL per-product radar limit,
  truncation and bbox filtering.
- `backend/tests/test_check_production_env.py` — activation checks.

**Release/identity/backups**

- `scripts/release_tool.py` — immutable metadata, lock, last-good, schema
  compatibility, Compose hash, no-migrate rollback, backup validation,
  retention protection and verification states.
- `scripts/check_production_env.py` — activation/key-presence preflight without
  values.
- `scripts/rehearse_restore.py`, `scripts/restore_rehearsal.sh`,
  `scripts/prune_backups.sh` — isolated rehearsal and guarded retention.
- `backend/tests/test_release_tool.py` — 30 release failure-mode tests.
- `backend/Dockerfile`, `frontend/Dockerfile`, `compose.yaml` — OCI revision
  labels and web build args.

**Documentation**

- `docs/PHASE_5H1_CORRECTIVE_AUDIT.md` — this report.
- `docs/PHASE_5H_OPERATOR_HANDOFF.md` — current rollback, verification,
  activation, backup and SCP transfer procedure.
- `docs/PRODUCTION_VERIFICATION.md` — release identity, activation and
  deployment/live separation.
- `docs/PHASE_5H_RELEASE_READINESS.md` — historical Phase 5H record with a
  pointer to this correction.

## 4. Corrective implementation

### STORM inspector lifecycle

- `read()` creates an AbortController and a 15-second timer. The timer remains
  active through status handling and JSON body parsing, so both a stalled
  connection and a stalled body terminate.
- HTTP 429 returns provider retry guidance and is **not** retried automatically;
  HTTP 5xx/network/timeout errors receive at most one automatic retry.
- Malformed JSON is a distinct `invalid_response` error.
- React Query keeps the previous successful `data` when a refetch fails. The
  inspector shows the last snapshot with a stale notice and a retry control;
  the first failure shows an explicit unavailable state, never an endless
  loading state.
- Query-key changes abort/ignore obsolete requests through the passed
  `AbortSignal`; radar playback uses separate queries and remains usable.
- The radar and analysis panels do not block or replace each other's data.

### Deterministic versus live tests

`playwright.deterministic.config.ts` runs only `e2e/deterministic` against
controlled routes. The required suite covers success, 503, 429, timeout,
malformed body, stale retention and recovery. `playwright.live.config.ts`
excludes that directory and remains the provider-dependent smoke suite. The
PostgreSQL test is skipped unless `NEXUS_TEST_DATABASE_URL` points at an
isolated database.

### Release identity and rollback

- The release commit comes from `git rev-parse HEAD`; preflight rejects tracked
  **and untracked** changes. The commit hash is authoritative. An annotated tag
  (for example `v0.1.0`) is recommended and recorded with
  `git describe --tags --always`, but a tag is never accepted as a substitute
  for the commit check. Both Dockerfiles receive the commit and build date, and
  both images carry `org.opencontainers.image.revision`.
- `verify` requires `/api/release` to be image-backed and checks its commit,
  migration, backend image label and web image label against the checkout.
- A deployment record is written before building, marked failed on any error,
  and only marked verified after deployment health and verification. Only a
  verified record is written to `last-good.json`; failed records cannot replace
  it.
- `last-good.json` contains the deployed image IDs, backup name/checksum,
  schema target, Compose hash and previous release. Rollback restores those
  exact IDs.
- Rollback refuses without a matching Compose hash unless
  `--allow-compose-change` is explicitly supplied; it refuses an unknown or
  mismatched database schema; a schema downgrade needs `--confirm-destructive`
  and a checksum-verified backup; API and worker stop before the downgrade; and
  only `api worker web` start with `--no-deps`, never `migrate`.
- `deployment_lock` is an atomic `O_EXCL` lock with a bounded wait and stale-lock
  recovery, preventing concurrent deploy/rollback runs.

### Verification semantics

`verify` now returns:

- `deployment`: release version, commit, migration and both image revisions;
- `infrastructure`: health, readiness and worker heartbeat;
- `live_data`: `fresh`, `pending`, `degraded` or `unavailable`, plus ATLAS,
  SKYLINE and STORM provider states.

A provider in `never`/first-collection is `pending`, not a failed deployment.
Providers in `failing`, `stale` or cooldown are warnings and affect `live_data`,
not deployment identity. Verification performs one bounded read of each status
endpoint and never triggers providers in a polling loop.

### Backups and retention

Backups are written to a dot-prefixed partial file with mode `0600`, validated
with `pg_restore -l` before publication, atomically renamed, checksummed and
recorded with release commit, migration and image IDs. Any failure removes the
partial/archive/checksum/metadata. Retention has a minimum of two, defaults to a
dry run, supports `--apply`, and refuses to delete an archive referenced by
`latest-backup.json` or `last-good.json`.

Restoration rehearsal uses a disposable PostgreSQL/PostGIS container and volume,
accepts no production volume argument, verifies the sidecar SHA-256, restores
only the `nexus` schema, checks the Alembic revision and representative counts,
and removes the disposable resources.

### Provider request protection

`protection.py` provides per-provider bounded concurrency, rolling per-minute
limits, a daily process-local budget, a cooldown after throttling/failure and
input validation at the API boundary. Radar tiles retain their key lock,
immutable cache and byte/entry bounds; atmosphere fields are cache/coalesced;
satellite tiles have bounded memory and disk caches. No Redis, queue or new
service was introduced. Existing allowlists, `trust_env=False`, no-redirect
clients and bounded timeouts remain in force.

### Diagnostics and activation

The handoff now states explicitly that FreeBuff cannot read
`/opt/homelab/nexus-intelligence` or `/var/backups/nexus-intelligence` on the
homelab, and gives SSH/SCP transfer commands with placeholders. Reports exclude
database passwords, API keys, environment-file values, tokens and Tailscale
credentials; sanitization remains best-effort and the operator must review
before sharing.

`check_production_env.py --require-activation` requires explicit flags for
ATLAS/USGS, SKYLINE, aviation weather, STORM and all four STORM collectors, plus
non-empty airport/station/alert targets and a present Skyline key. It requires
Skyline specifically, so a `.env.production.example` copied with
`NEXUS_SKYLINE_ENABLED=false` fails preflight rather than silently leaving
collection disabled. Values are never printed. The operator's existing
environment file is not modified by this work.

## 5. Automated test results

All results below are from the development machine on 2026-12-08.

| Check | Command | Result |
| --- | --- | --- |
| Backend suite | `backend/.venv/Scripts/python.exe -m pytest -q` (from `backend`) | **317 passed, 1 skipped, 2 warnings** in 1.79s |
| Release tool failure modes | `pytest tests/test_release_tool.py -q` | **30 passed** |
| Production env preflight | `pytest tests/test_check_production_env.py -q` | **4 passed** |
| PostgreSQL STORM regression | `NEXUS_TEST_DATABASE_URL=… pytest tests/test_storm_postgres.py -q` | **1 passed** against isolated PostGIS |
| Backend lint/format | `ruff check . ../scripts`; `ruff format --check . ../scripts` | **Passed**; 78 files formatted |
| Frontend unit tests | `npm test -- --run` | **117 passed** (14 files) |
| Deterministic browser suite | `NEXUS_E2E_URL=http://127.0.0.1:5174 npx playwright test --config=playwright.deterministic.config.ts` | **6 passed** |
| Live smoke suite | `NEXUS_E2E_URL=http://127.0.0.1:5175 npx playwright test --config=playwright.live.config.ts` | **60 passed** |
| Frontend format/lint/build | `npm run format:check`, `npm run lint`, `npm run build` | **Passed**; existing MapLibre chunk-size warning only |
| Compose rendering | `docker compose --env-file <temporary non-secret env> -f compose.yaml config --quiet` | **Passed** |
| PostgreSQL migration | Isolated `nexus-5h1-postgres` on `127.0.0.1:55432` | `0008_storm_alert_intelligence (head)`; `alembic check` no drift |
| Migration downgrade/upgrade | `alembic downgrade 0007_storm_saved_locations` then `upgrade head` | Passed; returned to `0008` |
| Backend image | `docker build … backend/Dockerfile` with synthetic commit `aaaa…` | Passed; image ID `sha256:3862fbc7…`, revision label `aaaa…`, release source `image` |
| Web image | `docker build … frontend/Dockerfile --target production` with the same synthetic commit | Passed; image ID `sha256:21ec4449…`, revision label `aaaa…` |
| Restore rehearsal | `python scripts/rehearse_restore.py /tmp/nexus-5h1-restore/rehearsal.pgdump --expect-migration 0008_storm_alert_intelligence --expect-count nexus.worker_runs=1` | Passed; archive SHA-256 `16e9bfe9…` |

The two warnings are SQLAlchemy/Python SQLite datetime-adapter deprecations in
the unit fixtures; they are not release failures. The single skipped test is the
PostgreSQL regression when `NEXUS_TEST_DATABASE_URL` is unset; it passed
separately in the isolated database above.

## 6. Live smoke results

The live suite ran against the isolated local `nexus-storm-verify` Compose stack
(API on `127.0.0.1:8095`) through a Vite development server on
`127.0.0.1:5175`, not the production host.

- First full run: **59 passed, 1 failed**. The failure was
  `storm-intel.spec.ts:246`, which still expected the old generic message
  “Forecast and observation data are unavailable”. The application now correctly
  reported “Weather data is temporarily unavailable…”, so the assertion was
  updated to the actual explicit state. This was a test expectation defect, not
  a suppressed failure.
- Final full run after the assertion correction: **60 passed** in 1.8 minutes.
- The deterministic suite separately passed **6/6** without public provider
  dependency.

Live smoke is still provider-dependent. It demonstrates that the isolated
deployment can request and render live archived data; it is **not** production
provider verification, does not prove a 24-hour collection cycle and does not
prove the homelab has the same provider quotas or network policy.

## 7. Backup and rollback verification

### Isolated restore

A real custom-format archive was created from the isolated PostGIS database:

```text
/tmp/nexus-5h1-restore/rehearsal.pgdump
SHA-256 16e9bfe97c313099d5f8eb83b24ea4c9075883eb1b617e2640e998f986ef4a45
```

`rehearse_restore.py` restored it into a newly created disposable container and
volume, never the production volume. It reported:

```text
migration 0008_storm_alert_intelligence
nexus.worker_runs = 1
nexus.airports = 0
nexus.earthquakes = 0
nexus.storm_alerts = 0
nexus.storm_raster_frames = 0
nexus.storm_stations = 0
restored = true
```

The zero counts are expected for this synthetic fixture; the migration table and
the seeded worker run prove the schema and a representative record survived.

### Rollback failure modes tested

The release tests cover:

- refusing a deploy without `--yes`;
- dirty checkout and untracked files;
- migration failure leaving an older `last-good.json` unchanged;
- failed backup validation leaving no valid-looking archive;
- backup archive/sidecar creation, checksum validation and failed-backup cleanup;
- retention dry-run, `--apply`, minimum of two and last-good protection;
- concurrent deploy lock;
- missing image IDs;
- unknown/incompatible schema and explicit downgrade target;
- destructive confirmation and backup requirement;
- Compose hash mismatch and missing hash fail-closed behavior;
- stopping API/worker before tag/start operations and never starting `migrate`;
- verification separating pending provider state from deployment identity;
- release/image revision mismatch and disabled activation.

No destructive operation was run against production. The isolated PostgreSQL
container and its test database are development fixtures only.

## 8. Remaining production-only verification

The following cannot be completed from FreeBuff and remain operator work:

1. Commit the reviewed tree and confirm `git status --porcelain
   --untracked-files=all` is empty at the reviewed commit.
2. Run preflight against the actual HP ENVY checkout, existing protected
   environment, Docker daemon, volume, loopback port and database roles.
3. Apply the configuration delta deliberately: explicit activation flags,
   non-empty targets and a Skyline key. This release requires all activation
   flags, including `NEXUS_SKYLINE_ENABLED=true`; a deliberate disable needs a
   reviewed policy exception, not a silent default. Never copy the example file
   over the existing protected file.
4. Confirm production image IDs and OCI revision labels match the reviewed
   commit, and that both backend and web were built from that checkout.
5. Create and retain a production backup; verify its checksum/metadata and run
   the isolated restore rehearsal against a copy appropriate for that host.
6. Deploy, verify infrastructure health separately from live data, and wait for
   at least one real collector cycle before declaring live activation. Providers
   that are pending, degraded or unavailable must be reported as such.
7. Collect diagnostics over SSH/SCP, review the sanitized reports, and retain
   them with the release evidence.
8. Exercise a controlled rollback drill outside production if possible; at
   minimum verify the recorded last-good images, Compose hash and schema target
   before any destructive action.
9. Perform a 24–72 hour stability/soak check for memory, disk, worker heartbeat,
   provider budgets and restart behavior.
10. Confirm Tailscale/8443 access is still private and the API remains bound to
    `127.0.0.1:8090`.

Until these are complete, the release is **not production-verified**.

## 9. Final deployment recommendation

The local candidate is coherent and has deterministic evidence for the corrected
failure modes. It is suitable for the operator's next reviewed deployment after
the workspace is committed. Do not deploy the current uncommitted tree: the
release tool will reject it by design, and doing so would break the immutable
release identity.

Do not claim full live activation from `/api/health` alone. Use the separate
`live_data` result and wait for real post-deployment collection. If live
providers are pending or degraded, report that state rather than retrying the
deployment or polling providers repeatedly.

## 10. Exact operator handoff commands

Run on the homelab checkout, from `/opt/homelab/nexus-intelligence`, using the
existing protected environment file. Replace placeholders only with the
operator's actual host/user/paths; never paste secret values into chat.

### Verify the release identity

```bash
cd /opt/homelab/nexus-intelligence
git rev-parse HEAD
git status --porcelain --untracked-files=all
git describe --tags --always
docker image inspect nexus-intelligence-backend:0.1.0 \
  --format '{{.Id}} {{ index .Config.Labels "org.opencontainers.image.revision" }}'
docker image inspect nexus-intelligence-web:0.1.0 \
  --format '{{.Id}} {{ index .Config.Labels "org.opencontainers.image.revision" }}'
```

### Preflight and backup

```bash
./scripts/preflight.sh
./scripts/backup.sh
```

`preflight` uses `check_production_env.py --require-activation`; a disabled or
absent collector flag is a stop condition, not a warning to ignore.

### Deploy

```bash
./scripts/deploy.sh --yes --wait-seconds 180
```

The tool records intent before building, refuses a dirty/untracked checkout and
refuses missing release/image identity. Do not interrupt it; the lock prevents a
second deploy.

### Verify infrastructure and live data separately

```bash
./scripts/verify.sh --json /var/backups/nexus-intelligence/verify-$(date -u +%Y%m%dT%H%M%SZ).json
docker compose --env-file .env -f compose.yaml ps
curl -fsS http://127.0.0.1:8090/api/release
curl -fsS http://127.0.0.1:8090/api/storm/providers
```

Treat `deployment`/`infrastructure` as release health and `live_data` as a
separate freshness result. A newly started collector is `pending`, not a failed
deployment.

### Collect diagnostics and transfer them

```bash
install -d -m 700 /var/backups/nexus-intelligence/diagnostics
./scripts/diagnostics.sh --output-dir /var/backups/nexus-intelligence/diagnostics
chmod 600 /var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.*
sha256sum /var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.*
```

From the development machine, over an operator-controlled SSH channel:

```bash
scp <operator>@<homelab-host>:/var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.txt \
  <local-reviewed-directory>/
scp <operator>@<homelab-host>:/var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.json \
  <local-reviewed-directory>/
```

FreeBuff cannot read those homelab paths. Review the reports before sharing; the
sanitizer is best-effort.

### Recover from a failed deployment

```bash
# Application rollback to the recorded last-good images. This never starts the
# migrate service. If the Compose file changed, the tool requires an explicit
# --allow-compose-change after the operator reviews the delta.
./scripts/rollback.sh --yes

# Only if the schema itself must be downgraded. The target must equal the
# recorded compatible revision printed by the failed rollback attempt.
./scripts/rollback.sh --yes \
  --downgrade-to <recorded-compatible-revision> \
  --backup /var/backups/nexus-intelligence/nexus-<stamp>.pgdump \
  --confirm-destructive

# Rehearse restoration before any production restore. This uses a disposable
# container and never the production volume.
./scripts/restore_rehearsal.sh /var/backups/nexus-intelligence/nexus-<stamp>.pgdump \
  --expect-migration 0008_storm_alert_intelligence \
  --expect-count nexus.worker_runs=1
```

Do not use `docker compose down -v`, remove `nexus-intelligence_postgres`, or run
an ad-hoc migration against the production database. Inspect the
`rollback-*.json` state record after an interrupted attempt; rerun only after
identifying the actual stage.

### Guarded backup retention

```bash
./scripts/prune_backups.sh --keep 5            # dry run
./scripts/prune_backups.sh --keep 5 --apply    # explicit deletion
```

Retention keeps at least two backups and refuses to remove the archive referenced
by the latest/last-good metadata.
