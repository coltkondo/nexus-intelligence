# Release handoff

The standard release package for a completed NEXUS development phase. Every
phase that could be deployed supplies all fourteen sections below. A handoff
prepares a deployment; it does not authorize or perform one.

Last reviewed: 2026-12-08.

Related: [production environment](PRODUCTION_ENVIRONMENT.md),
[development workflow](DEVELOPMENT_WORKFLOW.md),
[production verification](PRODUCTION_VERIFICATION.md),
[production deployment guide](DEPLOYMENT.md) and [quick deploy](QUICK_DEPLOY.md).

## 1. Release identity

Record the identity before any other section. An uncommitted working tree is a
candidate, not a release.

| Field | Required value |
| --- | --- |
| Phase or change | Name and scope |
| Date | UTC date of the handoff |
| Branch | Branch containing the change |
| Revision | Reviewed commit |
| Release tag | Annotated tag pointing at the reviewed commit; never moved or reused |
| Working tree | Clean for tracked and untracked files, or explicitly uncommitted |
| Image identity | Backend and web image IDs or tags built from that revision |
| Schema head | `alembic current` output |
| Previous production revision | Revision and schema head before the upgrade |
| Author | Person or session preparing the handoff |

The deployment preflight refuses a dirty tracked **or untracked** checkout and
records `git rev-parse HEAD`. `preflight.sh` and `deploy.sh` accept
`--expect-tag`; the tag must exist and point at `HEAD`. Do not invent a revision.
If the work is not committed and tagged, say so and treat deployment as blocked
until a reviewed release tag exists.

## 2. The fourteen required sections

| # | Section | Required content |
| --- | --- | --- |
| 1 | Implementation summary | What changed, why, and the phase boundary. No feature beyond the request. |
| 2 | Changed files | Every modified, added or deleted path, grouped by backend, frontend, infrastructure, documentation and tests. |
| 3 | New or changed environment variables | Name, default, accepted range, container that receives it, and whether Compose forwards it. |
| 4 | Database migration requirements | New revision, upgrade path, additive or destructive effects, grants, downgrade and backup requirement. |
| 5 | Dependency changes | Python, Node, container images and lockfiles, with versions or digests. |
| 6 | Automated test results | Exact commands, actual counts, lint/format/build results and failures. Include date and host class. |
| 7 | Local browser verification results | URL, viewport, routes, interactions and observed data. State what was not viewed. |
| 8 | Resource implications | Memory, CPU, disk growth, cache bounds, provider budgets and effect on the 1,664 MiB envelope. |
| 9 | Security implications | New inputs, network egress, secrets, authentication, rate limits, SSRF surface and residual risk. |
| 10 | Production deployment instructions | Exact operator commands, preserving the existing `.env`, volume, project, port and Tailscale listener. |
| 11 | Production acceptance commands | Commands that check live data, not only HTTP 200, plus browser checks through the private origin. |
| 12 | Rollback instructions | Collector pause, image rollback, schema downgrade and restore paths, with the backup prerequisite for each. |
| 13 | Known limitations | Verified gaps, provider limits, coverage limits and unverified paths. |
| 14 | Outstanding production verification requirements | The exact evidence the operator must supply before production is called verified. |

## 3. Section guidance

### 3.1 Implementation summary

Describe the user-visible behavior and the internal boundary. Name the phase
and what it deliberately does not include. If the work corrects defects, list
them with severity and impact.

### 3.2 Changed files

List paths, not vague areas. A reviewer must be able to reproduce the diff
scope. Include migrations, fixtures, Compose files, examples and documentation.

### 3.3 Environment variables

Use a table:

| Variable | Default | Accepted | Consumer | Compose forwarding |
| --- | --- | --- | --- | --- |
| `NEXUS_EXAMPLE` | `value` | Range or enum | `api` / `worker` | Yes / No |

Rules:

- A variable documented but not forwarded by `compose.yaml` is a defect. Verify
  with `docker compose config` and an explicit override.
- Never include a real value for a secret. State "operator-supplied" and the
  validation rule.
- State whether a change requires recreating the API, the worker or both.

### 3.4 Database migrations

State:

- the previous head and the new head;
- whether the migration is additive, rewrites rows or takes a blocking lock;
- the runtime grants the new objects need;
- whether the API and worker must stop during the upgrade;
- the downgrade target and exactly what it removes;
- that a verified backup is required before any downgrade or restore.

Use the existing Alembic conventions. Never edit an applied migration.

### 3.5 Dependencies

List direct dependency changes and the lockfile update. List container image
changes with digests. If there are none, say so explicitly.

### 3.6 Automated test results

Report actual output. A useful format:

| Check | Command | Result |
| --- | --- | --- |
| Backend | `... pytest -q` | 272 passed |
| Lint | `... ruff check ...` | Passed |
| Frontend unit | `npm test` | 112 passed |
| Build | `npm run build` | Passed |
| Browser | `NEXUS_E2E_URL=... npx playwright test` | 59 passed |
| Migration | `alembic check` | No new operations |

State any warnings that matter. Do not report a check that was not run.

### 3.7 Local browser verification

Record the URL and viewport, the routes exercised, the live data observed and
any console or network errors. Distinguish:

- what was inspected visually;
- what was asserted by automation;
- what was not viewed at all.

A production build that compiles is not a browser verification. A 200 response
is not a rendered page.

### 3.8 Resource implications

Include:

- idle and peak memory for API, worker and database;
- database size and expected growth under retention;
- cache memory and disk bounds;
- provider requests per day against each budget;
- whether the change fits the 1,664 MiB running-service cap;
- whether it adds CPU work to the collection cycle or the API request path.

### 3.9 Security implications

Include:

- new request inputs and their validation;
- new outbound hosts and why the API or worker needs them;
- new secrets and which container receives them;
- authentication and rate-limit changes;
- SSRF, redirect, proxy and response-size handling;
- residual risk and its mitigation.

### 3.10 Production deployment instructions

Reuse the authoritative procedure in
[`DEPLOYMENT.md`](DEPLOYMENT.md#5-routine-feature-release).
Do not write a parallel procedure that omits its preflight, backup or volume
checks. The handoff may summarize, but must point to the authoritative block.

Required properties:

- `COMPOSE_PROJECT_NAME=nexus-intelligence`;
- existing `ENV_FILE` (`.env`, or the installation's existing protected file);
- existing `nexus-intelligence_postgres` volume;
- `127.0.0.1:8090` only;
- existing Tailscale Serve listener on 8443 unchanged;
- no `docker compose down -v`, no volume removal, no role bootstrap on the
  existing volume.

### 3.11 Production acceptance commands

Acceptance must establish that real data is flowing and readable. Include:

- release identity and clean checkout;
- password preflight and Compose rendering;
- volume identity and port mapping;
- migration head and `alembic check`;
- readiness and worker heartbeat;
- ATLAS source and archive;
- SKYLINE source, regions and aircraft;
- airport list, source health, weather, forecast and runways;
- STORM status, providers, alerts, radar, locations, atmosphere and satellite;
- browser routes through the real private origin;
- resource and disk readings;
- log inspection for errors.

The exact command set is in
[`PRODUCTION_VERIFICATION.md`](PRODUCTION_VERIFICATION.md). Acceptance is not
complete until the operator returns the observed output.

### 3.12 Rollback instructions

Order rollback options from least to most destructive:

1. **Pause collection.** Set the relevant `*_ENABLED=false` as a shell override
   and recreate the affected container. Stored data remains readable. No schema
   change.
2. **Redeploy the previous application image.** Use saved image IDs and keep
   the schema head the image supports. Never start an old image against a newer
   schema.
3. **Downgrade the schema.** Only when returning to an image that requires it,
   and only after a verified backup. State exactly which tables/columns are
   removed and which rows cannot be restored.
4. **Restore the pre-upgrade dump.** Stop the API and worker first. Verify the
   archive checksum before restoring. Keep the old images until the restored
   stack is healthy.

State the backup location and manifest used by the procedure
(`/var/backups/nexus-intelligence`, `latest-backup.env`, `images-before-*.txt`).

### 3.13 Known limitations

Separate verified limitations from unverified paths. Examples:

- provider coverage and cadence;
- stale provider observations;
- process-local caches and single-replica assumption;
- no application authentication;
- no hard database quota;
- no soak;
- missing route-level regression;
- browser bundle warning.

Do not list a limitation without saying whether it blocks this release.

### 3.14 Outstanding production verification requirements

List the evidence the operator must supply:

- authorized deployment on the target host;
- remote access through the actual Tailscale origin;
- live ATLAS, SKYLINE, airport and STORM data through the production API and
  browser;
- backup, restore and rollback rehearsal;
- resource and disk measurements;
- a 24–72 hour soak.

Link each to a stage in
[PRODUCTION_VERIFICATION.md](PRODUCTION_VERIFICATION.md).

## 4. Copy-paste template

```markdown
# Release handoff — <phase>

## Identity

- Date (UTC):
- Branch:
- Revision:
- Working tree:
- Image IDs:
- Schema head:
- Previous production revision:

## 1. Implementation summary

## 2. Changed files

## 3. New or changed environment variables

| Variable | Default | Accepted | Consumer | Forwarded |
| --- | --- | --- | --- | --- |

## 4. Database migration requirements

## 5. Dependency changes

## 6. Automated test results

| Check | Command | Result |
| --- | --- | --- |

## 7. Local browser verification results

## 8. Resource implications

## 9. Security implications

## 10. Production deployment instructions

See DEPLOYMENT.md#5-routine-feature-release.

## 11. Production acceptance commands

See PRODUCTION_VERIFICATION.md.

## 12. Rollback instructions

## 13. Known limitations

## 14. Outstanding production verification requirements
```

## 5. Worked example — Phase 5G

A completed handoff for the STORM reconciliation phase would contain:

| Section | Content |
| --- | --- |
| Identity | Uncommitted working tree, 2026-12-08, schema head `0008_storm_alert_intelligence`; deployment blocked until a reviewed commit exists. |
| 1. Summary | Reconciled Phases 5A–5F against live providers and corrected fourteen defects; no new intelligence module and no SIGNAL work. |
| 2. Files | STORM providers, API, HTTP transport, caches, collector, integration, frontend comparison and Overview metadata, Compose forwarding, environment examples, tests, Phase 5G report and deployment docs. |
| 3. Variables | No new names; Compose now forwards existing forecast horizon/model, atmosphere and `NEXUS_STORM_LOCATIONS` values. |
| 4. Migration | No new migration; head remains `0008_storm_alert_intelligence`. |
| 5. Dependencies | None. |
| 6. Tests | 272 backend passed; Ruff and format clean; 112 frontend unit passed; TypeScript, ESLint, Prettier and build clean; 59 Playwright passed; `alembic check` clean. |
| 7. Browser | Isolated Vite and production-shaped stack; STORM radar, alerts, atmosphere, saved locations, aircraft and airport context inspected; zero direct provider requests. |
| 8. Resources | Idle API 131.4 MiB, worker 91.68 MiB, database 67.57 MiB; database 21 MB; caches byte-bounded; provider ledger about 710 requests/day against 2,000/1,500/2,000 budgets. |
| 9. Security | Bounded synchronous fetches with host allowlists, no redirects, proxy bypass, timeouts and byte caps; private-network boundary and no application auth unchanged. |
| 10. Deployment | Authoritative `/opt` procedure; preserve `.env`, volume, project and 8443 listener. |
| 11. Acceptance | Readiness, provider status, active alerts, radar frames and real tiles, station/model separation, atmosphere field and satellite tile, browser routes. |
| 12. Rollback | Pause STORM/aviation collection; previous image with schema `0008`; downgrade to `0007` only with a backup; restore on migration failure. |
| 13. Limitations | Zone-derived alert geometry not live-verified; CI browser smoke depends on live providers; no soak; no application auth; no hard disk quota; process-local caches. |
| 14. Outstanding | Authorized deployment, remote-origin test, live zone-alert case, soak and disk/memory measurements. |

## 6. Handoff checklist

- [ ] Release identity names a reviewed revision or states that deployment is
      blocked.
- [ ] All fourteen sections are present.
- [ ] Every environment variable is forwarded by Compose or explicitly marked
      as intentionally not forwarded.
- [ ] Every schema change has an upgrade, grant, downgrade and backup note.
- [ ] Test results are actual commands and counts.
- [ ] Browser verification states what was viewed and what was not.
- [ ] Resource and security implications are specific.
- [ ] Deployment reuses the authoritative runbook.
- [ ] Acceptance checks data, not only status codes.
- [ ] Rollback preserves the existing volume and distinguishes pause, image,
      schema and restore paths.
- [ ] Known limitations and outstanding verification are explicit.
- [ ] No secret, credential or private environment value appears anywhere.

## 7. Stop rule

Producing a handoff completes the development phase. It does not authorize:

- a commit or push;
- an image publication;
- a production deployment;
- a change to the homelab, Tailscale, secrets or database;
- a claim that production is verified.

Those require an explicit operator request and, for verification claims,
operator-supplied evidence.

## 8. Related documents

- [Production environment](PRODUCTION_ENVIRONMENT.md)
- [Development workflow](DEVELOPMENT_WORKFLOW.md)
- [Production verification](PRODUCTION_VERIFICATION.md)
- [Production deployment guide](DEPLOYMENT.md)
- [Quick deploy](QUICK_DEPLOY.md)
- [Phase 5G reconciliation](PHASE_5G_RECONCILIATION.md)
- [Phase 5H operator handoff](PHASE_5H_OPERATOR_HANDOFF.md)
- [Phase 5H release readiness](PHASE_5H_RELEASE_READINESS.md)
- [Progress](PROGRESS.md)
