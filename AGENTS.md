# NEXUS Intelligence repository instructions

- Read `docs/PRODUCT_SPEC.md`, `docs/ARCHITECTURE.md`, and `docs/PROGRESS.md` before changing scope or interfaces.
- Keep browser API paths relative under `/api/`. Keep credentials out of frontend inputs, build contexts, Git, and logs.
- Add schema changes through Alembic. Keep migration ownership separate from runtime permissions. Check the schema against migration head and document required grants.
- Keep scheduling in the worker. Preserve safe behavior on worker restart and concurrent execution. Keep network calls and credentials scoped to the relevant connector when ingestion is introduced.
- Keep NEXUS Compose projects independent of other stacks. Published ports must use loopback. Preserve isolated database networking, non-root application processes, and resource limits.
- Update `frontend/package-lock.json` and `backend/uv.lock` with dependency changes. Run the affected checks from `README.md` and record executed verification in `docs/PROGRESS.md`.
- Update the appropriate architecture, source, deployment, and decision documentation when behavior changes.
- Verify changes on an isolated local Compose project. A deployment or change to the homelab requires an explicit request.

## Production context

- Read `docs/PRODUCTION_ENVIRONMENT.md` and `docs/DEVELOPMENT_WORKFLOW.md` before planning or verifying work. Production is a separate private homelab; this checkout has no production access, credentials or telemetry.
- Treat passing local tests as development evidence only. Do not claim a production command ran without operator-supplied output. Use `docs/PRODUCTION_VERIFICATION.md` for operator checks and evidence records.
- Every completed phase supplies the fourteen-section handoff in `docs/RELEASE_HANDOFF.md` and records executed local verification in `docs/PROGRESS.md`.
- Preserve the documented constraints: CPU-only, bounded memory/disk/caches, provider budgets, loopback-only ports, private network, no paid services and no runtime dependency on the operator's desktop.
- Deployment, commit, push, image publication and homelab changes require an explicit request. Never create, read or copy production secrets or the protected environment file.

## Deployment workflow

- `docs/DEPLOYMENT.md` is the single authoritative deployment procedure and `docs/QUICK_DEPLOY.md` is the routine command card. Do not add per-module deployment scripts, a second runbook or a CI/CD dependency.
- Keep release tooling module-independent. A new module adds an entry to the `verification` array in `backend/app/release_manifest.json`; `scripts/release_tool.py` must not hardcode module names in `verify()`.
- Keep the manifest `version`, `migration` and `upgrade_from` synchronized with the Alembic head. `backend/tests/test_release.py` enforces the migration identity.
- Document every new or changed environment variable in the fourteen-section release handoff, `compose.yaml` forwarding, `.env.production.example` where applicable and the module configuration appendix in `docs/DEPLOYMENT.md`.
- Release identity is an annotated tag on a reviewed commit. Preflight requires a clean tracked and untracked checkout; preflight and deploy accept `--expect-tag`. Routine releases must use the same commands for every module.
- Record executed local checks in `docs/PROGRESS.md` and keep deterministic tests separate from live-provider smoke tests.
