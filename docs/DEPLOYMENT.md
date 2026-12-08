# Deployment runbook

Production context is recorded in [PRODUCTION_ENVIRONMENT.md](PRODUCTION_ENVIRONMENT.md).
Run the operator checks and record their evidence with
[PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md). Release packages follow
[RELEASE_HANDOFF.md](RELEASE_HANDOFF.md). This runbook remains authoritative for
the install, upgrade, backup and rollback commands.

## Target

The production target is an HP ENVY with an Intel Core i7-1065G7, 12 GB RAM, 466 GiB filesystem, Wi-Fi, Docker and Compose on Ubuntu Server 26.04 LTS. Use a distinct NEXUS Compose project, checkout, and database volume. The default project is `nexus-intelligence`. The existing Homepage, monitoring, and telemetry stacks have their own projects and networks.

Production publishes only `127.0.0.1:8090`. Keep port 8090 available on the host. PostgreSQL and FastAPI have no host port mappings. Use Docker Engine 28 or newer and Docker Compose 2.24.4 or newer. PostGIS is pinned to the Linux `amd64` image used by the target hardware.

## Prepare and start (new installation)

These commands create a new `.env.production` for a new installation. For the existing `/opt/homelab/nexus-intelligence` installation, skip to the authoritative section below; it uses the existing `.env` and never recreates it. Before running any generic command below on an existing installation, export `ENV_FILE=.env`; the generic examples default to `.env.production` for a new installation.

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
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml config --quiet
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml up -d --build --wait --wait-timeout 120
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml ps -a
curl -fsS http://127.0.0.1:8090/healthz
curl -fsS http://127.0.0.1:8090/api/health
curl -fsS http://127.0.0.1:8090/api/ready
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml run --rm --no-deps migrate alembic current
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T worker python -m app.worker --check
```

Expect `migrate` to finish with exit code 0. It is a one-shot job. Confirm that `docker compose port web 8080` reports `127.0.0.1:8090` when called with the same environment and Compose file flags.

## Configure the basemap

The public browser configuration is `frontend/public/map-config.json`. Set `openFreeMapStyle` to an HTTPS style path on `tiles.openfreemap.org` or a same-origin `/data/*.json` OpenFreeMap style. A custom style should use root-relative or absolute asset URLs that stay on one of those origins. Rebuild the web image after editing the file in the checkout. To configure a running installation across image upgrades, mount the replacement JSON read-only at `/usr/share/nginx/html/map-config.json` in the web container and recreate that container. The browser can also select **Local geography** in its display settings. Keep the configuration free of credentials.

## Maintain and recover

The ATLAS worker needs outbound HTTPS to `earthquake.usgs.gov`. `NEXUS_USGS_ENABLED` defaults to `true`. The poll interval defaults to `300` seconds and accepts `60` through `86400` via `NEXUS_USGS_INTERVAL_SECONDS`. The request deadline defaults to `8` seconds via `NEXUS_COLLECTOR_TIMEOUT_SECONDS`, and `NEXUS_COLLECTOR_MAX_ATTEMPTS` defaults to `3`. Set `NEXUS_USGS_ENABLED=false` to pause scheduled polls while preserving historical reads. Recreate the API and worker after changing polling settings. The manual CLI is enabled by the development override.

- For an upgrade, back up the database and record the running revision. Update the checkout, then run the same build and startup commands. New runtime containers require a matching migration revision.
- For a database backup, stream the archive to a protected directory with `docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml exec -T db pg_dump -U nexus_admin -d nexus -Fc > nexus.pgdump`. Keep the environment secrets in your existing secrets store. Rehearse restoration in a separate local Compose project before using a backup for recovery.
- For a restore rehearsal, create an isolated project and fresh volume with the same pinned image version. Start only its `db` service so it bootstraps the roles, then feed the archive into `pg_restore -U nexus_admin -d nexus --clean --if-exists --exit-on-error` inside that `db` service. Verify the restored revision and readiness before promoting a recovered database.
- PostgreSQL bootstrap settings apply only to an empty volume. Rotate an existing login with the database administrator and update the matching environment value before recreating dependent containers. Bound database role passwords are independent.
- Use `docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml logs --tail=100 api worker migrate db web` to diagnose a failed startup. Use `docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml down` to stop the stack while retaining its database.
- Observe container memory and disk use alongside existing services after production starts. The aggregate running-service limit is 1,664 MiB. Keep room for database backups, Docker images, build cache, and host filesystem cache.

## Configure SKYLINE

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

## Configure airport intelligence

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

## Configure STORM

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

### Incremental upgrade (new-install summary)

For the existing `/opt/homelab/nexus-intelligence` installation, use the authoritative procedure below. It reads the existing `.env` and adds fail-closed checks that this summary omits. The commands in this summary retain `.env.production` for a new install.

1. Back up the database and record `alembic current` while the current stack is healthy.
2. Update the checkout and keep the existing environment file (`.env`, or `.env.production` if that is what this installation already uses) unchanged.
3. Build the images, start the stack, and wait for `migrate` to finish at `0008_storm_alert_intelligence`; the API and worker start only after the migration succeeds.
4. Run `alembic check` in the migrate service and confirm `/api/ready` returns 200.
5. Install/verify reference records, then inspect `/api/skyline/airports` and `/api/skyline/airports/sources`. Weather collection starts independently of aircraft collection; set `NEXUS_AVIATION_WEATHER_ENABLED=false` first if a staged rollout is preferred.
6. Open `/skyline/airports` through the existing private HTTPS origin and verify the airport list, a detail workspace, and the radar route.

```bash
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml build
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml up -d --wait --wait-timeout 120
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml run --rm --no-deps migrate alembic current
docker compose --env-file "${ENV_FILE:-.env.production}" -f compose.yaml run --rm --no-deps migrate alembic check
curl -fsS http://127.0.0.1:8090/api/ready
```

### Production upgrade at `/opt/homelab/nexus-intelligence`

This is the authoritative incremental procedure for the existing installation. Run it from the existing checkout, with the existing `.env`, database volume, Compose project name, loopback port `8090`, and Tailscale HTTPS listener on `8443`. Do not create a new environment file, run `docker compose down -v`, remove the volume, or rerun the role bootstrap on the existing volume.

```bash
set -euo pipefail
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
umask 077
test -f "$ENV_FILE"
python3 scripts/check_production_env.py "$ENV_FILE"
docker compose --env-file "$ENV_FILE" -f compose.yaml config --quiet
docker compose --env-file "$ENV_FILE" -f compose.yaml ps
test "$(docker compose --env-file "$ENV_FILE" -f compose.yaml port web 8080)" = "127.0.0.1:8090"
docker volume inspect nexus-intelligence_postgres >/dev/null
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db sh -c 'PGPASSWORD="$NEXUS_DB_APP_PASSWORD" psql -h 127.0.0.1 -U nexus_app -d nexus -Atc "select 1"'
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db sh -c 'PGPASSWORD="$NEXUS_DB_MIGRATOR_PASSWORD" psql -h 127.0.0.1 -U nexus_migrator -d nexus -Atc "select 1"'
```

The `port` check must report `127.0.0.1:8090`; the volume check must find the existing named volume. Stop if the password preflight fails, the project is not `nexus-intelligence`, or the port mapping differs. A failing preflight is an environment/credentials issue, not a reason to initialize a new database. If this checkout's existing protected file has a different name (for example `.env.production`), point `ENV_FILE` at that existing file; never create a replacement or copy credentials into a new file.

Take a backup and save the pre-upgrade image IDs before building. This makes rollback independent of the new image tag overwriting `0.1.0`.

```bash
set -euo pipefail
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
umask 077
install -d -m 700 /var/backups/nexus-intelligence
test -z "$(git status --porcelain --untracked-files=no)" || { echo "STOP: commit or revert tracked changes before deployment"; exit 1; }
git rev-parse HEAD > /var/backups/nexus-intelligence/revision.txt
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db \
  pg_dump -U nexus_admin -d nexus -Fc > "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump"
sha256sum "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump" > "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump.sha256"
test -s "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump"
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db \
  pg_restore -l < "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump" > /dev/null
sha256sum -c "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump.sha256"
printf 'STAMP=%s\n' "$STAMP" > /var/backups/nexus-intelligence/latest-backup.env
docker compose --env-file "$ENV_FILE" -f compose.yaml run --rm --no-deps migrate alembic current \
  > "/var/backups/nexus-intelligence/alembic-before-$STAMP.txt"
backend_id=$(docker image inspect nexus-intelligence-backend:0.1.0 --format '{{.Id}}')
web_id=$(docker image inspect nexus-intelligence-web:0.1.0 --format '{{.Id}}')
printf '%s\n' "$backend_id" "$web_id" > "/var/backups/nexus-intelligence/images-before-$STAMP.txt"
test -n "$backend_id" && test -n "$web_id"
docker image tag "$backend_id" nexus-intelligence-backend:prior-phase4
docker image tag "$web_id" nexus-intelligence-web:prior-phase4
```

Update only the checkout, not the protected environment or volume. Build the current `api` and `web` images, then let the one-shot `migrate` job finish before the API and worker start.

```bash
set -euo pipefail
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
docker compose --env-file "$ENV_FILE" -f compose.yaml build api web
docker compose --env-file "$ENV_FILE" -f compose.yaml up -d --wait --wait-timeout 180
docker compose --env-file "$ENV_FILE" -f compose.yaml ps -a
docker compose --env-file "$ENV_FILE" -f compose.yaml run --rm --no-deps migrate alembic current
docker compose --env-file "$ENV_FILE" -f compose.yaml run --rm --no-deps migrate alembic check
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T worker python -m app.worker --check
curl -fsS http://127.0.0.1:8090/api/ready
curl -fsS http://127.0.0.1:8090/api/storm/status
curl -fsS http://127.0.0.1:8090/api/storm/providers
curl -fsS http://127.0.0.1:8090/api/skyline/airports/sources
```

Expect `0008_storm_alert_intelligence (head)`, `No new upgrade operations detected`, a fresh worker heartbeat, and HTTP 200. Confirm that `/api/storm/status` reports `state: ok`, four stations and nine fresh provider rows before testing the aviation UI through the existing private origin:

```bash
set -euo pipefail
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T worker \
  python -m app.aviation.reference --dry-run
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T worker \
  python -m app.aviation.reference
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8090/skyline/airports
ss -ltnp | grep ':8443'   # confirm the existing Tailscale Serve listener; do not reconfigure it
tailscale serve status     # inspect only
```

The browser URL is the existing Tailscale HTTPS origin on port `8443`, followed by `/skyline/airports`. Verify the four configured airports, one detail view, runway geometry, forecast, traffic, and sources. Do not edit the existing environment file merely to stage collection; a shell override for one command is sufficient.

### Rollback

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

## Release tooling

The Phase 5H wrappers implement the same guarded sequence as the authoritative
upgrade section above. They are intended for the existing checkout and database
volume; they do not create secrets, initialize a database or remove a volume.
The full command-by-command handoff is
[PHASE_5H_OPERATOR_HANDOFF.md](PHASE_5H_OPERATOR_HANDOFF.md).

The host must provide `python3` 3.11 or newer, `docker`, `git` and `curl`.
Run from `/opt/homelab/nexus-intelligence` with the existing protected file and
project name:

```bash
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE="${ENV_FILE:-.env}"
./scripts/preflight.sh
./scripts/deploy.sh --yes
./scripts/verify.sh --wait-seconds 180
```

`preflight.sh` is read-only and checks the release manifest, clean tracked
checkout, protected environment, Docker daemon, Compose rendering, loopback port
mapping, named database volume, 15,360 MiB disk floor, both database logins and
the current migration. A supported older migration is accepted as an upgrade
origin; an unknown or newer migration is refused.

`deploy.sh --yes` performs a verified `pg_dump -Fc` backup, tags the existing
images as `prior-release`, builds `api` and `web` with the reviewed commit and
build date, runs `alembic upgrade head`, starts the stack with a readiness wait,
and runs live verification. It stops on failure and does not automatically
downgrade or restore.

`verify.sh` is read-only and fails if the release identity, ATLAS, SKYLINE,
airport list, STORM provider state or worker heartbeat is not acceptable. A
collector intentionally paused is not reported as a fully verified release.

`backup.sh` creates the same verified archive without building or changing
containers. `diagnostics.sh` writes a sanitized human report and JSON file:

```bash
install -d -m 700 /var/backups/nexus-intelligence/diagnostics
./scripts/diagnostics.sh --output-dir /var/backups/nexus-intelligence/diagnostics
```

App-only rollback uses the recorded image IDs and health-checks the resulting
stack:

```bash
./scripts/rollback.sh --yes
```

A schema downgrade is separate, destructive, and requires the verified backup
and explicit confirmation:

```bash
./scripts/rollback.sh --yes \
  --downgrade-to 0007_storm_saved_locations \
  --backup /var/backups/nexus-intelligence/nexus-<stamp>.pgdump \
  --confirm-destructive
```

The tool checks the archive checksum and `pg_restore -l` before downgrading. It
never chooses a downgrade target automatically, and it never deletes the
PostgreSQL volume. For a failed migration, use the restore procedure above
rather than starting an old image against a partially migrated schema.

All wrappers call `scripts/release_tool.py`. Environment overrides are
`NEXUS_ENV_FILE`, `NEXUS_COMPOSE_PROJECT`, `NEXUS_DB_VOLUME`, `NEXUS_PORT`,
`NEXUS_BACKUP_DIR`, `NEXUS_MIN_FREE_MIB` and `NEXUS_PYTHON_BIN`; the operator
exports `ENV_FILE` and `COMPOSE_PROJECT_NAME` above and the tool reads those
existing names. Backups and metadata default to
`/var/backups/nexus-intelligence`. No command prints environment-file values or
database passwords.

## Private HTTPS later

When authorized, configure Tailscale Serve to forward private HTTPS to `http://127.0.0.1:8090` under the tailnet's access controls. Check the existing Serve configuration and reserve a dedicated HTTPS listener if the default port is occupied. The console expects to run at `/` on its origin. Phase 1 stores no user sessions and relies on the host or tailnet access boundary. [Tailscale Serve documentation](https://tailscale.com/docs/reference/tailscale-cli/serve)
