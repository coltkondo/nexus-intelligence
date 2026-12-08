# Production environment

Reference for the documented production target and the constraints every
development phase must respect. This document records intent and known
evidence. It is not a health check, and it is not proof that the target is
currently configured as described.

Last reviewed: 2026-12-08.

Related: [production deployment guide](DEPLOYMENT.md), [quick deploy](QUICK_DEPLOY.md),
[development workflow](DEVELOPMENT_WORKFLOW.md),
[release handoff](RELEASE_HANDOFF.md),
[production verification](PRODUCTION_VERIFICATION.md).

## 1. Evidence classes

Every statement about production belongs to exactly one class. Do not promote a
statement to a stronger class without new evidence.

| Code | Class | Meaning |
| --- | --- | --- |
| **V** | Verified development fact | Executed on the development host in an isolated environment. The command, date and result are recorded in `PROGRESS.md` or the Phase 5G report. |
| **D** | Documented production configuration | The intended target and settings recorded in this repository. Not remote evidence. |
| **O** | Operator-provided evidence | Reported by the operator. Not independently observed by a development session. |
| **A** | Architectural assumption | A design premise used to bound development. Re-check it when the premise changes. |
| **U** | Unknown or unverified | No evidence. Do not assert either healthy or broken. |

Rules:

- Source code proves what the application can do, not what production is doing.
- A passing local test is development evidence only.
- Only operator-supplied command output, logs or browser observations can
  support a production verification claim.
- The newest verified fact wins over an older document. Update the document
  that is wrong instead of repeating a stale claim.

## 2. Documented production target

These values describe the intended private homelab installation. The operator
supplied the environment description; the repository records the matching
deployment procedure.

| Item | Recorded value | Class | Notes |
| --- | --- | --- | --- |
| Host | HP ENVY x360 laptop | D | Repository says HP ENVY; operator supplied the x360 description. |
| CPU | Intel Core i7-1065G7 | D | Four-core-class mobile CPU. No benchmark on the target host. |
| Memory | 12 GB | D | Shared with Ubuntu, Docker and existing homelab services. |
| Filesystem | Approximately 466 GiB | D | Shared with images, build cache, backups and other stacks. |
| Operating system | Ubuntu Server 26.04 LTS | D | Recorded as the deployment target. Actual patch level unknown. |
| Architecture | x86-64 | D | Compose pins the Linux `amd64` PostGIS image. |
| Network | Wi-Fi | D | Provider egress and Tailscale depend on it. |
| Dedicated GPU | None | D | Production is CPU-only; no CUDA or local model runtime. |
| Container runtime | Docker Engine 28+ and Compose 2.24.4+ | D | Minimum documented versions. Installed versions unknown. |
| Additional services | Portainer and Homepage | D | Separate Compose projects and networks. NEXUS must not modify them. |
| Remote access | Private Tailscale network; existing Tailscale Serve HTTPS listener on port 8443 | O | The listener is reported to exist. Its certificate, DNS name, access policy and health are not verified. |
| Application directory | `/opt/homelab/nexus-intelligence` | D | Existing checkout. Deployment updates it; it is not recreated. |
| Compose project | `nexus-intelligence` | D | Must remain independent of other stacks. |
| Database volume | `nexus-intelligence_postgres` | D | Existing named volume. Never remove or reinitialize it. |
| Application port | `127.0.0.1:8090` | D | The only published NEXUS port. Loopback only. |
| Database | PostgreSQL 18 with PostGIS 3.7 | D | Pinned `postgis/postgis:18-3.7` image digest. |
| Backend | FastAPI, one API container and one worker container | D | Both run as non-root with read-only roots. |
| Frontend | React, TypeScript, MapLibre and production Nginx | D | Same-origin `/api/` proxy; no CORS. |
| Purpose | Private, continuously operating personal intelligence platform | D | Not a public service and not a warning service. |

The production stack has **no application authentication**. Private network
access and the loopback-only publish are the security boundary. Do not expose
NEXUS to a public origin without an authenticating reverse proxy and request
limits.

### Operator-provided evidence

The operator reports these existing production facts. They are accepted as
context, not as verified state:

- an existing checkout at `/opt/homelab/nexus-intelligence`;
- an existing protected environment file (its name and contents are not
  recorded in this repository);
- an existing `nexus-intelligence_postgres` volume;
- an existing Tailscale Serve HTTPS listener on port 8443.

No command output, log, screenshot or host reading accompanied these reports in
this session. Treat the health, identity and configuration of each item as
**U** until [production verification](PRODUCTION_VERIFICATION.md) records
evidence.

## 3. Evidence status by area

Entries in the development-evidence column describe **V** facts or explicitly
state that a path was not exercised. The production column is **U** unless it
names a different class.

| Area | Development evidence | Production status |
| --- | --- | --- |
| ATLAS / USGS | Live USGS collection and archive reads exercised in isolated stacks; ATLAS browser suite passes. | **U** — not deployed or inspected by a development session. |
| SKYLINE / adsb.lol | Live one-request smoke returned 112 Washington-area positions; fixtures cover quotas, retries, cooldown and history. | **U** |
| Airport intelligence / AWC | Live smoke returned 9 METAR observations and 4 TAF forecasts for four airports; bundled reference installed 4 airports and 16 runways. | **U** |
| STORM / NWS, Open-Meteo, nowCOAST, IEM, GIBS | Live providers 9/9 fresh at the Phase 5G audit; 4 stations, 3 active warnings, 7 radar products, 989 frames; real radar and satellite PNGs verified. | **U** |
| Cross-module integration | 59 Playwright tests passed against the isolated stack, including Overview, aircraft, airport and regional analytics paths. | **U** |
| CPU-only Compose | Isolated production-shaped stack built and ran with the documented resource caps. | **U** on the HP ENVY. |
| Remote access | Not exercised. No authorized remote origin was available. | **U**; the 8443 listener is **O** only. |
| Resource headroom | Local idle/load samples recorded (API 131–135 MiB, worker 92–93 MiB, database 68–81 MiB). | **U** — host load, thermals, Wi-Fi behavior and free disk unmeasured. |
| Soak / continuous operation | Not run. Measurements cover minutes. | **U** |
| Backup and restore | `pg_dump -Fc`, `pg_restore -l` and an isolated restore rehearsal passed on the development host. | **U** on the production volume. |

## 4. Architectural constraints

All development must account for these constraints. They are design
requirements, not preferences.

- **Limited CPU and memory.** Reuse the existing PostgreSQL, worker, FastAPI,
  Nginx and Compose stack. A new always-on process needs a documented reason and
  a memory limit that fits the existing envelope. The running-service caps sum
  to 1,664 MiB; the one-shot migration has a separate 256 MiB cap.
- **Continuous operation.** Authoritative state belongs in PostgreSQL. The
  worker must survive restart and concurrent execution through the existing
  heartbeat, advisory locks and transactional writes. Do not keep authoritative
  data only in process memory.
- **Low idle power.** Prefer bounded scheduled work and on-demand requests over
  tight polling, GPU work or always-running inference. Collection intervals are
  clamped and documented.
- **Provider request budgets.** Every external provider call must have a
  documented budget, shared ledger or cache, and a safe default. The browser
  must not call providers directly.
- **Bounded database growth.** New persistent tables need a retention setting
  and a prune path. Do not add unbounded history.
- **Bounded memory and disk caches.** Caches need a TTL and a byte or entry
  budget. Oversized responses must be rejected, not buffered without limit.
- **Private network access.** Publish only `127.0.0.1:8090`. Keep the API and
  data networks internal. No CORS, public origin or third-party embed.
- **No mandatory paid services.** Keyless providers are the default. Optional
  keys stay in the protected environment and only reach the worker.
- **No server GPU.** Production must run on CPU. Do not add CUDA, a local model
  runtime or a GPU-dependent service.
- **No dependency on the operator's desktop.** Collection and serving continue
  when the operator's PC is off. The development host is not part of runtime.
- **Reuse existing infrastructure.** Avoid new microservices, brokers,
  databases, orchestrators or continuously running machine-learning models.

These are architectural assumptions (**A**), not verified host facts:

- Tailscale is the only remote access path, and its access policy is enforced
  outside NEXUS.
- Production has no public origin and no authenticating reverse proxy in front
  of NEXUS.
- One API replica is sufficient, so process-local caches are acceptable.
- The existing homelab services leave enough CPU, memory and disk for the NEXUS
  caps in section 5.
- The operator's desktop is not part of the runtime path.
- Provider endpoints remain keyless, available and within their documented
  terms.
- The host clock is synchronized, so provider timestamps and retention windows
  are meaningful.
- The named PostgreSQL volume is the only stateful dependency and is included
  in the operator's backup routine.

## 5. Runtime topology and ports

| Service | Role | Network | Memory cap | Published port |
| --- | --- | --- | ---: | --- |
| `db` | PostgreSQL 18 / PostGIS 3.7 | `data` | 896 MiB | None |
| `migrate` | One-shot Alembic upgrade | `data` | 256 MiB | None |
| `api` | FastAPI read/write API and bounded proxies | `api`, `data`, `collector_egress` | 384 MiB | None |
| `worker` | Scheduled collection, retention and health | `data`, `collector_egress` | 256 MiB | None |
| `web` | Nginx static build and same-origin `/api/` proxy | `edge`, `api` | 128 MiB | `127.0.0.1:8090` |

- `api` and `data` are internal Docker networks.
- `web` joins `edge` only for the loopback publish.
- The API joins `collector_egress` only for the radar/satellite tile proxies,
  geocoding and point forecasts. The worker joins it for scheduled collection.
- All application containers run as non-root, with read-only roots, all Linux
  capabilities dropped and `no-new-privileges`.
- `migrate` must complete successfully before the API and worker start.
- `postgres` data is mounted at `/var/lib/postgresql` on the named volume.

| Host port | Binding | Purpose |
| --- | --- | --- |
| 8090 | `127.0.0.1` | NEXUS web and `/api/` |
| 8443 | Tailscale Serve | Private HTTPS listener reported by the operator |
| 5432 | None | PostgreSQL is not published |
| 8000 | None | FastAPI is not published |

## 6. Storage, retention and backup

- **Database volume:** `nexus-intelligence_postgres`. Preserve it across
  upgrades. Never run `docker compose down -v` or remove the volume.
- **Measured development size:** about 21 MB at the Phase 5G audit. This is a
  development measurement, not a production projection.
- **Backups:** `/var/backups/nexus-intelligence` is the documented protected
  directory. Use `pg_dump -Fc`, verify with `sha256sum -c`, list with
  `pg_restore -l`, and record `alembic current` before an upgrade.

| Data | Retention setting | Default | Notes |
| --- | --- | --- | --- |
| STORM observations | `NEXUS_STORM_OBSERVATION_RETENTION_DAYS` | 30 days | Range 1–90 |
| STORM forecast runs/values | `NEXUS_STORM_FORECAST_RETENTION_DAYS` | 14 days | Keeps the newest run per location/provider/product |
| STORM alerts and versions | `NEXUS_STORM_ALERT_RETENTION_DAYS` | 180 days | Range 1–365 |
| STORM provider request log | `NEXUS_STORM_PROVIDER_LOG_RETENTION_DAYS` | 14 days | Range 1–90 |
| STORM radar catalog metadata | `NEXUS_STORM_RASTER_RETENTION_HOURS` | 48 hours | Metadata only; image bytes are proxied, not stored |
| SKYLINE aircraft positions | `NEXUS_SKYLINE_RETENTION_DAYS` | 7 days | Range 1–30 |
| Aviation METAR | `NEXUS_AVIATION_METAR_RETENTION_DAYS` | 30 days | Range 1–90 |
| Aviation TAF | `NEXUS_AVIATION_TAF_RETENTION_DAYS` | 14 days | Range 1–90 |

**ATLAS archive gap:** no repository retention setting exists for the USGS
earthquake archive. Its growth is not bounded by a documented NEXUS setting.
Add retention and a prune test before treating long-term disk use as fully
bounded.

**Cache bounds:** radar tiles 64 MiB in memory for six hours; satellite 64 MiB
in memory plus a 128 MiB / 512-file disk cache; atmosphere fields are
request-cached with a ten-minute fresh and six-hour stale limit. Process-local
caches start cold on restart and are not shared between replicas.

**Disk quota gap:** PostgreSQL has no per-database hard quota. Monitor volume
and host free space; retention is time-based, not size-based.

## 7. Provider egress and budgets

| Provider | Host | Used by | Purpose | Local budget |
| --- | --- | --- | --- | --- |
| USGS | `earthquake.usgs.gov` | Worker | Earthquake observations | Interval-based (`NEXUS_USGS_INTERVAL_SECONDS`, default 300 s) |
| adsb.lol | `api.adsb.lol` | Worker | Aircraft positions | 350 requests per rolling 24 h (`NEXUS_SKYLINE_DAILY_BUDGET`) |
| NOAA AWC | `aviationweather.gov` | Worker | METAR and TAF | 500 requests per rolling 24 h |
| NOAA NWS | `api.weather.gov` | Worker | Alerts, zones, stations, observations, forecasts | 2,000 requests per rolling 24 h |
| Open-Meteo | `api.open-meteo.com` | Worker and API | Stored location forecasts; API point forecasts | 1,500 requests per rolling 24 h (worker ledger; cached API routes are not charged) |
| Open-Meteo geocoding | `geocoding-api.open-meteo.com` | API | Browser place search | Bounded by host allowlist, cache and timeout; no separate ledger |
| NOAA nowCOAST | `nowcoast.noaa.gov` | Worker and API | Radar catalog and tiles | 2,000 requests per rolling 24 h |
| Iowa Environmental Mesonet | `mesonet.agron.iastate.edu` | Worker and API | Radar catalog and tiles | Included in the raster budget |
| NASA GIBS | `gibs.earthdata.nasa.gov` | API | GOES-East satellite metadata and tiles | On-demand, cached and byte-capped |
| OpenFreeMap | `tiles.openfreemap.org` | Browser | Basemap style and tiles | Public browser request; no key |

- Adapters use fixed HTTPS hosts, ignore ambient proxies, refuse redirects and
  enforce timeouts and byte caps.
- Set an operator contact in `NEXUS_STORM_USER_AGENT`. The generic default is
  not a contact address for NOAA.
- Browser-triggered geocoding and point forecasts are not charged to the worker
  ledger. Keep the API on one replica unless a shared cache and throttle are
  added.

## 8. Security boundary

- **No application authentication or authorization.** Access relies on the
  private Tailscale network, tailnet policy and the loopback-only publish.
- **No public origin.** A public URL without an authenticating reverse proxy
  would expose read routes and the on-demand provider caches.
- **No per-client rate limit** on `/api/storm/geocode` and `/api/storm/point`.
  They are bounded by allowlists, timeouts, byte caps and process caches only.
- **Database roles are separate.** `nexus_admin` bootstraps, `nexus_migrator`
  owns schema changes, and `nexus_app` has runtime grants without schema
  `CREATE`. Passwords are independent.
- **Secrets stay out of the repository, images, frontend, logs and chat.** The
  production environment file is operator-managed and must not be read by a
  development session.
- **Provider keys are worker-only.** `NEXUS_SKYLINE_API_KEY` is optional and
  passed only to the worker.

## 9. Development environment

| Item | Development host | Production target |
| --- | --- | --- |
| Machine | Operator's Windows desktop | HP ENVY x360, Ubuntu Server |
| Containers | Docker Desktop, Linux containers | Docker Engine |
| Shell | Git Bash / PowerShell 7.5+ | Bash |
| Compose projects | `nexus-dev`, isolated verification names | `nexus-intelligence` |
| Web port | `127.0.0.1:5173` (dev) or isolated verify port | `127.0.0.1:8090` |
| Database | Disposable local volume | Existing `nexus-intelligence_postgres` |
| Provider access | Live providers plus fixtures | Live providers |
| Production access | None | Operator only |

The development host is not a standby production server. Do not design a
runtime dependency on it, and do not use its measurements as target-host
capacity evidence.

## 10. Unknown or unverified production conditions

The following are **U** until the operator supplies evidence:

- Actual host health, uptime, thermals and available memory under the full
  homelab load.
- Installed Ubuntu, Docker Engine, Compose and PostgreSQL image versions.
- Free disk space, Docker build-cache size, backup size and volume growth.
- Identity, size and integrity of `nexus-intelligence_postgres`.
- Names and validity of the existing protected environment file and its three
  database passwords.
- Tailscale Serve configuration, certificate, MagicDNS name, access policy and
  whether the 8443 listener actually reaches `127.0.0.1:8090`.
- Host firewall and outbound reachability for every provider host.
- Time synchronization and timezone behavior.
- Whether ATLAS, SKYLINE, aviation weather and all STORM collectors are enabled.
- Whether a backup has been taken, verified and restored on the target.
- Provider quota consumption, database bloat, cache churn and memory growth over
  a full day.
- Browser behavior through the real private HTTPS origin, including CSP and
  mobile layout.
- Recovery behavior after a host reboot or power loss.

## 11. Implications for development

- Size every change for the caps in section 5 and the constraints in section 4.
- Add retention, budget and cache bounds with any new persistent or external
  data path.
- Keep provider calls server-side, allowlisted and bounded.
- Keep migrations additive where possible, reversible where practical, and
  separate from runtime grants.
- Do not add a service that requires GPU, a paid plan, a public origin or the
  operator's desktop.
- Update this document when a production target value changes or when the
  operator supplies new evidence.
- Put current production evidence in
  [PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md), not here.

## 12. Related documents

- [Production deployment guide](DEPLOYMENT.md) — authoritative install,
  upgrade, backup, rollback and `/opt/homelab/nexus-intelligence` procedure;
  [quick deploy](QUICK_DEPLOY.md) is the routine command card.
- [Development workflow](DEVELOPMENT_WORKFLOW.md) — isolation, checks and
  production boundaries.
- [Release handoff](RELEASE_HANDOFF.md) — the fourteen required release
  sections.
- [Production verification](PRODUCTION_VERIFICATION.md) — operator commands and
  evidence records.
- [Phase 5G reconciliation](PHASE_5G_RECONCILIATION.md) — verified local
  evidence, defects, limitations and readiness.
- [Architecture](ARCHITECTURE.md) — runtime design and resource envelope.
- [Data sources](DATA_SOURCES.md) — provider policy and attribution.
