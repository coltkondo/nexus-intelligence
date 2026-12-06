# NEXUS Intelligence repository instructions

- Read `docs/PRODUCT_SPEC.md`, `docs/ARCHITECTURE.md`, and `docs/PROGRESS.md` before changing scope or interfaces.
- Keep browser API paths relative under `/api/`. Keep credentials out of frontend inputs, build contexts, Git, and logs.
- Add schema changes through Alembic. Keep migration ownership separate from runtime permissions. Check the schema against migration head and document required grants.
- Keep scheduling in the worker. Preserve safe behavior on worker restart and concurrent execution. Keep network calls and credentials scoped to the relevant connector when ingestion is introduced.
- Keep NEXUS Compose projects independent of other stacks. Published ports must use loopback. Preserve isolated database networking, non-root application processes, and resource limits.
- Update `frontend/package-lock.json` and `backend/uv.lock` with dependency changes. Run the affected checks from `README.md` and record executed verification in `docs/PROGRESS.md`.
- Update the appropriate architecture, source, deployment, and decision documentation when behavior changes.
- Verify changes on an isolated local Compose project. A deployment or change to the homelab requires an explicit request.
