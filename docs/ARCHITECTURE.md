# Architecture

```mermaid
flowchart LR
    Browser -->|Loopback HTTP| Web[Nginx or Vite]
    Web -->|Same-origin /api on api network| API[FastAPI]
    API -->|Readiness on data network| DB[(PostgreSQL and PostGIS)]
    Migrator[Alembic job] -->|DDL as nexus_migrator| DB
    Worker[Scheduler worker] -->|Heartbeat and observations as nexus_app| DB
    Worker -->|HTTPS on collector egress| USGS[USGS summary feed]
```

## Browser and HTTP

React and TypeScript power the Vite application. Tailwind owns the theme and layout, and Lucide supplies UI icons. The browser handles Overview, ATLAS, and future-module routes. Nginx and Vite serve the application shell on direct visits to client routes and keep `/api/` on the same origin. TanStack Query refreshes health and stored earthquake views while the page is active.

MapLibre loads as a separate browser chunk with a same-origin worker asset. It uses `map-config.json` for the OpenFreeMap style URL and renders generated or bundled GeoJSON overlays with stable source and layer IDs. Overlays are installed after each style change. The same selection updates the map highlight, event stream, and inspector. A resize observer updates the canvas whenever its panel changes size. Navigation away from Overview removes the map, observer, store subscription, and pending style request.

The browser falls back to a local Natural Earth style if OpenFreeMap initial loading or tile requests fail. Production content security policy permits basemap requests to the public OpenFreeMap tile origin and the application origin. The browser contacts OpenFreeMap for map assets and uses the same-origin API for stored USGS observations.

Zustand separates persisted display preferences from the current selection, camera position, filter, and demo mode. ATLAS and Overview share an earthquake query and selection. The map clusters retained earthquake points at lower zoom levels and keeps synthetic demo features in a separate source.

| Route | Meaning |
| --- | --- |
| `GET /api/health` | Returns `200` and `{"status":"ok"}` when the API process responds |
| `GET /api/ready` | Returns `200` and `{"status":"ready"}` after a database connection, PostGIS function call, and Alembic revision check |
| `GET /api/ready` during failure | Returns `503` and `{"status":"unavailable"}` |
| `GET /healthz` | Nginx process check in production |

Application settings use Pydantic validation. SQLAlchemy and psycopg use a bounded connection pool and statement deadlines in readiness, worker checks, and ATLAS reads. HTTPX fetches the USGS snapshot. GeoAlchemy2 defines the WGS84 point field and the spatial filters use PostGIS. [ATLAS API](ATLAS_API.md)

## Data ownership

The official PostgreSQL/PostGIS image initializes the extension in `public`. On a fresh volume the bootstrap script creates separate `nexus_admin`, `nexus_migrator`, and `nexus_app` login contexts. `nexus_migrator` owns the `nexus` schema. The one-shot `migrate` service runs `alembic upgrade head` before the API and worker start. Runtime can read the Alembic version and read, insert, and prune heartbeat rows. The browser-facing container never joins the `data` network.

The worker calculates its heartbeat slot using the database's clock, so multiple processes agree on the same UTC boundary. A primary key on `(job_name, scheduled_at)` and a transactional insert make the heartbeat idempotent. The worker retains seven days of heartbeat rows and checks recent activity for container health.

The collector adapter contract holds source identity, URL, interval, normalization, and persistence. A per-source PostgreSQL advisory lock excludes concurrent runs, including the development CLI. The persisted attempt timestamp determines the next due poll across worker restarts. Fetches use a byte limit, bounded retries with exponential backoff, and a per-request deadline. A background thread keeps HTTP off the heartbeat loop. Event upserts and successful source status commit together. Failed collection records a diagnostic code and failure counts while retaining the last successful data.

Migration `0002_earthquakes` creates source state and observations. The app role receives select, insert, and update on both, plus identity sequence usage. The uniqueness constraint covers source plus original event ID. A GiST geometry index supports WGS84 bounding boxes, including antimeridian splits. A B-tree on occurrence time and ID supports bounded ordered reads. API reads use a read-only snapshot per request. Ingestion retains observations after they leave the rolling feed.

## Resource envelope

The production steady-state hard caps sum to 1,664 MiB. The one-shot migration has a separate 256 MiB limit. Host Docker overhead and filesystem cache are outside that service total.

| Service | Memory cap |
| --- | ---: |
| PostgreSQL/PostGIS | 896 MiB |
| FastAPI | 384 MiB |
| Worker | 256 MiB |
| Nginx | 128 MiB |

The `api` and `data` networks are internal. The web service joins the separate `edge` network for its loopback port. Only the worker joins `collector_egress`. The USGS adapter uses its exact HTTPS URL, ignores ambient proxies, and rejects redirects. The Docker egress network permits internet reachability by the worker process.
