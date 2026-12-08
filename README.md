# NEXUS Intelligence

NEXUS Intelligence is a self-hosted geospatial situational awareness console. Overview and ATLAS show recent USGS earthquake observations over an interactive basemap. SKYLINE adds aviation radar, airport intelligence, aviation weather and bounded airport analytics. STORM adds official alerts, station observations, forecasts, location intelligence, coordinated charts, saved monitoring, an interactive radar workspace with provider-timestamped imagery and playback, a severe-weather console with official alert areas and inspection, a bounded atmospheric workspace with sampled ECMWF wind, temperature and pressure fields plus GOES-East satellite imagery, and cross-module weather context for aircraft, airports and the Overview. The worker collects data independently of the browser and the local database retains earlier observations.

## Develop on Windows

Use Docker Desktop with Linux containers, Docker Compose 2.24.4 or newer, and PowerShell 7.5 or newer. Run the first block from the repository root to create a fresh environment. Keep the generated `.env` when reusing the development database volume.

```powershell
if (Test-Path -LiteralPath .env) { throw '.env already exists' }
$roles = 'ADMIN', 'MIGRATOR', 'APP'
$roles | ForEach-Object {
  $value = [System.Security.Cryptography.RandomNumberGenerator]::GetHexString(64).ToLowerInvariant()
  "NEXUS_DB_${_}_PASSWORD=$value"
} | Set-Content -Encoding ascii .env
Add-Content -Encoding ascii .env 'NEXUS_WORKER_INTERVAL_SECONDS=60'
```

```powershell
$dev = @('compose', '-p', 'nexus-dev', '-f', 'compose.yaml', '-f', 'compose.dev.yaml')
docker @dev config --quiet
docker @dev up -d --build --wait --wait-timeout 120
docker @dev ps -a
Invoke-RestMethod http://127.0.0.1:5173/api/health
Invoke-RestMethod http://127.0.0.1:5173/api/ready
```

Open `http://127.0.0.1:5173`. Frontend source files and the FastAPI app reload from the checkout. Rebuild after changing package manifests, Vite configuration, migrations, or worker code. Use `docker @dev down` to stop the stack while keeping the database volume.

## Use the workspace

- Use **Find a place** for local presets and reference cities. Press **Ctrl+K** or **Command+K** to search for a place or module from the keyboard.
- Select a map feature to open the inspector. Use the Layers controls to switch basemaps or change overlay visibility. On narrow displays, use the bottom navigation for layers, filters, events, and details.
- Use **Fullscreen map** for a distraction-free map. Wallboard mode keeps the time and status bar visible around a larger map.
- Open **Atlas** for earthquake statistics, or inspect USGS markers and events in **Overview**. Use **Filters** to set the observation period, magnitude, depth, or a text search. Demo mode explicitly switches the workspace to synthetic exercises.

The worker polls USGS on startup when due and every five minutes by default. To collect on demand from a local stack started with `compose.dev.yaml`, run `docker @dev exec -T worker python -m app.worker --collect-now usgs`. The browser shows the last successful synchronization and flags stale observations. [ATLAS API](docs/ATLAS_API.md) · [USGS source policy](docs/DATA_SOURCES.md)

Open **Skyline** for the aviation radar, aircraft table, regional snapshot counts, stored regional history and selected-aircraft inspector. Choose a monitoring region or an airport preset, filter and sort the table, and select a marker or row to inspect measurements and stored history. Display controls toggle labels, trails, trail altitude colors and airport markers. Optional weather overlays add stored STORM radar, official alerts, satellite imagery and surface temperature beneath aircraft, with each active layer's own timestamp shown beside collection freshness. The aircraft inspector includes STORM weather context and a link back to the same aircraft in STORM. Overview includes aircraft observations alongside earthquakes. **Refresh cache** reads the local backend. The worker's opt-in adsb.lol collector runs independently. [SKYLINE API](docs/SKYLINE_API.md) · [Operator configuration](docs/DEPLOYMENT.md#configure-skyline)

### Airport intelligence

Open the regional airport workspace from the **Airports** button in the SKYLINE radar header, or by clicking an airport marker on the radar map. On a direct URL, use `/skyline/airports/KDCA` (and the same pattern for KIAD, KBWI or KATL). The list and comparison table show cached flight category, observation age, wind, visibility, ceiling, temperature, nearby observed aircraft and forecast availability. Select an airport to open its detail workspace; use the tabs for airport reference, decoded weather and history, the TAF forecast timeline, published runways with true-reference wind components, nearby observed traffic, and source provenance.

The central map uses validated runway endpoint geometry. Runway width is drawn only when published; otherwise the line is a centerline. Use the map overlay toggles to show or hide airport weather markers, runway geometry, runway labels, and nearby-aircraft coverage. Selecting a runway filters the runway overlays. Airport weather comes from stored METAR/TAF reports collected by the worker; the browser never calls the Aviation Weather Center. The **Forecast** tab separates prevailing, temporary, becoming, and probabilistic groups and can show UTC or the verified airport-local time. A **STORM** tab adds stored radar context, nearby official alerts, the nearest STORM station and general surface forecast, while keeping official METAR/TAF separate; use the same airport link in STORM to return.

Nearby traffic and historical buckets come from confirmed stored aircraft positions within 5, 10, 25, or 50 NM. They are observed receiver coverage, not official airport traffic or arrival/departure counts. Runway activity inference is experimental, uses only confirmed airborne fixes, and explicitly reports insufficient evidence when the provider cadence cannot support a conclusion. It is never official runway status. Favorites and the last selected airport persist locally in the browser.

Aviation weather is informational and experimental. Do not use it for flight planning, navigation, air traffic control, or operational decisions. [Airport reference](docs/AIRPORT_REFERENCE.md) · [Aviation weather](docs/AVIATION_WEATHER.md) · [Airport analytics](docs/AIRPORT_ANALYTICS.md)

Aircraft default to reported positions between collections. **Synchronization and motion** controls local backend refresh, optional estimated motion, confirmed-position markers, extrapolation segments, follow mode and animation quality. Backend refresh defaults to ten seconds. Provider collection keeps its independently configured cadence.

Estimated motion uses reported speed and track for at most sixty seconds after an airborne observation, or twenty seconds below 5,000 feet. Ground aircraft remain at confirmed coordinates. Estimates carry an amber halo and EST labels, and expire back to the confirmed fix. With the default ten-minute provider interval, most observations spend much of the collection cycle outside the estimation window. Hidden tabs pause animation and periodic reads, and focus or network recovery refreshes the cache.

Dashed cyan trails join stored fixes and break across gaps over twenty minutes. Amber segments show optional estimates. Charts contain measured samples from the past six hours. The interface labels stale, missing and unavailable data and limits the displayed snapshot to 1,000 aircraft. Receiver coverage varies, and the interface is unsuitable for flight navigation.

The browser uses OpenFreeMap Dark by default and falls back to bundled Natural Earth geography if the service fails. Set `openFreeMapStyle` in `frontend/public/map-config.json` or select **Local geography** in the workspace. The [production deployment guide](docs/DEPLOYMENT.md) describes production configuration.

## Weather data and radar (STORM)

The worker collects NOAA NWS station observations, alerts and grid forecasts, Open-Meteo model forecasts for configured and browser-saved locations, and radar catalogs from NOAA nowCOAST and the Iowa Environmental Mesonet. **Storm** renders provider-timestamped reflectivity through a local tile proxy, with a one- or two-hour timeline and explicit live, historical, stale and unavailable states. Select any point, search for a place, choose a saved location or pick a station to inspect measured conditions beside modeled values, a 24/48-hour timeline, a seven-day outlook and coordinated charts. Saved locations support add, rename, reorder, delete and comparison. Records are stored locally; the browser contacts only the local API, and the API's geocoding, point-forecast and atmospheric routes are bounded provider exceptions. The **Atmosphere** tab renders genuine sampled model fields and satellite imagery with explicit resolution, timestamps, legends, point inspection and cleanup; it never fabricates wind particles or pressure centers.

Set an operator contact in `NEXUS_STORM_USER_AGENT`, then inspect the stored data:

```powershell
curl.exe -sS http://127.0.0.1:8090/api/storm/status
curl.exe -sS 'http://127.0.0.1:8090/api/storm/stations?limit=5'
curl.exe -sS 'http://127.0.0.1:8090/api/storm/forecast?location=washington-dc&limit=3'
curl.exe -sS 'http://127.0.0.1:8090/api/storm/locations/washington-dc/summary'
curl.exe -sS 'http://127.0.0.1:8090/api/storm/locations/summaries'
curl.exe -sS 'http://127.0.0.1:8090/api/storm/geocode?q=Paris&limit=3'
curl.exe -sS 'http://127.0.0.1:8090/api/storm/radar/frames?provider=nowcoast&hours=2&limit=5'
curl.exe -sS http://127.0.0.1:8090/api/storm/atmosphere/layers
curl.exe -sS 'http://127.0.0.1:8090/api/storm/atmosphere/field?bbox=-125,24,-66,50&quality=balanced'
curl.exe -sS http://127.0.0.1:8090/api/storm/atmosphere/satellite
```

Responses carry provider state, freshness and attribution; a failing provider produces a degraded response with issues rather than an empty list. STORM alerts preserve official text and lifecycle, resolve official zone areas when no polygon is supplied, and never treat a degraded feed as an all-clear. Optional SKYLINE aircraft and airport overlays reuse the existing aviation snapshot and add weather context without another ADS-B pipeline. The Analysis **Region** tab reports station-based temperature, wind and pressure statistics, alert counts, saved-location comparisons and recent alerts with explicit sample counts and caveats. The Overview card shows provider status, active warnings, the latest radar time and significant alerts. [STORM API](docs/STORM_API.md) · [Radar workspace](docs/STORM_RADAR.md) · [Atmosphere](docs/ATMOSPHERE.md) · [Weather data](docs/STORM_DATA.md) · [Operator configuration](docs/DEPLOYMENT.md#configure-storm)

## Release and deployment tooling

The release candidate includes a static manifest in
`backend/app/release_manifest.json`, exposed without secrets at `/api/release`
and in the System status dialog. The manifest names the version, supported
migration, included modules, required environment variable names, known
limitations and the module verification registry that `verify.sh` reads; the
image build supplies the reviewed commit and UTC build date.

Operator commands are wrappers around `scripts/release_tool.py`:

```bash
./scripts/preflight.sh --expect-tag <release-tag>
./scripts/deploy.sh --yes --expect-tag <release-tag>
./scripts/verify.sh --wait-seconds 180
./scripts/diagnostics.sh --output-dir /var/backups/nexus-intelligence/diagnostics
```

`deploy.sh` requires explicit confirmation, checks the reviewed release tag,
creates a verified backup, preserves the previous image IDs, builds with release
metadata, runs the migration and checks live readiness. It never regenerates
secrets, removes a volume, or runs a destructive rollback automatically.
Application and schema rollback remain explicit operator commands. The
[production deployment guide](docs/DEPLOYMENT.md) is the single authoritative
procedure; [quick deploy](docs/QUICK_DEPLOY.md) is the routine command card. The
[Phase 5H operator handoff](docs/PHASE_5H_OPERATOR_HANDOFF.md) remains the
historical release record.

## Run the checks

Install Node.js 24.22.3 with npm 11.19.1 and uv 0.13.13. Run these commands from the repository root with the development stack running. After an authorized deployment, use the operator procedure in [production verification](docs/PRODUCTION_VERIFICATION.md); the browser suite uses `NEXUS_E2E_URL=http://127.0.0.1:8090`.

```powershell
uv sync --locked --project backend --python 3.14.9
uv run --locked --project backend ruff check --config backend/pyproject.toml backend scripts
uv run --locked --project backend ruff format --check --config backend/pyproject.toml backend scripts
uv run --locked --directory backend pytest
docker @dev run --rm --no-deps migrate alembic check
Get-Content -Raw scripts/check_database.py | docker @dev exec -T worker python -

Push-Location frontend
npm.cmd ci
npm.cmd run lint
npm.cmd run format:check
npm.cmd test
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd run test:e2e
Pop-Location
```

For the real database and API fixture regressions, start a separate Compose project with both external collectors paused. The fixture runners expect a fresh local database. `compose.skyline-interval.yaml` adds a second API from the same image with `NEXUS_SKYLINE_INTERVAL_SECONDS=120`, so the interval runner can compare 120-second and 600-second history buckets through HTTP.

```powershell
$env:NEXUS_USGS_ENABLED = 'false'
$env:NEXUS_SKYLINE_ENABLED = 'false'
$fixture = @('compose', '-p', 'nexus-data-fixture', '-f', 'compose.yaml', '-f', 'compose.skyline-interval.yaml')
docker @fixture up -d --build --wait api api-interval worker
Get-Content -Raw backend/tests/fixtures/usgs.json | docker @fixture exec -T worker sh -c 'umask 077; cat > /tmp/nexus-usgs-fixture.json'
Get-Content -Raw scripts/check_earthquakes.py | docker @fixture exec -T worker python -
Get-Content -Raw backend/tests/fixtures/adsb_lol.json | docker @fixture exec -T worker sh -c 'umask 077; cat > /tmp/nexus-adsb-fixture.json'
Get-Content -Raw scripts/check_skyline.py | docker @fixture exec -T worker python -
Get-Content -Raw scripts/check_skyline_interval.py | docker @fixture exec -T worker python -
docker @fixture run --rm --no-deps migrate alembic check
docker @fixture down
Remove-Item Env:NEXUS_USGS_ENABLED,Env:NEXUS_SKYLINE_ENABLED
```

## Repository guide

| Path | Contents |
| --- | --- |
| `frontend/` | React console, MapLibre, Vite, Vitest, Playwright, and production Nginx |
| `backend/` | FastAPI, worker, database models, Alembic, and Pytest |
| `infra/postgres/` | Initial database roles and schema grants |
| `scripts/` | Local database and scheduler verification, release tooling and operator diagnostics |
| `compose.yaml` and `compose.dev.yaml` | Production stack and development override |
| `compose.skyline-interval.yaml` | Verification-only second API fixed at a 120-second SKYLINE interval |
| `.github/workflows/ci.yml` | Quality checks and browser smoke tests for both stacks |

- [Product specification](docs/PRODUCT_SPEC.md) and [roadmap](docs/ROADMAP.md)
- [Architecture](docs/ARCHITECTURE.md) and [decisions](docs/DECISIONS.md)
- [Data sources](docs/DATA_SOURCES.md) and [design system](docs/DESIGN_SYSTEM.md)
- [Airport reference](docs/AIRPORT_REFERENCE.md), [aviation weather](docs/AVIATION_WEATHER.md), and [airport analytics](docs/AIRPORT_ANALYTICS.md)
- [STORM API](docs/STORM_API.md), [radar workspace](docs/STORM_RADAR.md), [atmosphere](docs/ATMOSPHERE.md) and [weather data](docs/STORM_DATA.md)
- [Architecture](docs/ARCHITECTURE.md) for the Phase 5F composition boundary and [progress](docs/PROGRESS.md#phase-5f-cross-module-weather-intelligence) for its verification
- [Production deployment guide](docs/DEPLOYMENT.md), [quick deploy](docs/QUICK_DEPLOY.md), [verification status](docs/PROGRESS.md), [Phase 4 release readiness](docs/RELEASE_READINESS.md) and [Phase 5G STORM reconciliation](docs/PHASE_5G_RECONCILIATION.md)
- [Production environment](docs/PRODUCTION_ENVIRONMENT.md), [development workflow](docs/DEVELOPMENT_WORKFLOW.md), [release handoff](docs/RELEASE_HANDOFF.md) and [production verification](docs/PRODUCTION_VERIFICATION.md)
- [Phase 5H operator handoff](docs/PHASE_5H_OPERATOR_HANDOFF.md) and [release readiness](docs/PHASE_5H_RELEASE_READINESS.md)
- [Repository instructions](AGENTS.md)
