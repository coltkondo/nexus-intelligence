# NEXUS Intelligence

NEXUS Intelligence is a self-hosted geospatial situational awareness console. Phase 1 provides a local world map, live API and database status, and the infrastructure for future ingestion modules.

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
