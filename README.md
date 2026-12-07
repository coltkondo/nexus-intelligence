# NEXUS Intelligence

NEXUS Intelligence is a self-hosted geospatial situational awareness console. Overview and ATLAS show recent USGS earthquake observations over an interactive basemap. The worker collects data independently of the browser and the local database retains earlier observations.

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

The browser uses OpenFreeMap Dark by default and falls back to bundled Natural Earth geography if the service fails. Set `openFreeMapStyle` in `frontend/public/map-config.json` or select **Local geography** in the workspace. The [deployment runbook](docs/DEPLOYMENT.md) describes production configuration.

## Run the checks

Install Node.js 24.22.3 with npm 11.19.1 and uv 0.13.13. Run these commands from the repository root with the development stack running. The production verification uses the same browser suite with `NEXUS_E2E_URL=http://127.0.0.1:8090`.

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

For the real database and API fixture regression, start a separate Compose project with `NEXUS_USGS_ENABLED=false`. The fixture runner requires that setting and is intended for a disposable database.

```powershell
$env:NEXUS_USGS_ENABLED = 'false'
$fixture = @('compose', '-p', 'nexus-usgs-fixture', '-f', 'compose.yaml')
docker @fixture up -d --build --wait api worker
Get-Content -Raw backend/tests/fixtures/usgs.json | docker @fixture exec -T worker sh -c 'umask 077; cat > /tmp/nexus-usgs-fixture.json'
Get-Content -Raw scripts/check_earthquakes.py | docker @fixture exec -T worker python -
docker @fixture run --rm --no-deps migrate alembic check
docker @fixture down
Remove-Item Env:NEXUS_USGS_ENABLED
```

## Repository guide

| Path | Contents |
| --- | --- |
| `frontend/` | React console, MapLibre, Vite, Vitest, Playwright, and production Nginx |
| `backend/` | FastAPI, worker, database models, Alembic, and Pytest |
| `infra/postgres/` | Initial database roles and schema grants |
| `scripts/` | Local database and scheduler verification |
| `compose.yaml` and `compose.dev.yaml` | Production stack and development override |
| `.github/workflows/ci.yml` | Quality checks and browser smoke tests for both stacks |

- [Product specification](docs/PRODUCT_SPEC.md) and [roadmap](docs/ROADMAP.md)
- [Architecture](docs/ARCHITECTURE.md) and [decisions](docs/DECISIONS.md)
- [Data sources](docs/DATA_SOURCES.md) and [design system](docs/DESIGN_SYSTEM.md)
- [Deployment runbook](docs/DEPLOYMENT.md) and [verification status](docs/PROGRESS.md)
- [Repository instructions](AGENTS.md)
