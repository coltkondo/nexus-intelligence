# Phase 5H operator handoff

**Status:** Phase 5H historical record. **No production command in this
document has been run by the development session.**

**Superseded for current operations:** routine, configuration, migration,
rollback and restore commands now live in [DEPLOYMENT.md](DEPLOYMENT.md) and
[QUICK_DEPLOY.md](QUICK_DEPLOY.md). This document remains the Phase 5H record and
its fourteen-section package. Where they differ, DEPLOYMENT.md wins. Current development evidence
and corrected release semantics are in
[PHASE_5H1_CORRECTIVE_AUDIT.md](PHASE_5H1_CORRECTIVE_AUDIT.md); the earlier
[PHASE_5H_RELEASE_READINESS.md](PHASE_5H_RELEASE_READINESS.md) is the Phase 5H
historical record. The activation checklist is the separate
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
[DEPLOYMENT.md](DEPLOYMENT.md#8-first-time-installation) instead. The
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
| 3 | Environment variables | No new runtime variable is required for the services. The tool reads existing `ENV_FILE`/`COMPOSE_PROJECT_NAME` (or `NEXUS_ENV_FILE`/`NEXUS_COMPOSE_PROJECT`), optional `NEXUS_DB_VOLUME`, `NEXUS_PORT`, `NEXUS_BACKUP_DIR`, `NEXUS_MIN_FREE_MIB`, `NEXUS_PYTHON_BIN`, `NEXUS_BACKUP_RETENTION` and `NEXUS_DEPLOY_LOCK_TIMEOUT_SECONDS`. Build metadata uses `NEXUS_GIT_COMMIT` and `NEXUS_BUILD_DATE`, supplied by `deploy.sh`, not the protected file. `NEXUS_TEST_DATABASE_URL` is only for the isolated PostgreSQL regression test. |
| 4 | Database migration | No new migration. Head remains `0008_storm_alert_intelligence`; supported upgrade origins are `0001`–`0007`. The isolated fresh upgrade and `alembic check` passed. Production still requires a verified backup before any schema change. |
| 5 | Dependency changes | None. No Python, Node or container image dependency changed; no lockfile change. |
| 6 | Automated test results | **317 backend passed, 1 skipped** (30 release-tool cases; the skip is the PostgreSQL test unless its isolated URL is set), **117 frontend passed**, Ruff/Prettier/ESLint/TypeScript/build passed, Docker images built, Compose rendered, isolated migration check plus downgrade/upgrade passed, isolated restore rehearsal passed. |
| 7 | Local browser verification | **6 required deterministic Playwright tests passed** (success, 503, 429, timeout, malformed, stale/recovery) and **60 live-provider smoke tests passed** separately. The live suite used an isolated local stack, not production. This is development evidence, not production. |
| 8 | Resource implications | Tooling runs on the host and does not add a running service. Backups and diagnostics add disk usage under `/var/backups`; the 15,360 MiB preflight floor reserves headroom. Existing container caps and provider budgets are unchanged. |
| 9 | Security implications | No new runtime input or provider host. Environment values are passed only to Compose; diagnostics sanitizes credential-shaped values and filters logs. The tools do not regenerate secrets, remove volumes or auto-rollback. Residual risk remains best-effort log redaction and no application authentication. |
| 10 | Production deployment instructions | Use sections 1–4 below. They reuse the existing checkout, `.env`, project, volume, loopback port and Tailscale listener. |
| 11 | Production acceptance commands | Use section 4 plus [PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md) V3–V8. Acceptance requires live data and browser evidence, not HTTP 200 alone. |
| 12 | Rollback instructions | Use section 6. The tool stops API/worker, restores only verified `last-good.json` images, checks the recorded schema and Compose hash, never starts `migrate`, and requires an explicit verified backup plus `--confirm-destructive` for a schema downgrade. Restoration is rehearsed separately and is manual in production. |
| 13 | Known limitations | Uncommitted workspace; production unverified; no application authentication; unbounded ATLAS retention; no hard database quota; no soak; zone-derived alert geometry not live-verified; the live-provider smoke suite remains provider-dependent while the required deterministic suite is isolated. |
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

Retrieve the reviewed release before recording identity. Never deploy a stale
checkout or a working-tree copy:

```bash
git fetch --tags --prune origin
git switch --detach <release-tag>
git rev-parse HEAD
git rev-parse "<release-tag>^{commit}"
```

The two revisions must match. Preflight and deploy accept
`--expect-tag <release-tag>`, which fails unless the tag exists and points at
`HEAD`.

Then record the release identity before changing anything:

```bash
git rev-parse HEAD
git status --porcelain --untracked-files=all
git log -1 --oneline
```

Expected: the reviewed commit from the release package, and **no output** from
the status command. A dirty or untracked checkout is a stop condition: an
untracked file can change a Docker build even when tracked files are committed.
The release must be built from the reviewed commit, not an unreviewed working
tree.

The release tooling reads `ENV_FILE` and `COMPOSE_PROJECT_NAME`, or the
equivalent `NEXUS_ENV_FILE` and `NEXUS_COMPOSE_PROJECT` overrides. Its defaults
already match the values above.

## 2. Run preflight

```bash
./scripts/preflight.sh --expect-tag <release-tag>
```

Expected output includes these lines:

```text
PASS release manifest
PASS release identity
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
`scripts/check_production_env.py --require-activation`; it reports key names,
never values. It requires explicit enabled flags for ATLAS/USGS, SKYLINE,
aviation weather, STORM, the STORM NWS/Open-Meteo/raster/atmosphere providers,
and non-empty airport/station/alert targets. The checked-in
`.env.production.example` has `NEXUS_SKYLINE_ENABLED=false`, so a production
file copied from it will fail preflight until the operator deliberately enables
SKYLINE. The default disk floor is **15,360 MiB**. Do not lower
`NEXUS_MIN_FREE_MIB` just to pass the check; free space first.

### Configuration delta checklist

Compare these names with the existing protected file. Add or correct only the
keys the operator intends to activate; do not replace the file or print its
values:

- [ ] `NEXUS_USGS_ENABLED=true`
- [ ] `NEXUS_SKYLINE_ENABLED=true` (the adsb.lol key is optional; leave it
      empty for keyless access)
- [ ] `NEXUS_AVIATION_WEATHER_ENABLED=true`
- [ ] `NEXUS_STORM_ENABLED=true`
- [ ] `NEXUS_STORM_NWS_ENABLED=true`
- [ ] `NEXUS_STORM_OPEN_METEO_ENABLED=true`
- [ ] `NEXUS_STORM_RASTER_ENABLED=true`
- [ ] `NEXUS_STORM_ATMOSPHERE_ENABLED=true`
- [ ] `NEXUS_AIRPORTS`, `NEXUS_STORM_STATIONS`, `NEXUS_STORM_ALERT_AREAS`
      non-empty

This release's deploy path always runs `--require-activation`, so a deliberately
disabled collector is a reviewed configuration exception, not a value to leave
out. Record the decision and prepare a reviewed change to the release policy;
do not bypass preflight or silently accept a default.

## 3. Deploy the prepared release

```bash
./scripts/deploy.sh --yes --expect-tag <release-tag>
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

The verification block must include `deployment`, `infrastructure`, `live_data`,
`atlas`, `skyline`, `airports`, `storm` and `worker`. Code/release identity and
infrastructure health are deployment evidence; `live_data` is separately
`fresh`, `pending`, `degraded` or `unavailable`. A newly started collector that
has not completed its first scheduled cycle is `pending`, not a failed
deployment. A provider marked `failing` is a warning/degraded live state, not a
reason to retry the deployment or poll the provider repeatedly. A deployment
that exits nonzero is not a successful release even if some containers are
running.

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

## 5. Collect and transfer diagnostics

```bash
install -d -m 700 /var/backups/nexus-intelligence/diagnostics
./scripts/diagnostics.sh \
  --output-dir /var/backups/nexus-intelligence/diagnostics
sha256sum /var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.*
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

**The development session has no access to the homelab filesystem.** FreeBuff
runs on the development machine; `/opt/homelab/nexus-intelligence` and
`/var/backups/...` exist only on the HP ENVY. The operator must transfer a
reviewed report over an operator-controlled SSH/SCP channel. Use the operator's
actual username, host and destination directory; these placeholders are not
credentials:

```bash
# On the homelab: give only the report files owner-only permissions.
chmod 600 /var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.*

# From the development machine (or any operator-controlled host):
scp <operator>@<homelab-host>:/var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.txt \
  <local-reviewed-directory>/
scp <operator>@<homelab-host>:/var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.json \
  <local-reviewed-directory>/
```

For a Windows development machine, use the same `scp` command in Git Bash or
PowerShell and a local path such as `C:/Users/<name>/nexus-evidence/`. Do not
copy the protected environment file, the raw Compose rendering, database dumps
or Tailscale credentials. The sanitizer is best-effort: inspect the report
before sharing it, and share only the transferred report paths, never the host
filesystem path as if the development session could read it.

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

### 6.2 Application rollback to the last known-good release

```bash
./scripts/rollback.sh --yes
```

The command reads `last-good.json` (written only after a verified deployment;
it never selects a failed `deploy-*.json`), checks that the current database
schema equals the recorded release schema, stops `api` and `worker`, retags the
recorded backend and web image IDs, starts only `api`, `worker` and `web` with
`--no-deps` (so the one-shot `migrate` service cannot re-upgrade the database),
and runs health/readiness/worker checks. If the recorded release has no Compose
hash, or `compose.yaml` differs from the verified release, it fails closed
unless the operator explicitly adds `--allow-compose-change` after reviewing the
delta. Legacy `last-good.json`/deployment records that predate the schema or
Compose fields are also refused rather than guessed; complete one verified
deployment under this tooling before relying on automatic rollback.

If the database schema is newer than the recorded release schema, this command
fails closed and prints the recorded compatible revision. Use 6.3 with that
exact target. Do not bypass the check by editing metadata. The previous image
may not expose `/api/release`; that is why rollback health does not require the
release endpoint. Run the previous release's own acceptance checks afterward.

### 6.3 Schema downgrade, only with a verified backup

This is destructive to schema objects and must be an explicit decision. The
database backup must be readable first, and the recorded previous images must
exist.

```bash
./scripts/rollback.sh --yes \
  --downgrade-to <recorded-compatible-revision> \
  --backup /var/backups/nexus-intelligence/nexus-<stamp>.pgdump \
  --confirm-destructive
```

`--confirm-destructive` and a verified backup are mandatory. The target must
exactly equal the recorded known-good schema; an arbitrary target fails closed.
The tool verifies the archive checksum and `pg_restore -l`, stops `api` and
`worker` **before** the downgrade, checks the resulting Alembic revision, then
restores the recorded images and starts only the three runtime services with
`--no-deps`. It does not automatically choose a downgrade target, does not
start the `migrate` service, and never runs a restore. Do not run a downgrade
without an explicit decision and a verified backup.

### 6.4 Restore the pre-upgrade dump

The tool does not automate restore into production. Rehearse first in an
isolated, disposable PostgreSQL/PostGIS container; the rehearsal script never
accepts the production volume name:

```bash
./scripts/restore_rehearsal.sh /var/backups/nexus-intelligence/nexus-<stamp>.pgdump \
  --expect-migration 0008_storm_alert_intelligence \
  --expect-count nexus.worker_runs=1
```

It creates a unique temporary volume and container, checks the sidecar SHA-256,
restores only the `nexus` schema, verifies the Alembic revision and the named
representative counts, and removes the container and volume. It cannot
overwrite production data. Only after that succeeds should the operator follow
the restore block in [DEPLOYMENT.md](DEPLOYMENT.md#rollback) using the matching
images. Never run `docker compose down -v` or remove the production volume.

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
