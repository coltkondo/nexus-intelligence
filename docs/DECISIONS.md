# Architectural decisions

| Decision | Rationale |
| --- | --- |
| A modular frontend and backend with a dedicated worker | API and scheduling have independent lifecycles and share the Python image and database code. |
| PostgreSQL 18 with PostGIS 3.7 | One spatial database covers storage, readiness, and scheduler coordination. The PG18 data volume is mounted at `/var/lib/postgresql`. |
| Bootstrap database roles and use a one-shot Alembic job | Schema changes run with a dedicated owner. The API and worker run with narrow database grants. |
| Store scheduler heartbeat claims in PostgreSQL | A database key and transaction cover replicas and restarts without adding a queue. |
| Serve static assets and the API on the same origin | Nginx and Vite keep the API private while providing one browser URL per environment. |
| Combine OpenFreeMap Dark and bundled Natural Earth geography | Use a detailed, attributed basemap with a local fallback and an explicit local-only preference. The browser sends basemap requests to the provider. |
| Keep display preferences and exercise data in the browser | Persist the preset, basemap, layers, and panel preferences. Clear the demo opt-in and synthetic selection on reload. |
| Use the existing worker for USGS snapshots | Bound requests, coordinate per source through PostgreSQL, and keep historical observations readable during provider failures. |
| Pin npm and Python dependencies and external container images | Lockfiles preserve transitive dependency versions, and image digests make the container base layers reproducible. |
| Set production container resource limits and separate network segments | The service caps leave host capacity for Ubuntu and existing services. The web service and database communicate only through the API. |

The PostGIS image series and its data mount follow the upstream image documentation. [Docker PostGIS](https://github.com/postgis/docker-postgis)
