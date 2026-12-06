# Architecture

```mermaid
flowchart LR
    Browser -->|Loopback HTTP| Web[Nginx or Vite]
    Web -->|Same-origin /api on api network| API[FastAPI]
    API -->|Readiness on data network| DB[(PostgreSQL and PostGIS)]
    Migrator[Alembic job] -->|DDL as nexus_migrator| DB
    Worker[Scheduler worker] -->|Heartbeat as nexus_app| DB
```

## Browser and HTTP

React and TypeScript power the Vite application. Tailwind owns the theme and layout, and Lucide supplies UI icons. MapLibre renders the local Natural Earth geometry and a generated grid. The map loads as a separate browser chunk with a same-origin MapLibre worker asset. Zustand stores the grid and camera readout. TanStack Query refreshes the two same-origin status endpoints every 15 seconds while the page is active. Development proxies `/api/` in Vite. Nginx serves the production bundle and forwards `/api/` over the internal `api` network.

| Route | Meaning |
| --- | --- |
| `GET /api/health` | Returns `200` and `{"status":"ok"}` when the API process responds |
| `GET /api/ready` | Returns `200` and `{"status":"ready"}` after a database connection, PostGIS function call, and Alembic revision check |
| `GET /api/ready` during failure | Returns `503` and `{"status":"unavailable"}` |
| `GET /healthz` | Nginx process check in production |

Application settings use Pydantic validation. SQLAlchemy and psycopg use a bounded connection pool and statement deadlines in readiness and worker checks. GeoAlchemy2 is available for spatial SQL and is exercised by the database probe. HTTPX supports API tests and will be available for future connector code.

## Data ownership

The official PostgreSQL/PostGIS image initializes the extension in `public`. On a fresh volume the bootstrap script creates separate `nexus_admin`, `nexus_migrator`, and `nexus_app` login contexts. `nexus_migrator` owns the `nexus` schema. The one-shot `migrate` service runs `alembic upgrade head` before the API and worker start. Runtime can read the Alembic version and read, insert, and prune heartbeat rows. The browser-facing container never joins the `data` network.

The worker calculates its interval slot using the database's clock, so multiple processes agree on the same UTC boundary. A primary key on `(job_name, scheduled_at)` and a transactional insert make the heartbeat idempotent. The worker retains seven days of heartbeat rows and checks the most recent activity for container health. The Phase 1 job does only this database work. Missed intervals are skipped. Future jobs that perform network calls will need a separately specified claim, retry, and idempotency model.

## Resource envelope

The production steady-state hard caps sum to 1,664 MiB. The one-shot migration has a separate 256 MiB limit. Host Docker overhead and filesystem cache are outside that service total.

| Service | Memory cap |
| --- | ---: |
| PostgreSQL/PostGIS | 896 MiB |
| FastAPI | 384 MiB |
| Worker | 256 MiB |
| Nginx | 128 MiB |

The `api` and `data` networks are internal. The web service also joins the separate `edge` network for the loopback port. The Phase 1 worker needs only database access. Design restricted outbound access when an external connector is added.
