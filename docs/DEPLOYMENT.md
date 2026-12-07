# Deployment runbook

## Target

The production target is an HP ENVY with an Intel Core i7-1065G7, 12 GB RAM, 466 GiB filesystem, Wi-Fi, Docker and Compose on Ubuntu Server 26.04 LTS. Use a distinct NEXUS Compose project, checkout, and database volume. The default project is `nexus-intelligence`. The existing Homepage, monitoring, and telemetry stacks have their own projects and networks.

Production publishes only `127.0.0.1:8090`. Keep port 8090 available on the host. PostgreSQL and FastAPI have no host port mappings. Use Docker Engine 28 or newer and Docker Compose 2.24.4 or newer. PostGIS is pinned to the Linux `amd64` image used by the target hardware.

## Prepare and start

Run these commands only when authorized to install NEXUS on the target. Use this first block once to create a production environment file. Preserve it securely while reusing the production volume.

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

The worker interval defaults to 60 seconds and can be set between 10 and 3600 in `.env.production`. Use a consistent interval across replicas. Build and start the stack.

```bash
docker compose --env-file .env.production -f compose.yaml config --quiet
docker compose --env-file .env.production -f compose.yaml up -d --build --wait --wait-timeout 120
docker compose --env-file .env.production -f compose.yaml ps -a
curl -fsS http://127.0.0.1:8090/healthz
curl -fsS http://127.0.0.1:8090/api/health
curl -fsS http://127.0.0.1:8090/api/ready
docker compose --env-file .env.production -f compose.yaml run --rm --no-deps migrate alembic current
docker compose --env-file .env.production -f compose.yaml exec -T worker python -m app.worker --check
```

Expect `migrate` to finish with exit code 0. It is a one-shot job. Confirm that `docker compose port web 8080` reports `127.0.0.1:8090` when called with the same environment and Compose file flags.

## Configure the basemap

The public browser configuration is `frontend/public/map-config.json`. Set `openFreeMapStyle` to an HTTPS style path on `tiles.openfreemap.org` or a same-origin `/data/*.json` OpenFreeMap style. A custom style should use root-relative or absolute asset URLs that stay on one of those origins. Rebuild the web image after editing the file in the checkout. To configure a running installation across image upgrades, mount the replacement JSON read-only at `/usr/share/nginx/html/map-config.json` in the web container and recreate that container. The browser can also select **Local geography** in its display settings. Keep the configuration free of credentials.

## Maintain and recover

The ATLAS worker needs outbound HTTPS to `earthquake.usgs.gov`. `NEXUS_USGS_ENABLED` defaults to `true`. The poll interval defaults to `300` seconds and accepts `60` through `86400` via `NEXUS_USGS_INTERVAL_SECONDS`. The request deadline defaults to `8` seconds via `NEXUS_COLLECTOR_TIMEOUT_SECONDS`, and `NEXUS_COLLECTOR_MAX_ATTEMPTS` defaults to `3`. Set `NEXUS_USGS_ENABLED=false` to pause scheduled polls while preserving historical reads. Recreate the API and worker after changing polling settings. The manual CLI is enabled by the development override.

- For an upgrade, back up the database and record the running revision. Update the checkout, then run the same build and startup commands. New runtime containers require a matching migration revision.
- For a database backup, stream the archive to a protected directory with `docker compose --env-file .env.production -f compose.yaml exec -T db pg_dump -U nexus_admin -d nexus -Fc > nexus.pgdump`. Keep the environment secrets in your existing secrets store. Rehearse restoration in a separate local Compose project before using a backup for recovery.
- For a restore rehearsal, create an isolated project and fresh volume with the same pinned image version. Start only its `db` service so it bootstraps the roles, then feed the archive into `pg_restore -U nexus_admin -d nexus --clean --if-exists --exit-on-error` inside that `db` service. Verify the restored revision and readiness before promoting a recovered database.
- PostgreSQL bootstrap settings apply only to an empty volume. Rotate an existing login with the database administrator and update the matching environment value before recreating dependent containers. Bound database role passwords are independent.
- Use `docker compose --env-file .env.production -f compose.yaml logs --tail=100 api worker migrate db web` to diagnose a failed startup. Use `docker compose --env-file .env.production -f compose.yaml down` to stop the stack while retaining its database.
- Observe container memory and disk use alongside existing services after production starts. The aggregate running-service limit is 1,664 MiB. Keep room for database backups, Docker images, build cache, and host filesystem cache.

## Private HTTPS later

When authorized, configure Tailscale Serve to forward private HTTPS to `http://127.0.0.1:8090` under the tailnet's access controls. Check the existing Serve configuration and reserve a dedicated HTTPS listener if the default port is occupied. The console expects to run at `/` on its origin. Phase 1 stores no user sessions and relies on the host or tailnet access boundary. [Tailscale Serve documentation](https://tailscale.com/docs/reference/tailscale-cli/serve)
