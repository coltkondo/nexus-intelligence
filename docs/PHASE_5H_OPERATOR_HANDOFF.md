# Phase 5H operator handoff

**Status:** prepared for operator execution. **No production command in this
document has been run by the development session.** Development verification is
recorded in [PHASE_5H_RELEASE_READINESS.md](PHASE_5H_RELEASE_READINESS.md). The
activation checklist is the separate
[Production Activation Runbook](/#artifact=01a256c0-fb8e-722a-b3fe-ee3b7364aaa9).

This handoff assumes the existing installation:

- host: HP ENVY, Ubuntu Server 26.04;
- checkout: `/opt/homelab/nexus-intelligence`;
- Compose project: `nexus-intelligence`;
- protected file: the existing `.env` (or the installation's existing
  `.env.production`; use that path, never create a replacement);
- database volume: `nexus-intelligence_postgres`;
- loopback port: `127.0.0.1:8090`;
- existing private Tailscale listener: 8443.

For a brand-new installation, follow the new-install section of
[DEPLOYMENT.md](DEPLOYMENT.md#prepare-and-start-new-installation) instead. The
tooling is written for an existing database; it intentionally fails when the
database is not reachable. The host must provide `python3` 3.11 or newer,
`docker`, `git` and `curl`.

## Release package (fourteen sections)

The standard [release handoff](RELEASE_HANDOFF.md) requires fourteen sections.
This table is the Phase 5H package; the exact operator commands follow it.

| # | Section | Phase 5H content |
| --- | --- | --- |
| 1 | Implementation summary | Adds a static release manifest, `/api/release`, System-status release rows, guarded preflight/backup/deploy/verify/rollback/diagnostics tooling and failure-mode tests. Does not add SIGNAL or change runtime data collection. |
| 2 | Changed files | New `backend/app/release.py`, `backend/app/release_manifest.json`, `backend/tests/test_release.py`, `backend/tests/test_release_tool.py`, six `scripts/*.sh` wrappers, `scripts/release_tool.py`, this handoff and the readiness report; modified `backend/app/api.py`, `backend/Dockerfile`, `compose.yaml`, frontend status API/UI/styles/tests and the related docs. Existing Phase 4/5 working-tree changes are preserved. |
| 3 | Environment variables | No new runtime variable is required. The tool reads existing `ENV_FILE`/`COMPOSE_PROJECT_NAME` (or `NEXUS_ENV_FILE`/`NEXUS_COMPOSE_PROJECT`), optional `NEXUS_DB_VOLUME`, `NEXUS_PORT`, `NEXUS_BACKUP_DIR`, `NEXUS_MIN_FREE_MIB` and `NEXUS_PYTHON_BIN`. Build metadata uses `NEXUS_GIT_COMMIT` and `NEXUS_BUILD_DATE`, supplied by `deploy.sh`, not the protected file. |
| 4 | Database migration | No new migration. Head remains `0008_storm_alert_intelligence`; supported upgrade origins are `0001`–`0007`. The isolated fresh upgrade and `alembic check` passed. Production still requires a verified backup before any schema change. |
| 5 | Dependency changes | None. No Python, Node or container image dependency changed; no lockfile change. |
| 6 | Automated test results | **295 backend passed** (18 release-tool cases), **114 frontend passed**, Ruff/Prettier/ESLint/TypeScript/build passed, Docker images built, Compose rendered, isolated migration check passed. |
| 7 | Local browser verification | **60 Playwright tests ran: 58 passed**. The new release System-status test passed. Two STORM tests failed because the shared live backend returned HTTP 503 for `/api/storm/point`; both remained in loading state. This is development evidence, not production. |
| 8 | Resource implications | Tooling runs on the host and does not add a running service. Backups and diagnostics add disk usage under `/var/backups`; the 15,360 MiB preflight floor reserves headroom. Existing container caps and provider budgets are unchanged. |
| 9 | Security implications | No new runtime input or provider host. Environment values are passed only to Compose; diagnostics sanitizes credential-shaped values and filters logs. The tools do not regenerate secrets, remove volumes or auto-rollback. Residual risk remains best-effort log redaction and no application authentication. |
| 10 | Production deployment instructions | Use sections 1–4 below. They reuse the existing checkout, `.env`, project, volume, loopback port and Tailscale listener. |
| 11 | Production acceptance commands | Use section 4 plus [PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md) V3–V8. Acceptance requires live data and browser evidence, not HTTP 200 alone. |
| 12 | Rollback instructions | Use section 6. Pause collection first; app rollback requires recorded images; schema downgrade requires a verified backup, matching previous image and `--confirm-destructive`; restore is manual. |
| 13 | Known limitations | Uncommitted workspace; production unverified; no application authentication; unbounded ATLAS retention; no hard database quota; no soak; zone-derived alert geometry not live-verified; provider-dependent browser tests. |
| 14 | Outstanding production verification | Preflight/deploy output, backup/restore evidence, live provider comparison, private-origin browser checks, resource and disk readings, and a 24–72 hour soak. See the readiness report. |

## Stop rules

Stop and collect evidence instead of improvising when:

- the checkout has tracked changes;
- the protected file, volume, project name or port differs from the expected
  values;
- the password preflight or either restricted-role login fails;
- the backup is empty, its checksum does not match, or `pg_restore -l` fails;
- the migration exits nonzero or the schema head is not the requested head;
- readiness or the worker heartbeat fails after the startup window;
- a required provider is failing and the release is being presented as fully
  activated;
- a disk, memory or container-health check is below the documented threshold.

Never create a new database or volume to work around a failed preflight. Never
run `docker compose down -v`. Never copy credentials into the checkout, chat or
a shared diagnostic file.

## 1. Open the production checkout

Run on the production host as the deployment operator.

```bash
set -euo pipefail
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
umask 077
```

If the installation's existing protected file has another name, set
`ENV_FILE` to that existing path. Do not create a new file.

Record the release identity before changing anything:

```bash
git rev-parse HEAD
git status --porcelain --untracked-files=no
git log -1 --oneline
```

Expected: the reviewed commit from the release package, and **no output** from
the status command. A dirty tracked checkout is a stop condition. The release
must be built from the reviewed commit, not an unreviewed working tree.

The release tooling reads `ENV_FILE` and `COMPOSE_PROJECT_NAME`, or the
equivalent `NEXUS_ENV_FILE` and `NEXUS_COMPOSE_PROJECT` overrides. Its defaults
already match the values above.

## 2. Run preflight

```bash
./scripts/preflight.sh
```

Expected output includes these lines:

```text
PASS release manifest
PASS clean checkout
PASS protected environment
PASS docker daemon
PASS compose rendering
PASS loopback port
PASS database volume
PASS disk headroom
PASS application database login
PASS migration database login
PASS database migration
Preflight passed: NEXUS 0.1.0 at migration 0008_storm_alert_intelligence
```

If the database is on an older supported revision, preflight additionally
prints the upgrade path, for example:

```text
Upgrade path: 0007_storm_saved_locations -> 0008_storm_alert_intelligence
```

The environment check uses
`scripts/check_production_env.py`; it reports failures without printing values.
The default disk floor is **15,360 MiB**. Do not lower
`NEXUS_MIN_FREE_MIB` just to pass the check; free space first.

## 3. Deploy the prepared release

```bash
./scripts/deploy.sh --yes
```

`--yes` is required. The command performs, in order:

1. the same preflight checks;
2. a verified `pg_dump -Fc` backup under
   `/var/backups/nexus-intelligence`, with a SHA-256 sidecar and a
   `pg_restore -l` read check;
3. tagging the current backend and web images as `prior-release`;
4. a build of `api` and `web` with the reviewed commit and UTC build date
   embedded in the backend image;
5. `alembic upgrade head` through the one-shot `migrate` service;
6. `compose up -d --wait`;
7. live verification of the release endpoint, ATLAS, SKYLINE, airports,
   STORM providers, and the worker heartbeat.

Expected output includes:

```text
Backup archive: /var/backups/nexus-intelligence/nexus-<stamp>.pgdump
Backup checksum: /var/backups/nexus-intelligence/nexus-<stamp>.pgdump.sha256
Backup metadata: /var/backups/nexus-intelligence/backup-<stamp>.json
Restore listing verified; migration <pre-upgrade-head>
Verification passed
Deployment metadata: /var/backups/nexus-intelligence/deploy-<stamp>.json
```

The verification block must include `release`, `atlas`, `skyline`, `airports`,
`storm` and `worker`. A deployment that exits nonzero is not a successful
release even if some containers are running.

Do not rerun a failed deployment blindly. Preserve the failure output and
`deploy-<stamp>.json`, then collect diagnostics (section 5). The previous images
remain tagged `prior-release`; a rollback still requires the explicit commands
in section 6.

## 4. Run independent verification

Run this even after `deploy.sh` succeeds:

```bash
./scripts/verify.sh --wait-seconds 180
curl -fsS http://127.0.0.1:8090/api/release
```

Expected:

- `Verification passed`;
- `release.version` is `0.1.0` (or the version in the reviewed manifest);
- `release.migration` is `0008_storm_alert_intelligence`;
- `release.source` is `image`, and `release.commit` matches `git rev-parse HEAD`;
- `atlas.state` is `fresh` or `stale` with a reason;
- `skyline.enabled` is true and its state is `fresh` or `stale`;
- the airport list is non-empty;
- no STORM provider is `failing` or `never`;
- the worker heartbeat check exits 0.

`verify.sh` intentionally fails when a collector is paused or a required
provider is failing. A release that is meant to run with a collector paused is
not a fully activated release; record that decision separately. Do not edit the
protected file just to make verification pass.

For the complete data and browser acceptance pass, use
[PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md) sections V3–V8. In
particular, confirm one direct upstream station and alert comparison, open the
private HTTPS origin, and confirm no browser requests go directly to weather or
aircraft providers.

## 5. Collect diagnostics

```bash
install -d -m 700 /var/backups/nexus-intelligence/diagnostics
./scripts/diagnostics.sh \
  --output-dir /var/backups/nexus-intelligence/diagnostics
```

Expected: a human-readable report and a JSON report with paths of the form:

```text
/var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.txt
/var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.json
```

The report is read-only and includes release identity, container health and
resources, host memory/load/disk, database size and revision, worker heartbeat,
provider state and request counts, latest collection times, recent sanitized
errors, and backup metadata. It excludes database passwords, API keys,
environment-file values, authentication tokens and Tailscale credentials.

The sanitizer is best-effort. Review the report before sharing it; do not paste
the protected environment file or raw `docker compose config` output into chat.
Share only the two report paths when asking the development agent to interpret
the result.

## 6. Recover from a failed deployment

Choose the smallest action that matches the failure. None of these commands
runs automatically.

### 6.1 Pause collection, keep serving stored data

Use shell-only overrides; do not edit the protected file merely to pause a
collector.

```bash
NEXUS_STORM_ENABLED=false \
NEXUS_SKYLINE_ENABLED=false \
NEXUS_AVIATION_WEATHER_ENABLED=false \
NEXUS_USGS_ENABLED=false \
  docker compose --env-file "$ENV_FILE" -f compose.yaml \
  up -d --no-deps --force-recreate worker
```

This is not a schema rollback. Stored data remains readable. To resume,
recreate the worker without the overrides.

### 6.2 Application rollback to the recorded previous images

```bash
./scripts/rollback.sh --yes
```

The command reads the newest `deploy-*.json` metadata (falling back to the
newest `backup-*.json` if no deployment metadata exists), retags the recorded
previous backend and web image IDs, recreates the stack without a build, and
runs only health/readiness/worker checks. It does **not** change the schema and
does not require a backup path. Use it only when the database schema is still
compatible with the previous image.

The previous image may not expose `/api/release`; that is why rollback health
does not require the new release manifest. Run the previous release's own
acceptance checks afterward.

### 6.3 Schema downgrade, only with a verified backup

This is destructive to schema objects and must be an explicit decision. The
database backup must be readable first, and the recorded previous images must
exist.

```bash
./scripts/rollback.sh --yes \
  --downgrade-to 0007_storm_saved_locations \
  --backup /var/backups/nexus-intelligence/nexus-<stamp>.pgdump \
  --confirm-destructive
```

`--confirm-destructive` is mandatory. The tool verifies the archive checksum
and `pg_restore -l`, runs the downgrade, restores the recorded previous images,
and checks only health/readiness/worker. It does not automatically choose a
downgrade target: the operator must name the target that matches the previous
image. A downgrade from `0006_storm` to `0005_airport_intelligence` drops the
STORM tables and their stored records; do not run it without an explicit
decision and a verified backup.

### 6.4 Restore the pre-upgrade dump

The tool does not automate restore. If a migration failed or the schema is
partially changed, stop the API and worker, verify the checksum, restore the
dump into the existing database, and start the matching images using the
authoritative block in
[DEPLOYMENT.md](DEPLOYMENT.md#rollback). Never run `docker compose down -v` or
remove the volume.

## 7. Evidence to return

Return the following to the development agent, without secrets:

1. `git rev-parse HEAD` and the clean status output;
2. the complete preflight output;
3. the `deploy-*.json` path and whether `deploy.sh` exited 0;
4. the `verify.sh` output or `deploy.sh` verification block;
5. the two diagnostics report paths;
6. the observed `/api/release` JSON (non-sensitive);
7. any browser console/network failure and the private-origin checks from
   PRODUCTION_VERIFICATION V7;
8. the database size, disk free space, container memory and worker heartbeat.

Until those outputs exist, the release remains **development-verified only**.

## 8. Command reference

| Command | Purpose | Mutates production |
| --- | --- | --- |
| `./scripts/preflight.sh` | Read-only release, environment, disk, port, volume, role and migration checks | No |
| `./scripts/backup.sh` | Verified database backup in the configured backup directory | Writes a backup file |
| `./scripts/deploy.sh --yes` | Backup, image preservation, build, migration, startup and live verification | Yes |
| `./scripts/verify.sh` | Read-only live release, module, provider and worker checks | No |
| `./scripts/rollback.sh --yes` | Explicit application rollback to recorded images | Yes |
| `./scripts/rollback.sh --yes --downgrade-to ... --backup ... --confirm-destructive` | Explicit schema rollback with a verified backup and image restore | Yes, destructive |
| `./scripts/diagnostics.sh` | Read-only sanitized text and JSON report | No |

All wrappers forward to `scripts/release_tool.py`, which is covered by the
development tests listed in
[PHASE_5H_RELEASE_READINESS.md](PHASE_5H_RELEASE_READINESS.md).
