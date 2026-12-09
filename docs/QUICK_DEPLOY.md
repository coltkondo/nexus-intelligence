# Quick deploy

Minimum commands for an ordinary NEXUS Intelligence release on the existing
installation. The full procedure, scenarios and recovery rules are in
[DEPLOYMENT.md](DEPLOYMENT.md). If anything below differs from the host, stop
and read the full guide instead of improvising.

Assumptions: host `homelab`, checkout `/opt/homelab/nexus-intelligence`,
protected file `.env`, Compose project `nexus-intelligence`, volume
`nexus-intelligence_postgres`, loopback port `8090`, and a reviewed release tag
published to the Git remote.

## Routine release

```bash
ssh homelab
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
RELEASE_TAG=release-YYYY-MM-DD.N
umask 077

# 1. Confirm nothing local would enter the build.
git status --porcelain --untracked-files=all

# 2. Retrieve the exact reviewed release.
git fetch --tags --prune origin
git switch --detach "$RELEASE_TAG"
git rev-parse HEAD
git rev-parse "${RELEASE_TAG}^{commit}"

# 3. Validate without changing anything.
./scripts/preflight.sh --expect-tag "$RELEASE_TAG"

# 4. Back up, build, migrate, start and verify.
./scripts/deploy.sh --yes --expect-tag "$RELEASE_TAG"

# 5. Verify independently.
./scripts/verify.sh --wait-seconds 180
curl -fsS http://127.0.0.1:8090/api/release
```

`umask 077` is required and is not a problem for the images: the backend
normalizes `/app/app`, `/app/migrations`, `/app/alembic.ini` and `/app/.venv`,
and the web image copies `nginx.conf` and the compiled assets with explicit
readable modes. Do not chmod the checkout and do not relax the umask. On a
**new** volume only, make the database role bootstrap readable once:
`chmod 0644 infra/postgres/30-nexus-roles.sh`. An existing volume ignores it.

The two `rev-parse` values must match and `git status` must print nothing. The
deploy command must exit 0, print a named stage before each operation, and end
with `Verification passed`, `Deployment log:` and
`Known-good release recorded in last-good.json`. Build, migration and startup
output is streamed and also stored in `deploy-<stamp>.log` under the protected
backup directory. Then perform the browser and
live-data acceptance checks in
[PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md) through the existing
Tailscale origin.

## If something fails

```bash
./scripts/diagnostics.sh --output-dir /var/backups/nexus-intelligence/diagnostics
```

Do not rerun the deployment, downgrade the schema, restore a backup or remove a
volume to make an error disappear. Read the failed stage and the last lines of
`deploy-<stamp>.log`, preserve the output, and follow
[DEPLOYMENT.md section 9](DEPLOYMENT.md#9-failed-deployment-recovery). A failed
build can move the `0.1.0` tags while the old containers keep running; the
tooling then preserves the running image IDs as `prior-release` and a retry does
not overwrite them.

| Need | Command | Full detail |
| --- | --- | --- |
| Backup only | `./scripts/backup.sh` | [Backups](DEPLOYMENT.md#14-backups-permissions-and-retention) |
| Previous application release | `./scripts/rollback.sh --yes` | [Application rollback](DEPLOYMENT.md#10-application-rollback) |
| Schema downgrade | explicit backup and `--downgrade-to ... --confirm-destructive` | [Database restoration](DEPLOYMENT.md#11-database-restoration-and-schema-downgrade) |
| First installation | new-install block with `.env.production` | [First-time installation](DEPLOYMENT.md#8-first-time-installation) |
| Configuration change | apply the documented delta, then deploy | [Configuration release](DEPLOYMENT.md#6-configuration-changing-release) |
| New migration | backup and migration checks run inside deploy | [Migration release](DEPLOYMENT.md#7-database-migration-release) |

Never run `docker compose down -v`, never remove
`nexus-intelligence_postgres`, and never create a replacement environment file.
