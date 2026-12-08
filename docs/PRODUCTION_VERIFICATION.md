# Production verification

Operator procedure and evidence standard for verifying a NEXUS deployment on
the private homelab. **No command in this document has been executed by a
development session against production.** Production evidence exists only when
the operator supplies the command output, log or browser observation.

Last reviewed: 2026-12-08.

Related: [production environment](PRODUCTION_ENVIRONMENT.md),
[development workflow](DEVELOPMENT_WORKFLOW.md),
[release handoff](RELEASE_HANDOFF.md),
[production deployment guide](DEPLOYMENT.md), [quick deploy](QUICK_DEPLOY.md).

## 1. Purpose

Local tests prove that the release candidate works on the development host.
They do not prove that:

- the production checkout is the intended revision;
- the existing environment file and database volume are intact;
- the migration ran on the production database;
- live providers are reachable from the homelab;
- the browser renders through the real private HTTPS origin;
- the host has enough memory and disk for continuous operation.

This procedure closes that gap with reproducible checks and recorded evidence.

## 2. Evidence standard

| Status | Meaning |
| --- | --- |
| **Pass** | The operator ran the command or inspection, and the observed result met the stated expectation. |
| **Fail** | The observed result did not meet the expectation. Record the exact failure. |
| **Blocked** | The check could not run because of missing authorization, access, provider condition or prerequisite. |
| **Not run** | The check was skipped. State why. |
| **Unknown** | No evidence was supplied. |

Every record also names its source:

- operator-observed command output;
- application log;
- browser inspection;
- provider response;
- database query.

A status code, a running container or a successful build is not by itself a
Pass for live data.

## 3. Recording rules

- Record the UTC date and time, commit revision, operator and host.
- Include the command and its exit status.
- Include the observed values that matter: counts, timestamps, states, units
  and error codes.
- Trim repetitive output but do not paraphrase it into a different claim.
- Never include passwords, API keys, session tokens or the contents of the
  protected environment file.
- Do not paste a complete `docker compose config`; it can contain secrets.
- Record a failure with its first useful error, not a later cascade.
- Keep production evidence in the operator's own record and, when asked to
  update the repository, append a sanitized entry under section 9.

## 4. Authorization and preconditions

Before starting:

- [ ] The operator authorized the deployment and verification window.
- [ ] A reviewed commit or tag exists for the release.
- [ ] The database backup and image IDs are recorded.
- [ ] The existing environment file is present and unmodified.
- [ ] The existing `nexus-intelligence_postgres` volume is present.
- [ ] Port `127.0.0.1:8090` is reserved for NEXUS.
- [ ] The Tailscale Serve listener on 8443 is known and will not be
      reconfigured by these checks.
- [ ] The maintenance window accounts for the migration and a possible
      rollback.

Stop if any precondition fails. Do not initialize a new database or volume to
work around a preflight failure.

## 5. Verification stages

**Diagnostics transfer:** FreeBuff runs in the development environment and
cannot read production paths such as `/opt/homelab/nexus-intelligence` or
`/var/backups/nexus-intelligence`. The operator must transfer reviewed,
sanitized reports with an operator-controlled SSH/SCP path. See the transfer
commands in
[PHASE_5H_OPERATOR_HANDOFF.md](PHASE_5H_OPERATOR_HANDOFF.md#5-collect-and-transfer-diagnostics).
Sanitization is best-effort; inspect before sharing.

Run from the existing checkout:

```bash
cd /opt/homelab/nexus-intelligence
export COMPOSE_PROJECT_NAME=nexus-intelligence
export ENV_FILE=.env
umask 077
```

If the installation's protected file has a different existing name, point
`ENV_FILE` at it. Never create a replacement or copy credentials.

### V0 — Release identity

```bash
git rev-parse HEAD
git status --porcelain --untracked-files=all
docker image inspect nexus-intelligence-backend:0.1.0 --format '{{.Id}}'
docker image inspect nexus-intelligence-web:0.1.0 --format '{{.Id}}'
docker image inspect nexus-intelligence-backend:0.1.0 \
  --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}'
docker image inspect nexus-intelligence-web:0.1.0 \
  --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}'
./scripts/preflight.sh
curl -fsS http://127.0.0.1:8090/api/release
```

Expected: a clean tracked **and untracked** tree, the intended revision, image
IDs matching the handoff, both image revision labels equal to the intended
commit, all preflight `PASS` lines, and a release response whose version,
migration, commit and `source=image` match the handoff. Preflight may print an
upgrade path for a supported older migration. Record the release JSON without
environment values.

The release-tooling sequence is documented in
[PHASE_5H_OPERATOR_HANDOFF.md](PHASE_5H_OPERATOR_HANDOFF.md). It is prepared and
locally tested; it has not been run against production.

### V1 — Host and stack preflight

```bash
uname -a
nproc
free -h
df -h /var/lib/docker /opt/homelab/nexus-intelligence
docker version --format '{{.Server.Version}}'
docker compose version
timedatectl

python3 scripts/check_production_env.py "$ENV_FILE" --require-activation
docker compose --env-file "$ENV_FILE" -f compose.yaml config --quiet
docker compose --env-file "$ENV_FILE" -f compose.yaml ps
test "$(docker compose --env-file "$ENV_FILE" -f compose.yaml port web 8080)" = "127.0.0.1:8090"
docker volume inspect nexus-intelligence_postgres >/dev/null
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db sh -c 'PGPASSWORD="$NEXUS_DB_APP_PASSWORD" psql -h 127.0.0.1 -U nexus_app -d nexus -Atc "select 1"'
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db sh -c 'PGPASSWORD="$NEXUS_DB_MIGRATOR_PASSWORD" psql -h 127.0.0.1 -U nexus_migrator -d nexus -Atc "select 1"'
```

Expected:

- `check_production_env.py --require-activation` exits 0 without printing
  values, and reports any collector flag that is absent or disabled;
- Compose rendering is silent;
- the web port is exactly `127.0.0.1:8090`;
- the named volume exists;
- both role logins return `1`.

A missing volume or a different port is a stop condition.

### V2 — Migration, readiness and worker

```bash
docker compose --env-file "$ENV_FILE" -f compose.yaml run --rm --no-deps migrate alembic current
docker compose --env-file "$ENV_FILE" -f compose.yaml run --rm --no-deps migrate alembic check
curl -fsS http://127.0.0.1:8090/healthz
curl -fsS http://127.0.0.1:8090/api/health
curl -fsS http://127.0.0.1:8090/api/ready
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T worker python -m app.worker --check
./scripts/verify.sh --wait-seconds 180
docker compose --env-file "$ENV_FILE" -f compose.yaml logs --tail=100 api worker migrate
```

Expected:

- `0008_storm_alert_intelligence (head)` for the 2026-12-08 release; a later
  release must use the head named in its handoff;
- `No new upgrade operations detected`;
- readiness returns `{"status":"ready"}`;
- the worker check reports a fresh heartbeat;
- `verify.sh` prints a verified `deployment`/`infrastructure` section and a
  separate `live_data` status (`fresh`, `pending`, `degraded` or `unavailable`);
- no traceback or repeated provider failure in the logs.

A version other than the release head is a stop condition. A provider that has
not completed its first collection is **pending**, not a failed deployment. Do
not restart the stack or repeatedly query the provider to force it fresh. Live
data is fully activated only after a successful post-deployment collection; a
healthy `/api/health` response does not prove that.

### V3 — ATLAS / USGS

```bash
curl -fsS http://127.0.0.1:8090/api/earthquakes/source
curl -fsS 'http://127.0.0.1:8090/api/earthquakes?limit=5'
curl -fsS 'http://127.0.0.1:8090/api/earthquakes/summary'
curl -fsS 'http://127.0.0.1:8090/api/earthquakes/geojson?limit=200'
```

Record:

- source state and last successful collection;
- stored observation count;
- newest observation time and magnitude;
- summary counts and window;
- GeoJSON feature count and longitude/latitude order.

Expected: a fresh source state, stored observations and timestamps consistent
with the USGS feed. An empty archive immediately after a fresh install is
`Not run`, not a Pass.

### V4 — SKYLINE / aircraft

```bash
curl -fsS http://127.0.0.1:8090/api/skyline/source
curl -fsS http://127.0.0.1:8090/api/skyline/regions
curl -fsS 'http://127.0.0.1:8090/api/skyline/aircraft?limit=10'
curl -fsS http://127.0.0.1:8090/api/skyline/summary
```

Record:

- enabled state, quota used, cooldown and next request time;
- monitored regions and their last successful snapshots;
- aircraft count and newest observation;
- summary snapshot time.

Expected when enabled: a fresh snapshot and non-zero positions in at least one
region. If `NEXUS_SKYLINE_ENABLED=false`, record `Blocked` or `Not run` for
aviation and do not mark SKYLINE verified.

### V5 — Airport intelligence

```bash
curl -fsS http://127.0.0.1:8090/api/skyline/airports
curl -fsS http://127.0.0.1:8090/api/skyline/airports/sources
curl -fsS http://127.0.0.1:8090/api/skyline/airports/KDCA
curl -fsS http://127.0.0.1:8090/api/skyline/airports/KDCA/weather
curl -fsS http://127.0.0.1:8090/api/skyline/airports/KDCA/forecast
curl -fsS http://127.0.0.1:8090/api/skyline/airports/KDCA/runways
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T worker python -m app.aviation.reference --dry-run
```

Expected:

- four configured airports in the list;
- source health without a missing-station list;
- a current METAR and a TAF for KDCA, with UTC times and units;
- published runway geometry without invented widths;
- reference provenance and the expected runway count (three for KDCA).

A stale observation is acceptable when the provider has not published a newer
one; record the age and the stale flag rather than treating it as a failure.

### V6 — STORM live data

```bash
curl -fsS http://127.0.0.1:8090/api/storm/status
curl -fsS http://127.0.0.1:8090/api/storm/providers
curl -fsS 'http://127.0.0.1:8090/api/storm/alerts?lifecycle=active&limit=20'
curl -fsS 'http://127.0.0.1:8090/api/storm/radar/frames?limit=2'
curl -fsS http://127.0.0.1:8090/api/storm/locations/summaries
curl -fsS 'http://127.0.0.1:8090/api/storm/forecast?location=washington-dc&limit=3'
curl -fsS http://127.0.0.1:8090/api/storm/atmosphere/layers
curl -fsS 'http://127.0.0.1:8090/api/storm/atmosphere/field?bbox=-125,24,-66,50&quality=balanced'
curl -fsS http://127.0.0.1:8090/api/storm/atmosphere/satellite
curl -fsS http://127.0.0.1:8090/api/storm/overview
```

Expected:

- `state=ok` and `partial=false` after the first successful collection cycle;
- fresh rows for NWS alerts, observations and forecasts, Open-Meteo, nowCOAST
  and IEM;
- active alerts consistent with the upstream NWS scope;
- the expected stored radar products (seven in the verified baseline), at most
  two frames per product at `limit=2`, with `truncated=true` when more frames
  exist;
- four configured saved locations plus any operator-added rows;
- atmosphere registry with sampled fields and satellite products;
- a sampled field with real values and explicit resolution;
- satellite metadata with real provider times;
- Overview counts that match the underlying reads.

Compare at least one stored station observation with the upstream NWS
observation, and one stored alert with the upstream alert feed. Record the exact
values and timestamps. This is the evidence that the deployment is using live
data rather than fixtures.

### V7 — Browser routes and live tiles

Open the private origin in a browser and verify:

| Route | Check |
| --- | --- |
| `/` | Overview map, ATLAS events and STORM summary render; no console errors. |
| `/atlas` | Filters, statistics and event selection work with stored USGS data. |
| `/skyline` | Radar, aircraft table, region counts and inspector render with live positions. |
| `/skyline/airports` | Four airports, comparison and source health render. |
| `/skyline/airports/KDCA` | Reference, weather, forecast, runways, traffic and sources render. |
| `/storm` | Radar playback, alerts, saved locations and inspector render. |
| STORM Atmosphere | A real field and satellite image render with separate timestamps. |
| Cross-module | An aircraft and an airport open the STORM context and link back. |

Also record:

- the browser console has no page errors;
- the network panel shows no direct requests to NWS, Open-Meteo, nowCOAST, IEM,
  GIBS, USGS, adsb.lol or AWC; OpenFreeMap basemap requests are expected;
- one radar tile returns `image/png` with `X-Radar-Frame`;
- one satellite tile returns `image/png` with `X-Satellite-Time`;
- mobile layout has no page-level horizontal overflow.

The direct tile URLs are the ones the map requests. Copy the URL, status,
content type and provider-time header into the record. Do not guess tile
coordinates that the product may not cover.

### V8 — Remote access through Tailscale

```bash
ss -ltnp | grep ':8443'
tailscale serve status
TAILNET_HOST="$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
printf '%s\n' "$TAILNET_HOST"
curl -fsS "https://${TAILNET_HOST}:8443/api/ready"
curl -fsS "https://${TAILNET_HOST}:8443/api/storm/providers"
```

If MagicDNS is disabled or `DNSName` is empty, set `TAILNET_HOST` to the
operator-known tailnet hostname instead.

Expected:

- the existing Serve listener is present and unchanged;
- the certificate matches the tailnet hostname;
- readiness and provider reads succeed through HTTPS;
- the browser at the private origin renders the same routes as loopback, with
  CSP and security headers intact.

Do not reconfigure Tailscale as part of verification. If the listener is
missing or points elsewhere, record `Blocked` and stop.

### V9 — Resources and growth

```bash
docker stats --no-stream
docker compose --env-file "$ENV_FILE" -f compose.yaml ps -a
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db \
  psql -U nexus_admin -d nexus -Atc "select pg_size_pretty(pg_database_size('nexus'))"
df -h /var/lib/docker /var/backups/nexus-intelligence
```

Record:

- API, worker and database memory against 384, 256 and 896 MiB;
- CPU at idle and during a collection;
- database size;
- free disk and backup size;
- restart counts and container health.

Expected: steady-state memory below the caps with headroom for PostgreSQL
cache, and enough free disk for a backup plus growth. A database near the
volume limit is a stop condition for unattended operation.

### V10 — Security boundary

```bash
ss -ltnp | grep -E ':(8090|8443)\b'
docker compose --env-file "$ENV_FILE" -f compose.yaml port web 8080
docker compose --env-file "$ENV_FILE" -f compose.yaml ps --format json
for service in api worker; do
  docker inspect "$(docker compose --env-file "$ENV_FILE" -f compose.yaml ps -q "$service")" \
    --format '{{.Config.User}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.CapDrop}} {{.HostConfig.SecurityOpt}}'
done
curl -sS -o /dev/null -w '%{http_code}\n' \
  'http://127.0.0.1:8090/api/storm/point?latitude=91&longitude=0'
curl -sS -o /dev/null -w '%{http_code}\n' \
  'http://127.0.0.1:8090/api/storm/stations?limit=100000'
curl -sS -D - -o /dev/null http://127.0.0.1:8090/api/ready | grep -i '^access-control' || true
```

Expected:

- only `127.0.0.1:8090` and the Tailscale listener are exposed; no `5432` or
  `8000`;
- invalid coordinates and excessive limits return `422`;
- API and worker run as non-root with read-only roots and dropped capabilities;
- no CORS header is present;
- the private origin requires tailnet access.

Record the residual risk: there is no application authentication, so a public
origin is not acceptable without an authenticating proxy.

### V11 — Backup, restore and rollback readiness

Follow the backup block in
[`DEPLOYMENT.md`](DEPLOYMENT.md#5-routine-feature-release).

```bash
install -d -m 700 /var/backups/nexus-intelligence
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db \
  pg_dump -U nexus_admin -d nexus -Fc \
  > "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump"
sha256sum "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump" \
  > "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump.sha256"
test -s "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump"
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db \
  pg_restore -l < "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump" > /dev/null
sha256sum -c "/var/backups/nexus-intelligence/nexus-$STAMP.pgdump.sha256"
```

Expected: a non-empty archive, a readable table of contents and a matching
checksum.

Restore rehearsal:

- restore into a separate disposable database or project, never over the live
  database;
- verify `alembic current`, readiness and representative row counts;
- record the result and drop the disposable database.

Rollback readiness:

- record the previous image IDs and the pre-upgrade schema head;
- confirm the dump is readable before any downgrade;
- know which downgrade removes which tables and rows;
- never run `docker compose down -v` or remove the volume.

### V12 — Continuous-operation soak

Run for 24–72 hours after acceptance. Record at least once per day:

```bash
docker stats --no-stream
docker compose --env-file "$ENV_FILE" -f compose.yaml ps -a
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db \
  psql -U nexus_admin -d nexus -Atc "select pg_size_pretty(pg_database_size('nexus'))"
docker compose --env-file "$ENV_FILE" -f compose.yaml exec -T db \
  psql -U nexus_admin -d nexus -c "select relname, n_dead_tup from pg_stat_user_tables order by n_dead_tup desc limit 10"
curl -fsS http://127.0.0.1:8090/api/storm/providers
curl -fsS http://127.0.0.1:8090/api/skyline/source
curl -fsS http://127.0.0.1:8090/api/earthquakes/source
df -h /var/lib/docker
```

Record:

- memory trend per container;
- database size growth and dead tuples;
- provider request counts against budgets;
- worker restarts and missed collections;
- stale or failed provider rows;
- disk free space;
- any browser or API error observed by the operator.

The soak is **Not run** until these records exist.

## 6. Acceptance criteria

| Area | Pass requires |
| --- | --- |
| Release identity | Clean checkout at the reviewed revision; images match the handoff. |
| Environment and volume | Password preflight passes; existing volume found; port exactly `127.0.0.1:8090`. |
| Migration | The release handoff's head (currently `0008_storm_alert_intelligence`) and `alembic check` clean. |
| Readiness | `/api/ready` is 200 and the worker heartbeat is fresh. |
| ATLAS | Fresh USGS source, stored observations and a readable archive. |
| SKYLINE | Fresh aircraft snapshot in at least one configured region, or an explicit accepted pause. |
| Airports | Four airports, current METAR/TAF, reference data and runway geometry. |
| STORM | `state=ok`, expected provider rows fresh, live alerts and radar frames; station and model values separate. |
| Atmosphere | Real sampled field and real satellite imagery with provider timestamps. |
| Browser | All primary routes render through the private origin without page errors; no direct provider calls. |
| Remote access | HTTPS 8443 reaches the app and the same checks pass. |
| Resources | Memory under caps, disk headroom, no restart loop. |
| Security | Loopback-only publish, 422 bounds, non-root containers, no public origin. |
| Backup | Verified dump, readable restore and a rehearsed rollback path. |
| Soak | 24–72 hours of records without a stability or growth failure. |

## 7. Failure handling

Stop and preserve evidence when:

- the password preflight fails;
- Compose rendering fails;
- the project name or port mapping differs;
- the existing volume is missing;
- the migration fails or leaves an unexpected head;
- readiness fails after the startup timeout;
- every external provider fails from the host;
- the backup cannot be written or read;
- the browser origin exposes the app without the expected private boundary.

Do not:

- initialize a new volume to continue;
- run `docker compose down -v`;
- start an old image against a newer schema;
- downgrade without a verified backup;
- retry a failed migration blindly;
- edit production secrets to make a check pass.

Preserve logs with:

```bash
docker compose --env-file "$ENV_FILE" -f compose.yaml logs --no-color --tail=200 \
  api worker migrate db web
```

## 8. Current evidence status

This table records what is known as of 2026-12-08. It is not a production
verification.

| Item | Class | Status | Source |
| --- | --- | --- | --- |
| Local backend, frontend and browser suites | Verified development fact | Pass | Phase 5H.1 **317 backend passed, 1 skipped**, **117 frontend passed**, **6 deterministic browser tests passed**, and **60 live smoke tests passed** separately; see the corrective audit |
| Phase 5H release manifest, API/UI and deployment tooling | Verified development fact | Pass locally | 30 release-tool cases, Docker builds with revision labels, Compose render, isolated migration/check and restore rehearsal; production execution not run |
| Isolated CPU-only Compose and migration | Verified development fact | Pass | Phase 5G report |
| Live USGS, adsb.lol, AWC, NWS, Open-Meteo, nowCOAST, IEM and GIBS paths | Verified development fact | Pass on the development host | `PROGRESS.md` (ATLAS, SKYLINE and airport phases) and the Phase 5G report |
| Production deployment and host health | Unknown | Not run | No development access |
| Production environment file and volume | Unknown | Not run | Operator-managed |
| Tailscale Serve listener on 8443 | Operator-provided evidence | Not verified | Operator reported an existing listener |
| Zone-derived NWS alert geometry | Implemented but unverified live | Blocked by provider | Audit feed had direct polygons only |
| 24–72 hour soak | Unknown | Not run | No soak performed |
| Production backup and restore | Unknown | Not run | Only an isolated rehearsal exists |

## 9. Evidence log template

Append sanitized entries after an authorized verification.

```markdown
### <YYYY-MM-DDTHH:MMZ> — <stage> — <Pass|Fail|Blocked|Not run>

- Revision:
- Operator:
- Host:
- Command(s):
- Observed:
- Interpretation:
- Follow-up:
```

Do not include environment values, passwords, tokens or full configuration
dumps.

## 10. Outstanding requirements for a production-verified statement

1. Authorized deployment on the HP ENVY with the preflight, backup, migration,
   readiness, provider and browser checks above.
2. An authorized remote-access test through the actual Tailscale HTTPS origin,
   including mobile layout and CSP behavior.
3. A live zone-derived NWS alert check, or a recorded fixture plus an explicit
   statement that the live path remains unverified.
4. A 24–72 hour soak with disk, memory, provider-quota and database-growth
   measurements.
5. Operator-supplied evidence for the backup, restore and rollback paths on the
   production volume.
6. A decision on ATLAS archive retention and database disk monitoring before
   unattended long-term operation.
7. Operator-supplied `preflight.sh`, `deploy.sh`, `verify.sh` and
   `diagnostics.sh` output, plus the backup/restore evidence, from the target
   host.

Until these are recorded, production remains **unverified**, regardless of the
local test baseline.

## 11. Related documents

- [Production environment](PRODUCTION_ENVIRONMENT.md)
- [Development workflow](DEVELOPMENT_WORKFLOW.md)
- [Release handoff](RELEASE_HANDOFF.md)
- [Production deployment guide](DEPLOYMENT.md)
- [Quick deploy](QUICK_DEPLOY.md)
- [Phase 5G reconciliation](PHASE_5G_RECONCILIATION.md)
- [Progress](PROGRESS.md)
