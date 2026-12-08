# Phase 5H release readiness

> **Phase 5H.1 correction (2026-12-08):** the test counts, rollback selection,
> verification semantics and browser-suite split in this historical report were
> corrected by the Phase 5H.1 audit. Use
> [PHASE_5H1_CORRECTIVE_AUDIT.md](PHASE_5H1_CORRECTIVE_AUDIT.md) for the current
> candidate status, and
> [PHASE_5H_OPERATOR_HANDOFF.md](PHASE_5H_OPERATOR_HANDOFF.md) for the current
> operator procedure. The earlier sections remain as the Phase 5H record and are
> not a claim about Phase 5H.1.

**Assessment date:** 2026-12-08
**Scope:** release manifest and API/UI, safe deployment tooling, read-only
diagnostics, failure-mode tests and operator handoff for ATLAS, SKYLINE, Airport
Intelligence and STORM.
**Verdict:** **development-verified release candidate; not production-verified.**
The deployment is intentionally blocked until the reviewed work is committed and
an operator executes the handoff on the homelab host.

No production command was run. The production checkout, protected environment,
database volume, Tailscale listener, host resources and live providers were not
accessed from this session.

## 1. Repository reconciliation

- Branch: `main`.
- Recorded `HEAD`: `4bfc029696d43c5fee3b901441f09b86206eaa34`.
- Working tree: **uncommitted**, with the existing Phase 4/5 changes preserved.
  No unrelated change was discarded.
- No production checkout was copied, reset or cleaned.
- No commit, push, image publication or homelab change was made.
- The release manifest is static at
  `backend/app/release_manifest.json`; image identity is overlaid from
  `NEXUS_GIT_COMMIT` and `NEXUS_BUILD_DATE` at build time. No generated tracked
  metadata file was introduced.
- Secret scan: no tracked `.env`/`.env.production`; only the checked-in example
  files are tracked. Repository-wide searches found no recognized private-key,
  AWS-key, GitHub-token or OpenAI-style key pattern. No secret value was read or
  printed. This is a pattern scan, not a guarantee about every possible encoding.

### Incomplete features and release blockers

1. **Deployment is blocked on a reviewed commit.** The tooling refuses a dirty
   tracked checkout; the current workspace is uncommitted.
2. **Production is unverified.** Preflight, deployment, diagnostics, backup and
   restore have not run on the HP ENVY. Local tests use fake runners and an
   isolated database; they are not production evidence.
3. **No application authentication.** The private Tailscale boundary remains the
   only access control. A broader audience requires an authenticating proxy.
4. **ATLAS retention is unbounded.** Database growth needs monitoring or a
   reviewed retention job; there is no hard database quota.
5. **No 24–72 hour soak.** Long-run memory, disk, provider quota and restart
   behavior remain unmeasured.
6. **Zone-derived NWS alert geometry was not observed live.** The direct-polygon
   path is verified; the zone fallback remains implemented but live-unverified.
7. **Provider-dependent browser checks are not hermetic.** The full Playwright
   run uses the shared live verification backend and can fail when a provider is
   unavailable.
8. **Diagnostics sanitization is best-effort.** Credential-shaped values are
   redacted and logs are filtered, but the operator should still review a report
   before sharing it.

## 2. Release identity

| Field | Value |
| --- | --- |
| Application version | `0.1.0` |
| Recorded revision | `4bfc029696d43c5fee3b901441f09b86206eaa34` |
| Working tree | Uncommitted; not a releasable revision yet |
| Supported migration | `0008_storm_alert_intelligence` |
| Supported upgrade origins | `0001_worker_runs` through `0007_storm_saved_locations` |
| Included modules | ATLAS, SKYLINE, Airport Intelligence, STORM |
| Backend image built locally | `nexus-release-check-backend:phase5h` (`sha256:5e310394…`) |
| Web image built locally | `nexus-release-check-web:phase5h` (`sha256:8a35a649…`) |
| Required secret names | `NEXUS_DB_ADMIN_PASSWORD`, `NEXUS_DB_MIGRATOR_PASSWORD`, `NEXUS_DB_APP_PASSWORD` |

The manifest also records recommended activation variables and eight known
limitations. `/api/release` returns only these non-sensitive fields plus the
overlaid commit/build date/source. The System status dialog displays version,
commit, schema, build date, modules and known limitations.

## 3. Development verification

All results below are local development evidence on Windows with Docker Desktop,
not production evidence.

| Check | Command | Actual result |
| --- | --- | --- |
| Backend tests | `uv run --locked --directory backend pytest -q` | **295 passed**, 2 SQLAlchemy/SQLite deprecation warnings |
| Backend lint | `ruff check --config backend/pyproject.toml backend scripts` | Passed |
| Backend format | `ruff format --check --config backend/pyproject.toml backend scripts` | 73 files formatted |
| Frontend unit | `npm test` (in `frontend`) | **114 passed** |
| Frontend lint/format | `npm run lint && npm run format:check` | Passed |
| Frontend build | `npm run build` | `tsc --noEmit` and Vite production build passed; existing MapLibre chunk-size warning |
| Browser suite | `NEXUS_E2E_URL=http://127.0.0.1:5174 npx playwright test` | **58 passed, 2 failed**; both failures were live-provider/environment failures, described below |
| Compose validation | `docker compose --env-file <temporary non-secret file> -f compose.yaml config --quiet` | Passed |
| Backend image | `docker build -f backend/Dockerfile …` | Passed; image reports `0.1.0`, `0008_storm_alert_intelligence`, image source |
| Web image | `docker build -f frontend/Dockerfile --target production …` | Passed |
| Migration upgrade/check | Isolated `nexus-phase5h-check` database | Fresh upgrade through `0008`; `alembic check` reported `No new upgrade operations detected` |
| Migration revision | Isolated database | `0008_storm_alert_intelligence (head)` |
| Script syntax/help | `python3 -m py_compile scripts/release_tool.py`; `bash -n` wrappers; `--help` | Passed |

The two browser failures were:

- `storm-intel.spec.ts` station/URL test: `/api/storm/point` returned HTTP 503
  from the shared live verification backend, so the inspector remained in its
  loading state.
- `storm.spec.ts` radar coordinate inspection: the same point-forecast failure
  left the inspector loading.

The new release-specific browser test passed. These failures are recorded as
environment-dependent; they do not establish a product regression, and they do
not count as production verification.

## 4. Release management

Implemented:

- `backend/app/release_manifest.json` with version, migration, supported upgrade
  origins, modules, required/recommended environment variable names and known
  limitations;
- `backend/app/release.py` with strict manifest validation and safe build
  metadata normalization;
- `/api/release` with `Cache-Control: no-store`;
- backend Docker image build arguments and Compose forwarding for the commit and
  build date;
- frontend `readRelease`, `useRelease`, release rows in the existing System
  status dialog, unit tests and a Playwright assertion.

The endpoint never reads or returns environment values. The manifest is bundled
in the backend image; the image build supplies the revision and build time.

## 5. Deployment tooling

The existing `scripts/` directory contained read-only database, earthquake,
SKYLINE and production-environment checks. It had no preflight, backup, deploy,
verify, rollback or diagnostics equivalent, so those entry points were added
without replacing the existing checks. `check_production_env.py` is reused for
secret-safe environment validation.

Added:

- `scripts/release_tool.py` — tested implementation;
- `scripts/preflight.sh`;
- `scripts/backup.sh`;
- `scripts/deploy.sh`;
- `scripts/verify.sh`;
- `scripts/rollback.sh`;
- `scripts/diagnostics.sh`.

Safety properties:

- preflight rejects a dirty tracked checkout, missing protected file, invalid
  Compose rendering, wrong loopback mapping, missing named volume, insufficient
  disk, failed role logins and unsupported migration origin;
- deploy requires `--yes`, creates a checksummed and `pg_restore -l`-readable
  backup, preserves previous image IDs/tags, builds with release metadata, runs
  the migration and waits for health;
- deploy never regenerates secrets, deletes a volume, or automatically runs a
  downgrade/restore;
- app rollback requires `--yes` and recorded images;
- schema rollback additionally requires `--confirm-destructive` and a verified
  backup; the operator must name the downgrade target;
- diagnostics is read-only and writes a text and JSON report to a protected
  directory.

The isolated tests cover missing configuration, dirty tree, insufficient disk,
failed migration, unhealthy readiness/worker, missing backup, failing STORM
provider, upgrade-origin handling, app/schema rollback guards, and diagnostic
redaction of environment, password, authorization and URL credentials. The
backend suite contains **295 passed** tests, including **18** release-tool
cases; no test claims to exercise the production host.

## 6. Production diagnostics

`scripts/diagnostics.sh` collects release identity, Git state, container
health/resources, host memory/load/disk, database size/revision, worker
heartbeat, provider state, 24-hour request counts, latest collection timestamps,
recent filtered errors and backup metadata. It emits both a human report and
JSON. It does not print environment contents, passwords, API keys, tokens,
Tailscale credentials or full Compose configuration. Raw logs are filtered for
error-like lines and sanitized; the operator should still inspect before
sharing.

## 7. Operator handoff

The exact command sequence, expected output, stop conditions, diagnostics and
recovery paths are in
[PHASE_5H_OPERATOR_HANDOFF.md](PHASE_5H_OPERATOR_HANDOFF.md). It reuses the
authoritative deployment procedure and preserves the existing `.env`, Compose
project, PostgreSQL volume, loopback port and Tailscale listener.

## 8. Outstanding production verification

The following remain **Unknown/Not run** until the operator supplies evidence:

1. Authorized execution of `preflight.sh` on the production host.
2. Authorized deployment with `deploy.sh --yes`, including the verified backup,
   image preservation, migration and live verification.
3. Confirmation that the existing `.env` and
   `nexus-intelligence_postgres` volume are intact.
4. Live ATLAS, SKYLINE, airport and STORM provider checks through the production
   API, including one direct upstream station and alert comparison.
5. Browser checks through the actual Tailscale HTTPS origin on 8443, desktop and
   mobile, with no direct provider requests.
6. A restore rehearsal on the production volume and a schema rollback decision.
7. Host memory, CPU, disk, database growth and provider-budget measurements.
8. A 24–72 hour soak with restart and failure observations.
9. A live zone-derived NWS alert check, or an explicit statement that it remains
   unverified.

Until those are recorded, production remains **unverified**, and no statement
in this report should be read as a deployment receipt.
