# Development workflow

How development sessions work on NEXUS Intelligence, how local verification is
performed, and where development stops and the operator's production
responsibility begins.

Last reviewed: 2026-12-08.

Related: [production environment](PRODUCTION_ENVIRONMENT.md),
[release handoff](RELEASE_HANDOFF.md),
[production verification](PRODUCTION_VERIFICATION.md),
[production deployment guide](DEPLOYMENT.md), [quick deploy](QUICK_DEPLOY.md).

## 1. Purpose

NEXUS is developed on a separate Windows workstation and deployed by the
operator to a private Ubuntu homelab. A development session can run the full
stack locally, exercise live providers and produce deployable release material.
It cannot inspect, change or verify the production host, database, secrets or
Tailscale configuration.

This workflow exists so that:

- development and production data never mix;
- local results are not mistaken for production health;
- every phase hands off the same complete release information;
- production verification is performed by the operator with exact commands.

## 2. Session reading order

Before planning or changing code, read:

1. [`AGENTS.md`](../AGENTS.md) — repository rules.
2. [`docs/PRODUCTION_ENVIRONMENT.md`](PRODUCTION_ENVIRONMENT.md) — target,
   constraints and evidence classes.
3. This document — isolation, checks and boundaries.
4. [`docs/PRODUCT_SPEC.md`](PRODUCT_SPEC.md),
   [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) and
   [`docs/PROGRESS.md`](PROGRESS.md) — current scope, design and verified state.
5. [`docs/RELEASE_HANDOFF.md`](RELEASE_HANDOFF.md) and
   [`docs/PRODUCTION_VERIFICATION.md`](PRODUCTION_VERIFICATION.md) when the work
   is a completed phase or affects deployability.

Do not rely on a conversation summary for production facts. The documents and
operator-supplied evidence are authoritative.

## 3. Environment isolation

| Environment | Compose project | Intended use | Required isolation |
| --- | --- | --- | --- |
| Development | `nexus-dev` | Day-to-day coding with Vite and API reload | Generated local `.env`; disposable development volume; `127.0.0.1:5173` |
| Isolated verification | Unique per verification, for example `nexus-storm-verify` | Production-shaped build, migrations, browser suite and live-provider checks | Separate environment file, separate volume, separate loopback port, never `nexus-intelligence` |
| Fixture verification | `nexus-data-fixture` | Recorded USGS/adsb.lol data with external collectors paused | Fresh local database; fixtures only; never production |
| Production | `nexus-intelligence` | Operator-managed private deployment | `/opt/homelab/nexus-intelligence`, existing `.env`, existing volume, `127.0.0.1:8090` |

Rules:

- Never point a development or verification command at the production project,
  volume, port, host or environment file.
- Never reuse a verification database for two different fixture runs.
- Never copy a production environment file into the checkout, a container
  image, a log, a document or chat.
- Stop a verification stack with `docker compose ... down` (without `-v`) when
  its data may still be useful. Use `down -v` only for a disposable project and
  only after confirming its unique project name.

## 4. Prerequisites

The repository pins the primary toolchain:

| Tool | Version |
| --- | --- |
| Node.js | 24.22.3 |
| npm | 11.19.1 |
| Python | 3.14.9 |
| uv | 0.13.13 |
| Docker Compose | 2.24.4 or newer |

Use Docker Desktop with Linux containers on Windows, or Docker Engine with
Compose v2 elsewhere. The production target is Linux `amd64`.

## 5. First local start

Create a fresh development environment file from the repository root. The
README contains the PowerShell form; this is the equivalent Bash form and does
not print the generated values.

```bash
if [ -e .env ]; then echo '.env already exists' >&2; exit 1; fi
umask 077
{
  for role in ADMIN MIGRATOR APP; do
    printf 'NEXUS_DB_%s_PASSWORD=%s\n' "$role" "$(openssl rand -hex 32)"
  done
  printf 'NEXUS_WORKER_INTERVAL_SECONDS=60\n'
} > .env
```

Start the development stack:

```bash
docker compose -p nexus-dev -f compose.yaml -f compose.dev.yaml config --quiet
docker compose -p nexus-dev -f compose.yaml -f compose.dev.yaml up -d --build --wait --wait-timeout 120
docker compose -p nexus-dev -f compose.yaml -f compose.dev.yaml ps -a
curl -fsS http://127.0.0.1:5173/api/health
curl -fsS http://127.0.0.1:5173/api/ready
```

Open `http://127.0.0.1:5173`. Frontend source and the FastAPI app reload from
the checkout. Rebuild after changing package manifests, Vite configuration,
migrations or worker code.

Optional manual collection exists only on the development override:

```bash
docker compose -p nexus-dev -f compose.yaml -f compose.dev.yaml \
  exec -T worker python -m app.worker --collect-now usgs
```

## 6. Standard change loop

1. Read the current scope and architecture. Confirm the change belongs to the
   requested phase.
2. Change the smallest set of files. Keep API paths relative under `/api/`.
3. Add or update tests for changed behavior. Do not delete or weaken existing
   assertions.
4. Run the narrowest affected checks while iterating.
5. Run the full affected backend and frontend gates before declaring the phase
   complete.
6. Verify the browser path against an isolated stack when the change affects
   the interface.
7. Record executed verification, dates, counts and limitations in
   [`docs/PROGRESS.md`](PROGRESS.md).
8. Update architecture, source, deployment and decision documents when behavior
   or configuration changes.
9. Produce the fourteen-section handoff from
   [`docs/RELEASE_HANDOFF.md`](RELEASE_HANDOFF.md).

## 7. Verification commands

Run these from the repository root unless noted. The README lists the
`uv`/PowerShell workflow for a fresh checkout; the commands below match the
workspace used for the Phase 5G audit.

| Check | Command |
| --- | --- |
| Backend tests | `cd backend && .venv/Scripts/python.exe -m pytest -q` (Windows venv) or `uv run --locked --directory backend pytest` |
| Backend lint | `uv run --locked --project backend ruff check --config backend/pyproject.toml backend scripts` |
| Backend format | `uv run --locked --project backend ruff format --check --config backend/pyproject.toml backend scripts` |
| Frontend types | `cd frontend && npx tsc --noEmit` |
| Frontend lint | `cd frontend && npm run lint` |
| Frontend format | `cd frontend && npm run format:check` |
| Frontend unit | `cd frontend && npm test` |
| Frontend build | `cd frontend && npm run build` |
| Browser suite | `cd frontend && NEXUS_E2E_URL=http://127.0.0.1:8095 npx playwright test` (replace 8095 with the verification port) |
| Migration head | `docker compose ... run --rm --no-deps migrate alembic current` |
| Migration drift | `docker compose ... run --rm --no-deps migrate alembic check` |
| Database roles and schema | `docker compose ... exec -T worker python - < scripts/check_database.py` |
| Compose rendering | `docker compose ... config --quiet` |

Guidelines:

- A check is not "passed" unless the command exited zero. Preserve the exit
  status when filtering output.
- Report the actual counts, not "tests pass".
- The browser suite needs a running stack. Record the exact URL.
- Do not run the production verification suite against production without
  operator authorization; see
  [PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md).
- A documentation-only change does not require a full test run, but it does
  require a link and content check and a progress note.

### Baseline at 2026-12-08

This is the last verified local baseline, not a production claim:

| Area | Result |
| --- | --- |
| Backend | 272 passed; Ruff and format clean |
| Frontend | 112 Vitest passed; TypeScript, ESLint, Prettier and build clean |
| Browser | 59 Playwright passed against the isolated stack |
| Schema | `0008_storm_alert_intelligence (head)`; `alembic check` clean |
| Stack | Isolated CPU-only Compose with live providers; STORM 9/9 provider rows fresh |

Re-run the affected checks after any change; earlier passing results do not
cover later edits.

## 8. Isolated production-shaped verification

Use a unique project name and a protected environment file that is not `.env`
and not the production file. Keep these files under `.local/`, which is
gitignored. Enable only the collectors you intend to exercise (for example
`NEXUS_SKYLINE_ENABLED=true`) through the verification environment, not by
copying production values.

```bash
umask 077
mkdir -p .local
export VERIFY_PORT=8095
if [ -e .local/verify.env ]; then echo 'verification env exists' >&2; exit 1; fi
{
  for role in ADMIN MIGRATOR APP; do
    printf 'NEXUS_DB_%s_PASSWORD=%s\n' "$role" "$(openssl rand -hex 32)"
  done
} > .local/verify.env
```

Save a minimal override as `.local/verify.yaml`. It moves only the published
port. Do not copy production networks, volumes or credentials into it.

```yaml
services:
  web:
    ports: !override ["127.0.0.1:8095:8080"]
```

```bash
docker compose --project-name nexus-verify \
  --env-file .local/verify.env \
  -f compose.yaml -f .local/verify.yaml config --quiet
docker compose --project-name nexus-verify \
  --env-file .local/verify.env \
  -f compose.yaml -f .local/verify.yaml up -d --build --wait --wait-timeout 180
```

Verify the port mapping before using it:

```bash
docker compose --project-name nexus-verify \
  --env-file .local/verify.env \
  -f compose.yaml -f .local/verify.yaml port web 8080
# expected: 127.0.0.1:8095
```

Run the browser suite against the same origin, for example
`NEXUS_E2E_URL=http://127.0.0.1:8095`. Stop the stack without deleting its
volume when evidence may still be needed.

## 9. Change rules

- **API paths:** relative under `/api/`. The browser must not receive provider
  hostnames for weather, aviation or earthquake data.
- **Schema:** Alembic only. Keep migration ownership in `nexus_migrator` and
  runtime grants in `nexus_app`. Check `alembic check` and the grant script.
- **Scheduling:** in the worker. Preserve restart safety, concurrent execution
  safety and the shared request ledger.
- **Providers:** fixed HTTPS hosts, no redirects, timeout and byte caps, a
  documented budget and a retention path.
- **Compose:** loopback publishes only, internal `api`/`data` networks,
  non-root and read-only application containers, dropped capabilities and
  memory limits.
- **Dependencies:** update `frontend/package-lock.json` and `backend/uv.lock`.
  Pin new container images by digest.
- **Documentation:** update the affected architecture, source, deployment and
  decision documents. Record executed verification in `PROGRESS.md`.
- **Scope:** no unrequested features, services or polish. Stop at the requested
  phase boundary.

## 10. Production boundary

- A development session has **no access** to the production server, database,
  secrets, Tailscale administration or host telemetry.
- Do not attempt to connect to production infrastructure without explicit
  authorization and available access.
- Do not claim a production command ran unless the operator supplied its output
  or another verifiable record.
- Do not treat a local Compose stack, a passing test or a configuration file as
  evidence that production is healthy.
- When production verification is required, provide exact commands and a record
  format from [PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md).
- Deployment, commit, push, image publication and homelab changes require an
  explicit request. A documentation handoff does not authorize any of them.

## 11. Evidence discipline

Use the status vocabulary consistently:

| Status | Meaning |
| --- | --- |
| **Verified** | The behavior was observed end to end, with live or recorded data, through the API, database or browser as appropriate. |
| **Implemented but unverified** | Code and tests exist, but the required live or deployment path was not exercised. |
| **Partial** | Some required behavior or evidence is missing. Name what is missing. |
| **Blocked by provider** | The provider did not supply the condition or data needed for verification. |
| **Unknown** | No evidence either way. |
| **Failed** | The observed behavior does not meet the requirement. |

Additional rules:

- Source inspection finds risks; it does not verify runtime behavior.
- Provider claims require live provider data and stored or API evidence.
- Fixtures are acceptable for edge cases, failure modes and deterministic
  regressions, but not as a substitute for the live path.
- A test that depends on live provider timing must be made deterministic or
  explicitly marked as a live smoke.
- Do not weaken assertions, skip tests or swallow errors to make a check pass.

## 12. Secrets

- `.gitignore` excludes `.env`, `.env.*`, `.local/`, virtual environments,
  build output and test reports. Only `.env.example` and
  `.env.production.example` are tracked.
- Never read, print, copy or summarize the contents of a production environment
  file. Use `scripts/check_production_env.py`, which validates names, length and
  line endings without printing values.
- Never put a credential in frontend source, a build argument, a Compose file,
  an image layer, a log, a test fixture, a document or chat.
- Optional provider keys belong in the protected environment and only reach the
  worker.
- If a secret is exposed, stop and report it; do not paste the value.

## 13. Definition of done

A development phase is complete only when:

- [ ] The requested behavior is implemented and tested.
- [ ] The affected backend and frontend checks pass.
- [ ] The browser path is verified against an isolated stack when applicable.
- [ ] Migration head and `alembic check` are clean when the schema changed.
- [ ] `PROGRESS.md` records the date, commands, counts and limitations.
- [ ] The fourteen-section handoff exists and names a reviewed revision.
- [ ] Production instructions preserve the existing `.env`, volume, project
      name, port and Tailscale listener.
- [ ] Rollback and outstanding verification requirements are explicit.
- [ ] No production secret, command or deployment is claimed without evidence.

## 14. Related documents

- [Production environment](PRODUCTION_ENVIRONMENT.md)
- [Release handoff](RELEASE_HANDOFF.md)
- [Production verification](PRODUCTION_VERIFICATION.md)
- [Production deployment guide](DEPLOYMENT.md)
- [Quick deploy](QUICK_DEPLOY.md)
- [Architecture](ARCHITECTURE.md)
- [Phase 5G reconciliation](PHASE_5G_RECONCILIATION.md)
