# Production deployment guide

This is the authoritative, module-independent deployment procedure for NEXUS
Intelligence. It covers the complete path from a reviewed development change to
a verified production stack, and it names the stop conditions for every
exceptional operation. The routine command sequence is also in
[QUICK_DEPLOY.md](QUICK_DEPLOY.md).

Production context and its evidence classes are recorded in
[PRODUCTION_ENVIRONMENT.md](PRODUCTION_ENVIRONMENT.md). Operator acceptance
checks belong in [PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md). Every
release package still supplies the fourteen sections in
[RELEASE_HANDOFF.md](RELEASE_HANDOFF.md).

**The development session has no production access.** No command in this guide
was executed against the HP ENVY. Local tests and an isolated Compose stack are
development evidence only. [PHASE_5H_OPERATOR_HANDOFF.md](PHASE_5H_OPERATOR_HANDOFF.md)
remains the historical Phase 5H record; where its commands differ, this guide
wins.

## 1. Scope and authority

- This guide replaces the install, upgrade, rollback and restore instructions in
  earlier phase handoffs. Configuration detail that is still current is kept in
  [Appendix A](#appendix-a-module-configuration-reference); the detailed
  pre-Phase-5 schema downgrade map is kept in
  [Appendix B](#appendix-b-legacy-downgrade-and-restore-reference).
- Deployment is manual over SSH. There is no CI/CD pipeline, no production
  credential in this checkout and no agent access to the homelab.
- Deployment, commit, push, tag publication and homelab changes require an
  explicit request. A release candidate is not authorization to deploy it.
- Do not begin a module's implementation work in this guide. This is operations
  documentation, not a feature phase.

## 2. Deployment model and invariants

The production installation is a single Docker Compose project. Every ordinary
release reuses it in place.

| Item | Required value | Do not |
| --- | --- | --- |
| Host | HP ENVY, Ubuntu Server 26.04 LTS, x86-64 | Assume current patch level or host health |
| Checkout | `/opt/homelab/nexus-intelligence` | Recreate, move or deploy from a copy |
| Compose project | `nexus-intelligence` | Merge with Homepage, Portainer or monitoring stacks |
| Protected environment | The installation's existing `.env` (or existing `.env.production`) | Replace it, print it, commit it or copy it off-host |
| Database volume | `nexus-intelligence_postgres` | Run `docker compose down -v` or remove/reinitialize the volume |
| Published port | `127.0.0.1:8090` only | Publish on `0.0.0.0`, 5432 or 8000 |
| Private access | Existing Tailscale Serve HTTPS listener on port 8443 | Reconfigure or restart Tailscale during a release |
| Backups | `/var/backups/nexus-intelligence`, mode 700 | Store archives in the checkout, Git, chat or a public path |
| Image tags | `nexus-intelligence-backend:0.1.0`, `nexus-intelligence-web:0.1.0` | Publish or overwrite a tag without recording its IDs |
| Release identity | Annotated Git tag checked out detached at a reviewed commit | Deploy a branch tip, dirty tree or unrecorded tarball |

Host prerequisites: `python3` 3.11 or newer, `docker` with Compose 2.24.4 or
newer, `git`, `curl`, `sha256sum` and enough free disk for a backup plus two
image builds. The tooling's default disk floor is **15,360 MiB**. Do not lower
`NEXUS_MIN_FREE_MIB` to pass preflight; free space first.

The deployment tooling runs on the host and adds no continuously running
service. It does not regenerate secrets, initialize a database, remove a volume
or roll back automatically.

## 3. Choose the scenario

| Situation | Section | Mutates production |
| --- | --- | --- |
| First installation on a new host | [8. First-time installation](#8-first-time-installation) | Yes, creates a new installation |
| Ordinary feature, UI or bug-fix release | [5. Routine feature release](#5-routine-feature-release) | Yes |
| New or changed environment variables | [6. Configuration-changing release](#6-configuration-changing-release) | Yes, containers recreated |
| New Alembic revision or schema change | [7. Database-migration release](#7-database-migration-release) | Yes, schema upgraded after backup |
| Deployment stopped or verification failed | [9. Failed-deployment recovery](#9-failed-deployment-recovery) | Depends on the chosen recovery |
| Need the previous application release | [10. Application rollback](#10-application-rollback) | Yes |
| Need an older schema or restored data | [11. Database restoration and schema downgrade](#11-database-restoration-and-schema-downgrade) | Yes, destructive |
| Need evidence for a failure | [13. Diagnostics and transfer](#13-diagnostics-and-transfer) | No |

Read [15. Why repeated deployments are safe](#15-why-repeated-deployments-are-safe)
before the first tooling deployment. It explains the guards that make reruns
safe and the few cases that still require an explicit decision.

## 4. Development-to-production workflow

This is the complete path for any future module. Steps 1–5 happen on the
development machine under explicit authorization. Steps 6–13 happen on the
homelab as the deployment operator.

### 4.1 Review the implementation

1. Confirm the phase boundary in the release handoff. No feature beyond the
   request, and no new deployment procedure for a module.
2. Review the diff, the migration, the Compose rendering and the configuration
   delta. Confirm the release manifest names the exact migration head.
3. Confirm the new module has a verification entry in
   `backend/app/release_manifest.json` (section 12) and documented environment
   variables.

### 4.2 Run the automated checks

Run the checks that cover the change from the repository root, following
[README.md](../README.md#run-the-checks). At minimum before a release:

```bash
uv run --locked --project backend pytest
uv run --locked --project backend ruff check --config backend/pyproject.toml backend scripts
uv run --locked --project backend ruff format --check --config backend/pyproject.toml backend scripts
docker compose -f compose.yaml -f compose.dev.yaml config --quiet
( cd frontend && npm run lint && npm run format:check && npm test && npm run build )
```

Run the deterministic browser suite when the release touches browser behavior.
The required deterministic suite must not depend on public provider uptime; live
provider smoke tests are separate evidence. Record actual commands and results
in [PROGRESS.md](PROGRESS.md). A local pass does not prove production behavior.

### 4.3 Commit the reviewed changes

Commit only the reviewed tree, and only when the operator authorized a commit.
The deployment preflight refuses both tracked modifications and untracked files,
because either can change a Docker build. Do not commit a protected environment
file, a database dump, a diagnostic report or a credential.

### 4.4 Establish an immutable release revision

Create an annotated tag on the reviewed commit. Tags are never moved or reused;
a correction is a new tag.

```bash
git switch main
git pull --ff-only
git status --porcelain --untracked-files=all   # must be empty
git tag -a release-YYYY-MM-DD.N <reviewed-commit> -m "NEXUS release YYYY-MM-DD.N"
git show --no-patch --format='%H %d %s' release-YYYY-MM-DD.N
```

The tag is the release identity the operator checks out and the identity
`--expect-tag` verifies on the host. Record the tag and commit in the release
handoff. If the tag does not point at the reviewed commit, stop and delete the
local tag before it is pushed; never retarget a published tag.

### 4.5 Push the commit and tag

Only with explicit authorization:

```bash
git push origin main
git push origin release-YYYY-MM-DD.N
```

Do not force-push, move an existing release tag or push a dirty tree. If the
configured remote is unavailable, the release is not ready for production; do
not transfer a hand-built archive instead.

### 4.6 Connect and retrieve the exact release

```bash
ssh <homelab-host>                # the operator's configured SSH host
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
RELEASE_TAG=release-YYYY-MM-DD.N
umask 077
```

Inspect before changing anything. A dirty or unexpected checkout is a stop
condition.

```bash
git status --porcelain --untracked-files=all
git rev-parse --abbrev-ref HEAD
git log -1 --oneline
git fetch --tags --prune origin
git switch --detach "$RELEASE_TAG"
git rev-parse HEAD
git rev-parse "${RELEASE_TAG}^{commit}"
git describe --tags --exact-match
```

The two `rev-parse` values must match, and `describe` must print the tag. If
`git fetch` fails, stop: do not deploy the stale checkout. If the checkout has
local tracked changes, review and preserve them before switching; never discard
operator changes with `git reset --hard` or `git clean` as part of a deployment.

`git switch --detach` leaves the protected environment file and the database
volume untouched because `.env` is ignored and the volume is external to Git.
Do not create a replacement environment file.

`umask 077` makes the checkout private: files are mode 0600 and directories
mode 0700. The backend and web images normalize every copied runtime file, so
UID 10001 and UID 101 can read them inside the container. Do not relax the
umask and do not `chmod` the checkout to make a build pass. One file is read
by the PostgreSQL container instead of the application images:
`infra/postgres/30-nexus-roles.sh`. On a **new** volume, make that single file
readable once before the first start:

```bash
chmod 0644 infra/postgres/30-nexus-roles.sh
```

An existing volume ignores the script, so the production upgrade does not need
this change. Never make the rest of the checkout world readable.

### 4.7 Verify the checkout and apply configuration changes

Confirm the release identity and the clean tree again, then compare the
documented environment delta with the existing protected file. Read variable
names only; never print values.

```bash
git status --porcelain --untracked-files=all   # must be empty
git rev-parse HEAD
grep -oE '^[A-Z][A-Z0-9_]*=' "$ENV_FILE" | tr -d '=' | sort
```

Add or correct only the names this release documents. A release that introduces
no configuration change requires no edit. A release that changes configuration
must name every new variable and its default in the release handoff and
[Appendix A](#appendix-a-module-configuration-reference); the operator decides
whether to activate it. Never replace the whole file and never copy secrets into
the checkout.

The preflight runs `scripts/check_production_env.py --require-activation`. It
reports key names, never values, and requires explicit enabled flags and
non-empty targets. A deliberately disabled collector is a reviewed
configuration exception, not a value to leave out silently. If the release is
meant to run partially activated, stop before deployment and record the
decision; do not bypass the check.

### 4.8 Preflight

```bash
./scripts/preflight.sh --expect-tag "$RELEASE_TAG"
```

Preflight is read-only. It checks the release manifest and module verification
registry, the reviewed release identity, a clean tracked and untracked checkout,
the protected environment, the Docker daemon, Compose rendering, the loopback
port, the named volume, disk headroom, both database logins and the current
migration. A supported older migration is accepted as an upgrade origin; an
unknown or newer migration is refused.

### 4.9 Deploy

```bash
./scripts/deploy.sh --yes --expect-tag "$RELEASE_TAG"
```

`--yes` is required. `deploy.sh` repeats preflight with the same identity, takes
the deployment lock, creates a verified backup, preserves the image IDs of the
running containers, builds `api` and `web` with the reviewed commit and UTC
build date, runs `alembic upgrade head`, starts the stack with a readiness wait
and runs live verification. It stops on the first failure and does not
auto-rollback.

Before every major operation the tool prints a named stage: `preflight`,
`database backup`, `preserve previous images`, `image build`,
`database migration`, `startup` and `verification`. Build, migration and
startup output is streamed to the operator and written line by line to
`deploy-<stamp>.log` in the protected backup directory. The log is mode 600 and
sanitized before it is stored. A failure message names the stage and the
operation, for example `database migration failed: command failed (1): docker
compose run --rm --no-deps migrate alembic upgrade head`, and is not limited to
`docker compose --project-name`.

### 4.10 Verify independently

```bash
./scripts/verify.sh --wait-seconds 180
curl -fsS http://127.0.0.1:8090/api/release
```

Confirm the release version, migration, `source: image`, commit equal to
`git rev-parse HEAD`, both image revision labels, the manifest module checks and
the worker heartbeat. Then perform the data and browser acceptance pass in
[PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md) V3–V8 through the
existing Tailscale origin. HTTP 200 alone is not acceptance.

### 4.11 Collect diagnostics when necessary

Section 13. Do not wait for a second failure to preserve the first one's
evidence.

## 5. Routine feature release

This is the ordinary path for a module, bug fix, UI change or provider
addition. It is also the existing-installation upgrade path; there is no
separate upgrade command. It assumes an existing installation and may include
additive migrations. It uses one release tag and one deploy command; no
container in the stack is rebuilt by hand.

```bash
ssh <homelab-host>
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
RELEASE_TAG=release-YYYY-MM-DD.N
umask 077

git status --porcelain --untracked-files=all
git fetch --tags --prune origin
git switch --detach "$RELEASE_TAG"
git rev-parse HEAD
git rev-parse "${RELEASE_TAG}^{commit}"

./scripts/preflight.sh --expect-tag "$RELEASE_TAG"
./scripts/deploy.sh --yes --expect-tag "$RELEASE_TAG"
./scripts/verify.sh --wait-seconds 180
```

Expected deploy output includes:

```text
Deployment log: /var/backups/nexus-intelligence/deploy-<stamp>.log
==> Stage: preflight
PASS release identity
<== Stage complete: preflight (0.2s)
...
==> Stage: database backup
Backup archive: /var/backups/nexus-intelligence/nexus-<stamp>.pgdump
Backup checksum: /var/backups/nexus-intelligence/nexus-<stamp>.pgdump.sha256
Restore listing verified; migration <pre-upgrade-head>
...
==> Stage: image build
#1 [api internal] load build definition from Dockerfile
...
==> Stage: database migration
INFO  [alembic.runtime.migration] Running upgrade <origin> -> <head>
...
Verification passed
Deployment metadata: /var/backups/nexus-intelligence/deploy-<stamp>.json
Deployment log: /var/backups/nexus-intelligence/deploy-<stamp>.log
Known-good release recorded in last-good.json
```

`Verification passed` reports deployment and infrastructure separately from
live data. A collector that has not completed its first cycle is `pending`, not
a failed deployment; a failing provider is a warning and a degraded live state.
Do not retry the deployment to make live data fresher, and do not poll the
provider repeatedly.

If the status command prints anything, stop. Do not stash, reset or clean an
operator checkout to make preflight pass. If the deploy command exits nonzero,
use section 9; do not run it again blindly.

## 6. Configuration-changing release

Use the routine path with these additions:

1. The release handoff lists each new or changed variable with its default,
   accepted range, receiving container and whether Compose forwards it.
2. The operator applies only that delta to the existing protected file. Use the
   editor already trusted for that file; keep `umask 077`.
3. Update [Appendix A](#appendix-a-module-configuration-reference) only if the
   release changed the documented configuration surface.
4. Run preflight before deploying. It validates the activation policy and the
   existing database logins without printing values.
5. Deploy recreates containers, so no separate `docker compose up` is required.

Never replace `.env` from an example file, never rotate a database password as
part of a feature release, and never edit the database role bootstrap for an
existing volume. A password rotation is a separate, documented operator action in
[Appendix A](#atlas-and-maintenance-reference).

A configuration change that disables a collector changes verification semantics.
Record the decision in the release handoff and the production evidence log; do
not edit the protected file solely to silence a warning.

## 7. Database-migration release

Every schema change ships through Alembic; runtime code never creates schema.
The release manifest declares the target migration and the supported upgrade
origins.

1. The manifest `migration` must equal the Alembic head, and `upgrade_from` must
   contain the production origin. A newer or unknown origin fails preflight and
   is not a reason to initialize a new database.
2. `deploy.sh` creates and verifies the backup **before** building or migrating.
   The backup is checksummed and read with `pg_restore -l`.
3. `alembic upgrade head` runs in the one-shot `migrate` service. It is
   idempotent at head and does not repeat an applied revision. The API and
   worker start only after migration succeeds.
4. Migrations are additive where practical and never repeat destructive
   operations. The release handoff states whether the revision is additive or
   destructive and names its downgrade target.
5. Rollback compatibility is enforced from recorded metadata, not guessed. A
   rollback refuses unless the database schema equals the release's recorded
   target schema. See section 10.
6. A destructive downgrade or restore requires an explicit target, a verified
   backup and `--confirm-destructive`. See section 11.

After a migration release, run `alembic check` only through the documented
verification or diagnostics path; do not run ad-hoc schema commands against the
production database. The exact pre-Phase-5 downgrade map is retained in
[Appendix B](#appendix-b-legacy-downgrade-and-restore-reference).

## 8. First-time installation

Skip this section for the existing `/opt/homelab/nexus-intelligence`
installation. The release tooling is written for an existing database and
intentionally fails when the database is not reachable; the first install uses
the commands below. Run them only when authorized to install NEXUS on the
target.

These commands create a new `.env.production` once. Preserve it securely and
reuse it with the production volume. They do not touch an existing `.env`.

```bash
(
  umask 077
  set -o noclobber
  {
    grep '^NEXUS_WORKER_INTERVAL_SECONDS=' .env.production.example
    for role in ADMIN MIGRATOR APP; do
      printf 'NEXUS_DB_%s_PASSWORD=%s\n' "$role" "$(openssl rand -hex 32)"
    done
  } > .env.production
)
```

The worker interval defaults to 60 seconds and accepts 10–3600. Use a consistent
interval across replicas. Build and start the stack:

```bash
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml config --quiet
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml up -d --build --wait --wait-timeout 120
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml ps -a
curl -fsS http://127.0.0.1:8090/healthz
curl -fsS http://127.0.0.1:8090/api/health
curl -fsS http://127.0.0.1:8090/api/ready
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml run --rm --no-deps migrate alembic current
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T worker python -m app.worker --check
```

Expect `migrate` to exit 0; it is a one-shot job. Confirm
`docker compose port web 8080` reports `127.0.0.1:8090` with the same flags.
Configure the basemap and any provider settings from
[Appendix A](#appendix-a-module-configuration-reference), then create the first
backup:

```bash
install -d -m 700 /var/backups/nexus-intelligence
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T db \
  pg_dump -U nexus_admin -d nexus -Fc > /var/backups/nexus-intelligence/first-install-$(date -u +%Y%m%dT%H%M%SZ).pgdump
```

Subsequent releases use `ENV_FILE=.env.production` with the same preflight,
deploy and verify commands. The installation's protected file name does not
change the workflow.

## 9. Failed-deployment recovery

First, stop making changes. Preserve the failure output, the deploy metadata and
a diagnostics report. Rerunning the deployment is not a diagnostic step.

### 9.1 Stop conditions

Stop and collect evidence instead of improvising when:

- the checkout is dirty or the tag does not point at `HEAD`;
- the protected file, volume, project name or loopback port differs from the
  recorded installation;
- the environment preflight fails, either database login fails, a supported
  migration origin is missing, or disk is below the floor;
- the backup is empty, its checksum fails `sha256sum -c`, or `pg_restore -l`
  cannot read it;
- the build fails, or an image revision label does not match `HEAD`;
- the migration exits nonzero or the schema head is not the requested head;
- readiness or the worker heartbeat fails after the startup window;
- a required provider is failing while the release is being presented as
  fully activated;
- a container is unhealthy, restarting repeatedly, or a resource limit is
  clearly exhausted.

Never create a new database or volume to work around a failed preflight. Never
run `docker compose down -v`. Never start an old image against a partially
migrated schema.

### 9.2 Decide the smallest recovery

| Failure | Smallest safe action |
| --- | --- |
| Preflight only; nothing changed | Fix the environment or checkout and rerun preflight |
| Build failed before migration | Inspect the build log; images are unchanged; fix and redeploy |
| Migration failed | Keep API/worker stopped; collect logs; restore the pre-upgrade dump per section 11 |
| Migration succeeded, verification failed | Inspect metadata and logs; application rollback per section 10 is safe because the schema matches the new release |
| Live data is `pending` or a provider is `failing` | Do not roll back a healthy deployment; record the provider state and inspect diagnostics |
| Containers crash after startup | Preserve logs; application rollback, then verify the previous release |
| Database or volume identity is wrong | Stop; recover from backup; do not initialize a new volume |

Pausing collection is the smallest response to a provider or quota problem. It
does not require a schema rollback:

```bash
NEXUS_STORM_ENABLED=false \
NEXUS_SKYLINE_ENABLED=false \
NEXUS_AVIATION_WEATHER_ENABLED=false \
NEXUS_USGS_ENABLED=false \
  docker compose --env-file "$ENV_FILE" -f compose.yaml \
  up -d --no-deps --force-recreate worker
```

Stored data remains readable. Recreate the worker without the overrides to
resume. Do not edit the protected file merely to pause a collector.

`deploy-<stamp>.json` is always written before images or schema change. A failed
deployment records `status: failed`, `failed_stage`, the sanitized error and the
stage history, and never replaces `last-good.json`; the previous release is
still the recorded rollback target. `deploy-<stamp>.log` keeps the sanitized
stdout and stderr from the same attempt.

### 9.3 A failed build replaced the image tags

A build can move `nexus-intelligence-backend:0.1.0` or
`nexus-intelligence-web:0.1.0` to a new image and then fail before migration or
startup. The old containers keep running their original image, but the mutable
tag no longer names it. Do not roll back by tag in that state.

- Preflight prints `NOTICE: application image tags no longer match the running
  containers` and `NOTICE: a previous build replaced the tags ...`. It still
  runs every database login and schema check. It changes nothing.
- The deployment reads each running container's image ID and points
  `prior-release` at that ID. If a `prior-release` image already exists, a retry
  keeps it and never moves it to the newer, unverified image.
- `deploy-<stamp>.json` records the preserved IDs in `previous_images`, and the
  observed state in `recovery.running_images`,
  `recovery.image_tags_at_start` and `recovery.actions`.
- Inspect the failed stage in `deploy-<stamp>.log` before another attempt. A
  retry rebuilds and retries the migration; it does not discard the recovery
  image and does not modify the database by itself.

## 10. Application rollback

Application rollback restores the last known-good release's recorded image IDs.
It is explicit, health-checked and never automatic.

```bash
./scripts/rollback.sh --yes
```

The tool:

1. reads `last-good.json`, written only after a verified deployment;
2. requires the current `compose.yaml` hash to equal the released hash, so an
   unverified configuration change fails closed;
3. requires the database schema to equal the release's recorded target schema;
4. stops `api` and `worker` before swapping images;
5. retags the recorded backend and web image IDs and starts only `api`, `worker`
   and `web` with `--no-deps`, so the one-shot `migrate` service cannot
   re-upgrade the database;
6. checks health, readiness and the worker heartbeat. It does not require
   `/api/release`, because an older image may not expose it.

Legacy metadata without a schema or Compose hash is refused rather than guessed.
If the recorded release predates this tooling, complete one verified deployment
before relying on automatic rollback. If `compose.yaml` changed, inspect the
delta and pass `--allow-compose-change` only after confirming the old images can
start with the current configuration. Do not edit metadata to bypass a guard.

If the database schema is newer than the recorded release, the command fails and
prints the compatible revision. Use section 11 with that exact target. After a
rollback, run the previous release's own acceptance checks; a rollback is not a
verified deployment until those pass.

## 11. Database restoration and schema downgrade

These are destructive operations. Choose one deliberately, with a verified
backup and the previous images present. A backup is not verified until its
checksum and `pg_restore -l` listing pass and it has been rehearsed in an
isolated, disposable PostgreSQL/PostGIS container.

### 11.1 Rehearse the restore

`scripts/restore_rehearsal.sh` never accepts the production volume name. It
creates a unique temporary volume and container, checks the sidecar SHA-256,
restores only the `nexus` schema, verifies the Alembic revision and named row
counts, and then removes its container and volume.

```bash
./scripts/restore_rehearsal.sh /var/backups/nexus-intelligence/nexus-<stamp>.pgdump \
  --expect-migration 0008_storm_alert_intelligence \
  --expect-count nexus.worker_runs=1
```

### 11.2 Schema downgrade through the release tool

```bash
./scripts/rollback.sh --yes \
  --downgrade-to <recorded-compatible-revision> \
  --backup /var/backups/nexus-intelligence/nexus-<stamp>.pgdump \
  --confirm-destructive
```

The target must exactly equal the recorded known-good schema; an arbitrary
target fails closed. The tool verifies the archive checksum and listing, stops
`api` and `worker` **before** downgrading, checks the resulting revision, then
restores the recorded images and starts only the three runtime services. It
does not choose a target automatically, start `migrate`, or run a restore.

### 11.3 Restore data into the existing database

Restoration is manual and only after a rehearsal. Stop consumers first, verify
the checksum, restore into the existing database and start the matching images.
The exact historical command block and the pre-Phase-5 downgrade chain are in
[Appendix B](#appendix-b-legacy-downgrade-and-restore-reference).

Keep the backup until the recovered stack is healthy and its acceptance checks
pass. The database volume, project name, protected file, port 8090 and Tailscale
Serve configuration are unchanged by recovery.

## 12. Verification and module registry

`verify.sh` is read-only. It separates three claims:

- **deployment** — running version, migration, image source and image revision
  labels match the reviewed release;
- **infrastructure** — health, readiness and worker heartbeat pass;
- **live_data** — each module reports `fresh`, `stale`, `pending`, `degraded` or
  `unavailable` from its own provider state.

Deployment and infrastructure must pass. Live data is reported separately: a
newly started collector that has not completed its first scheduled cycle is
`pending`, not a failed deployment. A failing provider is a warning and a
degraded live state. Verification still fails when a module's collection is
explicitly disabled (`--require-activation` semantics) or a required response is
malformed. Live-data claims for acceptance still require the operator's direct
provider comparison in
[PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md) V3–V8.

### 12.1 Current registry

The release manifest's `verification` array is the registry. The tool does not
name modules in `verify()` control flow.

| Name | Kind | Endpoint | Required behavior |
| --- | --- | --- | --- |
| `atlas` | `source_state` | `/api/earthquakes/source` | Source `fresh`; `stale` degrades live data |
| `skyline` | `source_state` | `/api/skyline/source` | Must be enabled; source `fresh`; `stale` degrades |
| `airports` | `collection_present` | `/api/skyline/airports` | At least one airport reference row |
| `storm` | `provider_states` | `/api/storm/providers` | Provider report non-empty; `failing` degrades, `never` is pending |

Supported kinds:

| Kind | Required fields | Behavior |
| --- | --- | --- |
| `source_state` | `name`, `label`, `path` | Reads `state`; optional `require_enabled` refuses a disabled collector |
| `collection_present` | `name`, `label`, `path` | Counts `field` (default `items`); empty is degraded |
| `provider_states` | `name`, `label`, `path` | Reads `field` (default `providers`); classifies failing, pending and attention states |

### 12.2 Add a module without a new deployment procedure

Every future module follows the same checklist:

1. Bump the release manifest `version`, `migration` and `upgrade_from` only when
   the module changes them.
2. Add or update the module's `verification` entry using an existing kind. Use a
   stable lowercase `name`, a human `label`, and a same-origin `/api/` path.
3. Only if the response shape is genuinely new, add one handler to
   `VERIFICATION_HANDLERS` in `scripts/release_tool.py`, add its kind to
   `VERIFICATION_KINDS`, and cover it in `backend/tests/test_release_tool.py`.
4. Document new environment variables in the release handoff,
   `.env.production.example` where appropriate, `compose.yaml` forwarding and
   [Appendix A](#appendix-a-module-configuration-reference).
5. Add the migration through Alembic with its downgrade behavior and update the
   compatibility map.
6. Add deterministic tests that do not depend on public provider uptime.
7. Update this guide only if the *workflow* changed. A new module must not add a
   `deploy-<module>.sh` script.

The routine commands stay `preflight.sh`, `deploy.sh --yes`, `verify.sh` and
`diagnostics.sh` for every module.

## 13. Diagnostics and transfer

```bash
install -d -m 700 /var/backups/nexus-intelligence/diagnostics
./scripts/diagnostics.sh \
  --output-dir /var/backups/nexus-intelligence/diagnostics
sha256sum /var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.*
```

The command writes a sanitized human report and JSON report, both mode 600. It
includes release identity, container health and resources, host memory/load/disk,
database size and revision, worker heartbeat, provider state and request counts,
latest collection times, recent sanitized errors and backup metadata. It excludes
database passwords, API keys, environment-file values, authentication tokens and
Tailscale credentials. Redaction is best-effort: inspect the report before
sharing it.

The development session cannot read `/opt/homelab/...` or `/var/backups/...`.
Transfer the report over an operator-controlled SSH/SCP channel and share only
the transferred files, never the host path as if it were accessible:

```bash
# On the homelab: owner-only permissions.
chmod 600 /var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.*

# From the development machine, into a reviewed local directory:
scp <operator>@<homelab-host>:/var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.txt \
  <local-reviewed-directory>/
scp <operator>@<homelab-host>:/var/backups/nexus-intelligence/diagnostics/nexus-diagnostics-<stamp>.json \
  <local-reviewed-directory>/
```

On Windows, run the same `scp` commands in Git Bash or PowerShell and use a
local path such as `C:/Users/<name>/nexus-evidence/`. Never transfer the
protected environment file, a raw Compose rendering, a database dump or
Tailscale credentials.

## 14. Backups, permissions and retention

- Backups live under `/var/backups/nexus-intelligence`. The directory is mode
  700; archives, checksums and metadata are mode 600.
- Every backup has a `.sha256` sidecar and a `backup-<stamp>.json` record. A
  failed dump or verification removes the partial archive and metadata, so a
  truncated file never looks valid.
- `backup.sh` creates the same verified archive without building or changing
  containers. Use it before any manual schema operation.
- `prune-backups` is a dry run unless `--apply` is given, keeps at least two
  backups, and refuses to delete the latest backup or any archive referenced by
  `last-good.json` or a deployment record.
- The disk floor in preflight reserves room for a backup, two image builds and
  build cache. Do not lower it to pass a check.
- A backup is not a restore. Rehearse section 11 before relying on an archive.

## 15. Why repeated deployments are safe

| Guarantee | Mechanism |
| --- | --- |
| Same release can deploy twice | `alembic upgrade head` is a no-op at head; new images are built from the same commit; preflight accepts the current head |
| Migrations do not repeat destructive work | Alembic records applied revisions; the manifest refuses an unknown or newer origin |
| Existing data and preferences stay intact | The named volume is reused; no command removes it; browser preferences are browser-local |
| Secrets are preserved | The protected file is never rewritten by the tooling; Compose receives only its path |
| Failed deployments do not replace last-good | `last-good.json` is written only after verification; failed metadata is separate |
| A failed build cannot destroy the recovery image | `prior-release` is tagged from running container image IDs; a retry never moves an existing recovery image |
| Failed attempts keep operator evidence | Named stages, streamed sanitized output and a mode-600 `deploy-<stamp>.log` in the protected backup directory |
| Concurrent deployments are prevented | An atomic lock file in the backup directory; rollback takes the same lock |
| Rollback is compatibility-checked | Recorded target schema and Compose hash must match; downgrade target must equal the recorded revision |
| Untracked files cannot enter images | Preflight requires an empty `git status --porcelain --untracked-files=all` |
| A truncated backup is never accepted | Empty check, SHA-256 sidecar and `pg_restore -l` before the archive is exposed |
| Backups and reports stay private | Mode 700 directories and mode 600 files |
| Live-provider failure does not masquerade as a deployment failure | Deployment/infrastructure and live data are reported separately |

Repeated deployment is still an operator action: do not deploy twice to "fix"
live data, do not move a tag, and do not deploy a dirty checkout.

## 16. Maintaining the workflow

- Keep `scripts/release_tool.py` module-independent. Add manifest entries, not
  module-specific branches or scripts.
- Keep the release manifest, Alembic head and `upgrade_from` list synchronized;
  the release test fails if they drift.
- Document every configuration change in the release handoff and Appendix A.
- Keep the deterministic test suite separate from live-provider smoke tests.
- Record executed local checks in [PROGRESS.md](PROGRESS.md).
- After a change to a Dockerfile, Compose security setting or the release
  tooling, run `scripts/rehearse_linux_deploy.sh` from a Linux container with
  the Docker socket. It clones a mode-0600 checkout under `umask 077`, builds
  the real images, runs the runtime users and rehearses the full upgrade and
  restore path. It never uses a production name, volume or port.
- Treat the tags and commits named in the release handoff as immutable.
- Re-read [PRODUCTION_ENVIRONMENT.md](PRODUCTION_ENVIRONMENT.md) before changing
  a port, volume, resource limit or network boundary.

Known limitations: the workflow has been exercised locally with the release-tool
harness and isolated Compose checks, but no deployment, rollback or restore has
run on the production host. Production preflight, backups, provider freshness,
Tailscale access, resource use and a 24–72 hour soak remain outstanding. The
tooling does not provide application authentication, a hard database quota, an
ATLAS retention policy or automatic rollback.

## Appendix A: module configuration reference

The sections below are the current module configuration detail. They are part of
this guide; use the routine, configuration and migration sections above for the
commands that apply them.

### Configure the basemap

The public browser configuration is `frontend/public/map-config.json`. Set `openFreeMapStyle` to an HTTPS style path on `tiles.openfreemap.org` or a same-origin `/data/*.json` OpenFreeMap style. A custom style should use root-relative or absolute asset URLs that stay on one of those origins. Rebuild the web image after editing the file in the checkout. To configure a running installation across image upgrades, mount the replacement JSON read-only at `/usr/share/nginx/html/map-config.json` in the web container and recreate that container. The browser can also select **Local geography** in its display settings. Keep the configuration free of credentials.

### ATLAS and maintenance reference

The ATLAS worker needs outbound HTTPS to `earthquake.usgs.gov`. `NEXUS_USGS_ENABLED` defaults to `true`. The poll interval defaults to `300` seconds and accepts `60` through `86400` via `NEXUS_USGS_INTERVAL_SECONDS`. The request deadline defaults to `8` seconds via `NEXUS_COLLECTOR_TIMEOUT_SECONDS`, and `NEXUS_COLLECTOR_MAX_ATTEMPTS` defaults to `3`. Set `NEXUS_USGS_ENABLED=false` to pause scheduled polls while preserving historical reads. Recreate the API and worker after changing polling settings. The manual CLI is enabled by the development override.

- For an upgrade, use [section 5](#5-routine-feature-release). The deploy command backs up, records the running revision, builds and migrates. New runtime containers require a matching migration revision.
- For a database backup, use `./scripts/backup.sh` ([section 14](#14-backups-permissions-and-retention)). If you must use the raw command, stream the archive to a protected directory with the Compose `pg_dump -Fc` shown in [Appendix B](#appendix-b-legacy-downgrade-and-restore-reference), add a checksum, and rehearse restoration before relying on it. Keep environment secrets in the existing secrets store.
- For a restore rehearsal, use `./scripts/restore_rehearsal.sh` ([section 11.1](#111-rehearse-the-restore)). It creates an isolated project and fresh volume, restores the archive with `pg_restore`, verifies the revision and named counts, and removes its container and volume. Never rehearse against the production volume.
- PostgreSQL bootstrap settings apply only to an empty volume. Rotate an existing login with the database administrator and update the matching environment value before recreating dependent containers. Bound database role passwords are independent.
- Use `docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml logs --tail=100 api worker migrate db web` to diagnose a failed startup. Use `docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml down` to stop the stack while retaining its database.
- Observe container memory and disk use alongside existing services after production starts. The aggregate running-service limit is 1,664 MiB. Keep room for database backups, Docker images, build cache, and host filesystem cache.

### Configure SKYLINE

An upgrade applies the additive `0003_skyline` migration on the existing database volume. Scheduled aircraft collection defaults to disabled. When ready to enable it, set `NEXUS_SKYLINE_ENABLED=true` in the private Compose environment file and recreate the API and worker as part of the normal stack update. The worker requires outbound HTTPS to `api.adsb.lol`. Omit `NEXUS_SKYLINE_API_KEY` for keyless use. If adsb.lol issues a key, store it in the protected Compose environment or existing secrets workflow. Only the worker receives it. Keep the provider key out of the checkout and shared diagnostic output.

| Setting | Default and accepted values |
| --- | --- |
| `NEXUS_SKYLINE_INTERVAL_SECONDS` | 600 seconds per region. Range 120–86,400. |
| `NEXUS_SKYLINE_DAILY_BUDGET` | 350 requests per rolling 24 hours across the installation. Range 1–450. |
| `NEXUS_SKYLINE_RETENTION_DAYS` | Seven days of detailed positions. Range 1–30. |
| `NEXUS_SKYLINE_REGIONS` | Washington and Atlanta. Optional JSON array of 1–8 regions with unique slugs, valid WGS84 coordinates, and integer radii of 1–250 nautical miles. An empty value uses the built-in defaults. |

The worker uses the existing collector timeout and retry settings. Keep the same SKYLINE settings across workers sharing a database. When changing polling frequency or regions, calculate scheduled requests as the region count multiplied by `86400 / interval`. Leave room under the budget for retries and local manual collection. Reducing retention takes effect when the worker next prunes data. Use `/api/skyline/source` and `/api/skyline/regions` to inspect recorded sync, quota and cooldown.

Example environment entry that specifies both default circles:

```dotenv
NEXUS_SKYLINE_REGIONS='[{"slug":"washington-dc","name":"Washington metropolitan area","latitude":38.9072,"longitude":-77.0369,"radius_nm":45},{"slug":"atlanta","name":"Atlanta metropolitan area","latitude":33.749,"longitude":-84.388,"radius_nm":40}]'
```

Local development can manually collect one region, including when periodic polling is paused. The command requires the development Compose override, shares the same ledger and cooldown, and exits nonzero if it cannot collect.

```bash
docker compose -f compose.yaml -f compose.dev.yaml exec -T worker python -m app.worker --collect-now skyline --region washington-dc
```

[SKYLINE API](SKYLINE_API.md) · [Provider policy and attribution](DATA_SOURCES.md#adsblol-aircraft-observations)

Phase 4B uses the Phase 4A API and schema head `0003_skyline`. It adds a frontend build with the `/skyline` route and Overview aircraft overlays. The normal web image build includes the interface. There are no additional settings or services. Use the existing loopback proxy and private HTTPS origin for browser reads. The operator reports an existing Tailscale HTTPS listener on port 8443.

Phase 4B.1 adds browser synchronization and optional client motion. Preferences live in browser storage. Provider polling, credentials, API contracts, schema and Compose services continue to use the Phase 4A configuration. More frequent browser cache reads require API capacity, while provider quotas continue to count worker collection only. Verify the client clock when diagnosing unavailable or immediately expired estimates.

### Configure airport intelligence

Phase 4C is an additive upgrade to schema head `0005_airport_intelligence`. The migration creates new tables and an expression index on the existing aircraft table; it does not rewrite or delete ATLAS or SKYLINE records. The existing `.env`, database volume, roles, Tailscale listener, and project identity remain unchanged. The migration job and runtime roles are applied by the normal Compose startup.

The reference commands below show `.env.production` for a new installation; for the existing `/opt` installation, use the existing `.env` as shown in the authoritative section.

The bundled airport reference extract is installed idempotently on the worker's first aviation-weather poll. No OurAirports download is required at startup. To refresh explicitly:

```bash
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T worker python -m app.aviation.reference --dry-run
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T worker python -m app.aviation.reference
```

`--download` fetches the worldwide CSVs and selects `NEXUS_AIRPORTS`; use it only as an explicit operator action. A failed download leaves stored reference data intact.

| Setting | Default and accepted values |
| --- | --- |
| `NEXUS_AIRPORTS` | `KDCA,KIAD,KBWI,KATL`. Comma-separated 1–12 unique four-character ICAO identifiers, or a JSON list. |
| `NEXUS_AVIATION_WEATHER_ENABLED` | `true`; set `false` to pause METAR/TAF collection while preserving stored reads. |
| `NEXUS_AVIATION_METAR_INTERVAL_SECONDS` | `600`, range 300–86,400. |
| `NEXUS_AVIATION_TAF_INTERVAL_SECONDS` | `1800`, range 600–86,400. |
| `NEXUS_AVIATION_METAR_LOOKBACK_HOURS` | `2`, range 1–12. |
| `NEXUS_AVIATION_METAR_RETENTION_DAYS` | `30`, range 1–90. |
| `NEXUS_AVIATION_TAF_RETENTION_DAYS` | `14`, range 1–90. |
| `NEXUS_AVIATION_METAR_RECENT_MINUTES` | `75`, range 10–360; must be below the stale threshold. |
| `NEXUS_AVIATION_METAR_STALE_MINUTES` | `120`, range 15–720. |
| `NEXUS_AVIATION_WEATHER_DAILY_BUDGET` | `500` local requests per rolling 24 hours, range 1–2,000. |
| `NEXUS_AVIATION_WEATHER_MIN_REQUEST_SECONDS` | `30` seconds between attempts in one collection, range 1–3,600. |
| `NEXUS_AVIATION_WEATHER_TIMEOUT_SECONDS` | `15`, range 3–30. |

The worker needs outbound HTTPS to `aviationweather.gov`. The API and web containers do not. With the four defaults, the normal schedule is 144 METAR plus 48 TAF requests per day, separate from adsb.lol. Retries consume the same local budget. Inspect `/api/skyline/airports/sources` for provider state, missing stations, cooldown, and recent ledger usage.

### Configure STORM

Phase 5A created eleven STORM tables at `0006_storm`. Phase 5B added the radar workspace and tile proxy without a migration. Phase 5C adds `0007_storm_saved_locations`, which introduces saved-location `origin` (`config` or `user`), a constraint, and delete permission for browser-managed rows. Phase 5D adds `0008_storm_alert_intelligence`: official office/references/source/hash/display-priority columns, geometry quality and zone provenance, cached `storm_zones`, and `storm_alert_versions`. The migrations do not rewrite ATLAS, SKYLINE or airport rows. The existing `.env`, database volume, roles, loopback port and project identity remain unchanged.

Set an operator contact in `NEXUS_STORM_USER_AGENT` before enabling collection. The worker needs outbound HTTPS to `api.weather.gov`, `api.open-meteo.com`, `nowcoast.noaa.gov` and `mesonet.agron.iastate.edu`. The web container does not, and the browser never contacts a provider. The API joins `collector_egress` for three bounded purposes: the radar tile proxy, the Phase 5C geocoding/point-forecast routes and the Phase 5E atmospheric field/satellite routes. It needs HTTPS to `geocoding-api.open-meteo.com`, `api.open-meteo.com` and `gibs.earthdata.nasa.gov` for those routes, in addition to the two radar hosts. All route families allowlist their hosts, refuse redirects, cap request size/time and cache in process. The API does not collect scheduled data, and Phase 5E adds no worker schedule.

| Setting | Default and accepted values |
| --- | --- |
| `NEXUS_STORM_ENABLED` | `true`; set `false` to pause all STORM collection while keeping stored reads. |
| `NEXUS_STORM_NWS_ENABLED` | `true`; pauses NWS alerts, stations, observations and forecasts. |
| `NEXUS_STORM_OPEN_METEO_ENABLED` | `true`; pauses Open-Meteo forecasts. |
| `NEXUS_STORM_RASTER_ENABLED` | `true`; pauses radar catalog collection. |
| `NEXUS_STORM_ALERT_INTERVAL_SECONDS` | `180`, range 120–3,600. |
| `NEXUS_STORM_OBSERVATION_INTERVAL_SECONDS` | `600`, range 300–3,600. |
| `NEXUS_STORM_FORECAST_INTERVAL_SECONDS` | `1800`, range 300–21,600. |
| `NEXUS_STORM_RASTER_INTERVAL_SECONDS` | `300`, range 120–3,600. |
| `NEXUS_STORM_STATION_METADATA_INTERVAL_SECONDS` | `86400`, range 3,600–604,800. |
| `NEXUS_STORM_STATIONS` | `KDCA,KIAD,KBWI,KATL`; 1–12 unique identifiers, comma list or JSON list. |
| `NEXUS_STORM_ALERT_AREAS` | `DC,MD,VA,GA`; 1–20 state codes. |
| `NEXUS_STORM_ZONE_FETCH_LIMIT` | `24`; maximum missing official NWS zone boundaries fetched in one alert collection, range 1–100. |
| `NEXUS_STORM_USER_AGENT` | Generic NEXUS string; 20–200 printable characters. Set a contact. |
| `NEXUS_STORM_NWS_DAILY_BUDGET` | `2000` requests per rolling 24 hours. |
| `NEXUS_STORM_SAVED_LOCATION_LIMIT` | `20` browser-added locations, range 1–50; configured locations do not count. |
| `NEXUS_STORM_OPEN_METEO_DAILY_BUDGET` | `1500` requests per rolling 24 hours. |
| `NEXUS_STORM_RASTER_DAILY_BUDGET` | `2000` requests per rolling 24 hours. |
| `NEXUS_STORM_OBSERVATION_RETENTION_DAYS` | `30`, range 1–90. |
| `NEXUS_STORM_FORECAST_RETENTION_DAYS` | `14`, range 1–90. |
| `NEXUS_STORM_ALERT_RETENTION_DAYS` | `180`, range 1–365. |
| `NEXUS_STORM_PROVIDER_LOG_RETENTION_DAYS` | `14`, range 1–90; request-ledger retention. |
| `NEXUS_STORM_RASTER_RETENTION_HOURS` | `48`, range 6–168; catalog metadata only, not image bytes. |
| `NEXUS_STORM_FORECAST_HOURS` | `72`, range 6–168. |
| `NEXUS_STORM_FORECAST_DAYS` | `7`, range 1–16. |
| `NEXUS_STORM_OPEN_METEO_MODEL` | `best_match`; any `[a-z0-9_,-]` model list accepted by the provider. |
| `NEXUS_STORM_ATMOSPHERE_ENABLED` | `true`; disables the atmospheric registry and all atmospheric routes when false. |
| `NEXUS_STORM_ATMOSPHERE_CACHE_SECONDS` | `600`, range 60–3,600; field cache lifetime. |
| `NEXUS_STORM_ATMOSPHERE_STALE_SECONDS` | `21,600`, range 600–86,400; bounded stale field fallback. |
| `NEXUS_STORM_ATMOSPHERE_FORECAST_HOURS` | `24`, range 6–72; hourly values requested per field. |
| `NEXUS_STORM_ATMOSPHERE_MAX_BYTES` | `8,000,000`, range 1,000,000–16,000,000; maximum upstream field response. |
| `NEXUS_STORM_ATMOSPHERE_SATELLITE_CACHE_SECONDS` | `300`, range 60–3,600; GIBS metadata cache lifetime. |
| `NEXUS_STORM_ATMOSPHERE_SATELLITE_FRAME_COUNT` | `24`, range 1–48; published provider frames per satellite product. |

Configured locations come from `NEXUS_STORM_LOCATIONS` (JSON list of slug, name, latitude, longitude, optional timezone and priority, up to eight). The defaults are Washington DC, Dulles, Baltimore and Atlanta. They are stored with `origin: config`; the browser can reorder them but cannot rename or delete them. Locations added in the Storm interface are `origin: user`, can be fully managed, and are capped by `NEXUS_STORM_SAVED_LOCATION_LIMIT` (default 20). The worker refreshes both kinds in priority order, one location per forecast cycle. Collection never uses the national station set.

Run a bounded manual collection and inspect the result:

```bash
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T worker python -m app.worker --collect-now storm --product alerts
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T worker python -m app.worker --collect-now storm --product stations
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T worker python -m app.worker --collect-now storm --product observations
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T worker python -m app.worker --collect-now storm --product forecasts --location washington-dc
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T worker python -m app.worker --collect-now storm --product raster
curl -fsS http://127.0.0.1:8090/api/storm/status
curl -fsS http://127.0.0.1:8090/api/storm/providers
curl -fsS 'http://127.0.0.1:8090/api/storm/forecast?location=washington-dc&limit=3'
```

Manual collection requires `NEXUS_ALLOW_MANUAL_COLLECTION=true` as a shell override on the worker, as with the other collectors. A successful status shows fresh provider rows and zero issues. A `degraded` state names the failing provider and code instead of hiding it.

The Storm browser workspace is at `/storm`. Phase 5B added provider radar imagery and playback; Phase 5C adds location selection, the measured/modeled inspector, hourly and seven-day timelines, coordinated charts, the clustered station layer and saved-location comparison. Phase 5D adds the official alert layer, severe weather console and alert inspector, including zone-derived areas and saved-location intersections. Radar, forecasts and station reads remain same-origin. The only provider calls made by the API are the bounded geocoding and point-forecast routes; browser selection changes do not trigger collection or zone fetching.

### Private HTTPS later

When authorized, configure Tailscale Serve to forward private HTTPS to `http://127.0.0.1:8090` under the tailnet's access controls. Check the existing Serve configuration and reserve a dedicated HTTPS listener if the default port is occupied. The console expects to run at `/` on its origin. Phase 1 stores no user sessions and relies on the host or tailnet access boundary. [Tailscale Serve documentation](https://tailscale.com/docs/reference/tailscale-cli/serve)

## Appendix B: legacy downgrade and restore reference

This appendix preserves the detailed pre-Phase-5 downgrade chain and the manual
restore command block. Those commands assume the earlier manual backup naming
(`latest-backup.env`, `prior-phase4`); current tooling writes
`latest-backup.json` and `prior-release`. Use section 10 or 11 for the guarded
current procedure and do not mix the two naming conventions.

#### Rollback

Keeping the application deployed while stopping weather collection is the smallest rollback. It does not require a schema rollback: set `NEXUS_STORM_ENABLED=false` and `NEXUS_AVIATION_WEATHER_ENABLED=false` for the Compose command and recreate the worker. Stored weather, aircraft and ATLAS data remain readable. Do not edit the protected environment just to pause a collector.

Phase 5E adds no migration, table or worker schedule. Setting `NEXUS_STORM_ATMOSPHERE_ENABLED=false` and recreating the API disables the atmospheric routes while preserving the registry response as `unavailable`; no database downgrade is needed. Removing the API's `gibs.earthdata.nasa.gov` egress also disables satellite tiles, but the field path independently requires `api.open-meteo.com`.

To return to a Phase 5C image, downgrade `0008_storm_alert_intelligence` to `0007_storm_saved_locations`; this removes cached zones, alert versions and the new alert/geometry columns while keeping the alerts, locations, forecasts, observations and radar records. To return to a Phase 5B image, downgrade `0007_storm_saved_locations` to `0006_storm`; this additionally removes the saved-location `origin` column. A schema rollback from `0006_storm` to `0005_airport_intelligence` is different: it drops the eleven STORM tables and their stored weather records. That is only appropriate when returning to a pre-Phase-5A image, and the database backup must be verified first.

For an application rollback, use the image IDs saved in `images-before-$STAMP.txt` and the backup manifest `latest-backup.env`. The database head must match the image's supported Alembic head; never start a Phase 4B image against the Phase 4C schema.

```bash
set -euo pipefail
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
source /var/backups/nexus-intelligence/latest-backup.env
test -s "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump"
docker compose --env-file "$ENV_FILE" -f compose.yaml stop api worker
docker compose --env-file "$ENV_FILE" -f compose.yaml run --rm --no-deps migrate \
  alembic downgrade 0004_skyline_history
docker compose --env-file "$ENV_FILE" -f compose.yaml run --rm --no-deps migrate alembic current
docker image tag nexus-intelligence-backend:prior-phase4 nexus-intelligence-backend:0.1.0
docker image tag nexus-intelligence-web:prior-phase4 nexus-intelligence-web:0.1.0
docker compose --env-file "$ENV_FILE" -f compose.yaml up -d --no-build --force-recreate --wait --wait-timeout 120
```

For a pre-Phase 4B.2 image, use `alembic downgrade 0003_skyline` instead of `0004_skyline_history`. The downgrade removes only the newer Phase 4 tables and indexes; it preserves ATLAS, aircraft history, latest snapshots, and the request ledger. It cannot restore rows that the newer schema created. Re-upgrade later with `alembic upgrade head` and start the matching image.

For a pre-Phase 4 installation, use `alembic downgrade 0002_earthquakes` and the matching pre-Phase 4 image. That removes the Phase 4 schema objects; it does not recreate data, so keep the backup until the old stack is healthy.

If a migration fails, do not run the old image against the partially migrated schema. Stop the API and worker, preserve the failed migration logs, and restore the pre-upgrade dump into the existing database while the stack is stopped:

```bash
set -euo pipefail
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
source /var/backups/nexus-intelligence/latest-backup.env
sha256sum -c "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump.sha256"
docker compose --env-file "$ENV_FILE" -f compose.yaml stop api worker
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db \
  pg_restore -U nexus_admin -d nexus --clean --if-exists --exit-on-error \
  < "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump"
docker image tag nexus-intelligence-backend:prior-phase4 nexus-intelligence-backend:0.1.0
docker image tag nexus-intelligence-web:prior-phase4 nexus-intelligence-web:0.1.0
docker compose --env-file "$ENV_FILE" -f compose.yaml up -d --no-build --force-recreate --wait --wait-timeout 120
```

The database volume, project name, existing `.env`, port `8090`, and Tailscale Serve configuration are unchanged by these commands. Never use `docker compose down -v` or remove the named volume. If the database identity or volume is missing, stop and recover from backup rather than initializing a new volume.

[Airport reference](AIRPORT_REFERENCE.md) · [Aviation weather](AVIATION_WEATHER.md) · [Airport analytics](AIRPORT_ANALYTICS.md)
