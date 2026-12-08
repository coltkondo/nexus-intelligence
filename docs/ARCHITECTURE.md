# Architecture

```mermaid
flowchart LR
    Browser -->|Loopback HTTP| Web[Nginx or Vite]
    Web -->|Same-origin /api on api network| API[FastAPI]
    API -->|Readiness on data network| DB[(PostgreSQL and PostGIS)]
    Migrator[Alembic job] -->|DDL as nexus_migrator| DB
    Worker[Scheduler worker] -->|Heartbeat and observations as nexus_app| DB
    Worker -->|HTTPS on collector egress| USGS[USGS summary feed]
    Worker -->|Opt-in HTTPS on collector egress| ADSB[adsb.lol regional API]
    Worker -->|Batched HTTPS on collector network| AWC[NOAA Aviation Weather Center]
    Worker -->|HTTPS on collector egress| NWS[NOAA NWS alerts, stations and forecasts]
    Worker -->|HTTPS on collector egress| OM[Open-Meteo model forecasts]
    API -->|Bounded HTTPS on collector egress| GEO[Open-Meteo geocoding and point forecasts]
    Worker -->|Catalog metadata on collector egress| RDR[nowCOAST and IEM radar catalogs]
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
| `GET /api/release` | Returns the bundled release manifest plus image commit/build date/source; never returns environment values |
| `GET /healthz` | Nginx process check in production |

The release manifest is static at `backend/app/release_manifest.json`. The
backend image supplies `NEXUS_GIT_COMMIT` and `NEXUS_BUILD_DATE` as build
arguments; the API validates those values and marks a checkout without both as
`source=development`. The same non-sensitive data is shown in the existing
System status dialog. Deployment tooling reads the manifest for its supported
migration and upgrade origins but does not read the protected environment file.

Application settings use Pydantic validation. SQLAlchemy and psycopg use a bounded connection pool and statement deadlines in readiness, worker checks, and ATLAS reads. HTTPX fetches the USGS snapshot. GeoAlchemy2 defines the WGS84 point field and the spatial filters use PostGIS. [ATLAS API](ATLAS_API.md)

## Data ownership

The official PostgreSQL/PostGIS image initializes the extension in `public`. On a fresh volume the bootstrap script creates separate `nexus_admin`, `nexus_migrator`, and `nexus_app` login contexts. `nexus_migrator` owns the `nexus` schema. The one-shot `migrate` service runs `alembic upgrade head` before the API and worker start. Runtime can read the Alembic version and read, insert, and prune heartbeat rows. The browser-facing container never joins the `data` network.

The worker calculates its heartbeat slot using the database's clock, so multiple processes agree on the same UTC boundary. A primary key on `(job_name, scheduled_at)` and a transactional insert make the heartbeat idempotent. The worker retains seven days of heartbeat rows and checks recent activity for container health.

The collector adapter contract holds source identity, URL, interval, normalization, and persistence. A per-source PostgreSQL advisory lock excludes concurrent runs, including the development CLI. The persisted attempt timestamp determines the next due poll across worker restarts. Fetches use a byte limit, bounded retries with exponential backoff, and a per-request deadline. A background thread keeps HTTP off the heartbeat loop. Event upserts and successful source status commit together. Failed collection records a diagnostic code and failure counts while retaining the last successful data.

Migration `0002_earthquakes` creates source state and observations. The app role receives select, insert, and update on both, plus identity sequence usage. The uniqueness constraint covers source plus original event ID. A GiST geometry index supports WGS84 bounding boxes, including antimeridian splits. A B-tree on occurrence time and ID supports bounded ordered reads. API reads use a read-only snapshot per request. Ingestion retains observations after they leave the rolling feed.

### SKYLINE

The adsb.lol adapter shares the collector's bounded HTTP transport and per-source PostgreSQL advisory lock. The worker can poll ATLAS and SKYLINE independently while keeping its heartbeat responsive. Each SKYLINE region has its own persisted schedule. Before each outbound attempt the worker commits a quota reservation under the provider lock. A persisted provider-wide cooldown covers all regions after throttling. API reads use read-only transactions over stored observations and can neither spend quota nor queue provider work. [SKYLINE API](SKYLINE_API.md)

Migration `0003_skyline` adds aircraft identities, retained fixes, latest regional snapshot memberships, region configuration and health, provider cooldown state, and the request ledger. The composite aircraft-address and UTC fix-time key deduplicates history across overlapping regions. An aircraft address is an observation identity. Spatial points use WGS84 with GiST indexing and time-based B-tree indexing supports archive reads, expiry and quota windows. A successful snapshot updates membership, source status, and one retained count row in the same transaction. Failed collection keeps the previous snapshot. The worker prunes expired fixes in bounded batches, removes their snapshot references and orphaned aircraft, trims ledger entries after seven days, and deletes count rows outside the configured retention window.

Migration `0004_skyline_history` adds `skyline_region_snapshots`. Each row records the region, commit time, and total, airborne, ground, and unknown ground-status counts for one successful snapshot. The composite region and commit-time key preserves one row per collection, and a B-tree on commit time supports the bounded window read and retention delete. A region whose configured coverage changes loses its retained counts with its previous snapshot.

The migrator owns all SKYLINE tables. The shared runtime role gets select, insert and update on region and provider state, plus select, insert, update and delete on aircraft identities. Positions, memberships, count rows and quota entries permit select, insert and delete. The request identity sequence grants usage. Shared API database sessions enforce read-only transactions. Alembic applies these grants on upgraded and new databases.

The frontend reads the existing SKYLINE endpoints through relative `/api/skyline/` paths. TanStack Query caches observations, source state, regional totals, retained regional history, selected aircraft details and a bounded six-hour trail. Phase 4B.1 defaults to ten-second cache refreshes for aircraft, details, health and summaries, and thirty-second trail refreshes. The configurable base interval accepts five through 120 seconds. Automatic reads pause in hidden tabs and recover on focus or reconnection. Refresh cache performs local GET requests and leaves collection scheduling to the worker.

The shared MapPanel owns the map lifecycle for Overview, ATLAS and SKYLINE. Aircraft GeoJSON sources support clustering, symbol rotation, altitude colors, local-font labels, monitoring circles, airport references, a separate selected marker, and dashed trail segments. All overlays are restored on style load and disposed with the map. Ordinary pixel aircraft images are reused by color. Unknown track uses circles.

The optional motion engine keeps confirmed query data separate from derived render positions. A spherical geodesic projection uses a mean Earth radius of 6,371,008.8 meters and normalizes longitude across the antimeridian. Estimates require a valid source timestamp, reported airborne status, positive speed up to 800 m/s, valid track, and a fresh observation. Missing altitude uses the conservative low-altitude window. The default limits are sixty seconds airborne and twenty seconds below 1,524 meters. Expired estimates return to confirmed coordinates. Future or invalid observations are unavailable, source-stale observations disable estimation, and observations older than twenty minutes receive a client stale state.

A single map scheduler uses requestAnimationFrame and bounded timers, waits for MapLibre worker updates, skips unchanged source data and avoids offscreen projection. Low, Balanced and High cap submissions at five, fifteen and thirty updates per second. Actual cadence also depends on worker and rendering time. Hidden tabs stop scheduling, unmount cancels work, and reduced-motion preferences disable projection and reconciliation. React display clocks update once per second while visible.

New fixes within 500 meters of an existing estimate can reconcile for 500 ms. Large corrections snap to the new authoritative fix. A clock jump clears pending reconciliation. Follow mode preserves zoom and uses short camera transitions for small changes, snaps large corrections, and exits on manual pan or zoom, missing aircraft or stale data. The inspector disables Follow for aircraft that cannot be followed and states the reason. These transitions are visual estimates. Stored trails and charts never receive projected points.

SKYLINE renders at most 1,000 matching latest positions and 1,000 trail points. API region, search, altitude and speed filters apply before that cap. Ground status, type, freshness, sorting and thirty-row table pages apply to the returned snapshot. Displayed distributions are labeled with that coverage. Regional summary totals cover the selected region across the stored snapshot. Regional traffic history charts the retained per-region counts over a twenty-four-hour window, combining the newest snapshot from each enabled region within each configured collection interval when no region is selected. Disabled regions are excluded, and a coverage change clears the region's retained history. The chart states when the window contains no history or only one snapshot, labels combined points by interval rather than snapshot, and warns for every non-empty response when an interval includes fewer contributing regions than the enabled-region count returned with the history itself. Lines break where the collection cadence was missed.

Zustand stores aviation selection, follow state and filters across route navigation, and persists layer, label, airport and trail display toggles locally. Overview shares the aviation cache, stream and inspector. Opt-in exercise mode hides the aircraft map layer. Phase 4B adds no schema changes or dependencies.

## Airport intelligence

Phase 4C adds a separate airport subsystem rather than extending the aircraft collector. The worker imports the bundled OurAirports reference extract when the reference tables are empty, then batches configured ICAO identifiers into one METAR request and one TAF request on independent persisted schedules. The AWC adapter has its own provider ledger, cooldown, retry policy, timeout, User-Agent, and request budget. It shares the existing PostgreSQL advisory-lock and collector-worker patterns. The browser reads only stored airport, weather, runway, traffic, and inference data through `/api/skyline/airports*`; no browser request can trigger provider collection.

Migration `0005_airport_intelligence` creates `airport_datasets`, `airports`, `airport_runways`, `aviation_weather_observations`, `aviation_tafs`, `aviation_weather_state`, and `aviation_weather_requests`. Observations are unique by ICAO, observation time and report type; a correction updates the matching row and sets its correction flag, while a SPECI remains a separate report type. TAFs are unique by ICAO and issue time. Weather and request rows use bounded indexes for retention and ledger windows. The migration adds a GiST expression index `ix_nexus_skyline_positions_geography` on `(location::geography)` so airport proximity and traffic-history predicates use geodesic distance without duplicating aircraft storage. The migrator owns the new tables; `nexus_app` receives select/insert/update on reference, state and weather tables, delete only where retention needs it, and sequence usage. The migration preserves existing ATLAS and SKYLINE rows and never changes the volume or roles.

Airport weather normalization prefers provider-decoded values and preserves raw METAR/TAF text. Units are canonical in storage (UTC timestamps, meters, knots, Celsius, hPa/inHg) and converted only for presentation. Flight category is provider-reported when available; local derivation applies the U.S. ceiling/visibility boundaries conservatively and refuses to assert VFR when a required measurement is missing. Ceilings use the lowest broken/overcast layer or vertical visibility; few/scattered layers are not ceilings. TAF groups remain separate prevailing/TEMPO/BECMG/PROB structures with their own validity, so temporary conditions are never flattened into the prevailing forecast.

Runway geometry is generated from validated endpoint coordinates. Width is drawn only when published; otherwise the line is a centerline. Displaced thresholds are moved along the published true heading. Runway selection filters the airport runway, threshold, and label layers. Airport layers are installed and restored alongside the existing aircraft, ATLAS, and grid layers and share the MapLibre style-load and cleanup lifecycle. Aircraft and airport selections remain separate, so airport inspection does not alter follow mode, motion estimation, or aircraft selection behavior.

The airport UI is a lazy route inside the existing SKYLINE workspace. It reuses the shared MapPanel, airport camera presets, TanStack Query synchronization, Zustand persistence, source-health conventions, and NEXUS visual tokens. Airport preferences (favorites, last selected airport, radius, overlay toggles) live in browser storage only; there is no account system. The comparison table sorts measured values and leaves missing values last. Airport freshness distinguishes provider health, collection time, report time, and forecast validity. The browser displays server-provided ages and UTC timestamps to reduce clock-skew effects.

Nearby traffic and historical buckets query confirmed positions with PostGIS geography. Overlapping monitoring regions are deduplicated by aircraft identifier. Runway inference is a pure, explainable analysis over bounded stored fixes: corridor, threshold, alignment, height, cadence, and conflict checks produce qualitative evidence labels and explicit insufficient-evidence outcomes. It never writes to the aircraft archive or provider ledger and does not claim official runway status. [Airport reference](AIRPORT_REFERENCE.md) · [Weather](AVIATION_WEATHER.md) · [Analytics](AIRPORT_ANALYTICS.md)

## STORM weather data

Phase 5A adds a `backend/app/storm` package inside the existing application: configuration, a dedicated HTTP transport, provider adapters, a collector module and an API router. It reuses the worker heartbeat, PostgreSQL advisory-lock pattern, persisted schedules, request ledgers, cooldowns, retry policy and least-privilege roles. It does not introduce a second service, queue or database.

The shared collector transport returns decoded JSON and hides headers, so STORM has a small transport of its own. It returns status, headers, bytes and duration, honours `ETag`/`Last-Modified`, treats `304` as success, parses `Retry-After`, and rejects redirects and non-allowlisted hosts. Provider adapters normalize into dataclasses; the collector owns persistence and provider health.

Migration `0006_storm` creates eleven tables and their indexes. Spatial columns are WGS84 with GiST indexes; station observations are unique by station and observation time; forecast runs are unique by location, provider, product and recorded time; alerts are unique by provider and provider alert ID; raster frames are unique by product and frame time. Alert text and geometry live in separate tables so a malformed geometry cannot discard an official alert. Retention deletes run with the collector that owns the data, and the newest forecast run per location is always preserved.

A forecast run is keyed by a SHA-256 digest of provider, product, model, issuance time and canonical points. An identical payload updates `last_confirmed_at` and provenance; a changed payload inserts a new run and leaves the previous issuance readable. A `304` for a forecast confirms the newest stored run. Open-Meteo has no issuance time, so its runs store the requested model and a `model_echoed: false` flag rather than inventing one.

Alerts are collected for configured states. A same-scope poll that no longer lists an alert marks it withdrawn; a NWS cancellation marks it cancelled and is never cleared; expiration derives from the provider's expiry or end time. Withdrawal and cancellation are distinct so a re-issued alert is not hidden by an older cancellation.

Stored routes read and return `state` (`ok`, `degraded`, `unavailable`), `partial` and `issues[]` beside the data. Saved-location writes modify only `origin: user` rows; geocoding and point forecast routes make bounded provider lookups. Provider failures therefore surface as degraded responses or `503` with attribution and freshness, not as empty success or invented values. Only a database failure on a stored route yields `503` through the existing readiness dependency.

Phase 5B adds `frontend/src/features/storm/`, mounted at `/storm` inside the existing shell. It reuses the shared basemap, region presets, map panel, workspace preferences and navigation. Stored frames are fetched once per provider and range; playback state lives in a Zustand store outside React, and the map subscription swaps two raster sources without rerendering the workspace. Preferences persist in the existing browser store. The shared map installs radar layers only on `/storm` and removes them on teardown, leaving ATLAS and SKYLINE unchanged.

Radar rows are catalog metadata: products, frame timestamps, CRS, coverage, attribution and a URL template. Phase 5B adds `backend/app/storm/tiles.py`, a bounded imagery proxy on the API. A request must name a stored provider, product, zoom, tile and provider frame time; the proxy builds the upstream URL from an allowlisted host, caps zoom at 10 and responses at 2 MiB, allows eight concurrent fetches with a six-second timeout, and keeps a six-hour in-process LRU bounded to 512 entries and 64 MiB. The satellite cache has the same byte budget plus a 128 MiB / 512-file disk cap. Redirects and every other host are rejected. The browser requests only `/api/storm/radar/tiles/...` and never contacts a provider.

Phase 5C adds location intelligence on top of the same archive. `backend/app/storm/intel.py` owns the only on-demand provider calls: Open-Meteo geocoding and arbitrary-point forecasts. Both use a host allowlist, no redirects, bounded payloads and timeouts, schema validation, TTL caches and per-key locks that coalesce duplicate concurrent lookups. A point response attaches the nearest stored station, its bounded history and intersecting stored alerts, but keeps measured and modeled sections separate. Saved locations gain an `origin` (`config` or `user`); migration `0007_storm_saved_locations` permits browser CRUD for user rows while configured rows remain operator-owned. A browser point never creates a saved location or forecast run.

The Storm UI adds a clustered station layer, a location intel inspector, an hourly/daily/saved analysis drawer, seven coordinated SVG charts and URL parameters (`location`, `station`, `lat`/`lon`/`name`/`tz`). Query keys normalize coordinates, geocoding is debounced, and the analysis view reuses one `LocationIntel` response across the inspector, timeline and charts. The charts draw stored observations before now and model values after, using gaps for missing provider values; they never interpolate observations. Preferences and saved-location order remain in the existing browser and Postgres stores respectively.

Phase 5D keeps official alert text authoritative and extends the existing alert table instead of re-normalizing it in the interface. `backend/app/storm/alerts.py` derives only an application display priority and a warning/watch/advisory family from the official event; the NWS adapter preserves the provider description, instruction, issuing office, references, source URL and zone references. `collector.py` resolves missing direct geometry from cached official zone boundaries, stores zone provenance and quality on the geometry row, and writes content-hash version snapshots. A failed provider poll never runs the withdrawal sweep, and a degraded feed is returned with issues rather than treated as empty.

The shared map installs an official-alert GeoJSON source only in STORM. Fill and outline expressions use official severity, a stronger fill distinguishes warnings from watches/advisories, expiring alerts receive a slightly stronger outline, and a white outline tracks the selected alert. Labels are optional. The map and the console share the Zustand selection, visibility and focus bounds; `alertMap.ts` owns the MapLibre layers and hit testing. The event console and inspector read `/api/storm/alerts`, `/alerts/geojson` and `/alerts/{id}`, so no provider call is made by the browser and no summary is generated from the official text.

Phase 5E adds an on-demand atmospheric path rather than another collector. `backend/app/storm/atmosphere.py` owns an eleven-layer registry, a bounded viewport lattice over the Open-Meteo ECMWF IFS 0.25° point API, a ten-minute field cache with a six-hour stale fallback, NASA GIBS product discovery and a tile proxy. It reuses the STORM host allowlist and HTTP conventions, but writes nothing to PostgreSQL. The browser never contacts Open-Meteo or GIBS; it calls only `/api/storm/atmosphere/*`, so provider hosts stay out of the browser and every satellite tile is checked against an allowlisted product, timestamp and zoom.

The frontend keeps atmospheric activation, opacity, quality and selected times in a dedicated Zustand store. `atmosphereMap.ts` installs one image source per active scalar field, one GeoJSON source per wind/tip layer, a marching-squares GeoJSON source for MSL contours, and at most one satellite raster source. Layers are ordered below radar and alerts and above the grid, and each disabled layer removes its own source, layer and paint state. Style reloads rebuild only the active set. One field response serves every sampled layer; stacked fields reuse the same response and do not issue duplicate provider requests. Satellite products are mutually exclusive while model fields may stack.

Atmospheric time is not forced to equal radar time. Model valid time, radar provider frame time and GIBS observation time are displayed separately, with a mismatch notice when model and satellite differ by more than five minutes. A satellite control can align to the model time only when a real provider frame exists near it. Scalar rasters are rendered at up to 512 px from the sampled lattice; bilinear interpolation is used for display only, while point inspection reports the nearest original sample and its distance. No database migration or background atmospheric job was added.

Phase 5F adds a composition boundary instead of another ingestion path. `backend/app/storm/integration.py` reads the existing aircraft positions, trails, airports, METAR/TAF, stations, forecasts, alerts, geometries and raster catalog through bounded SQLAlchemy queries. It has no writer, scheduler or provider client. `backend/app/storm/contracts.py` describes the transport shapes future modules can consume: normalized geospatial event, alert lifecycle event, source health, saved-location intersection, historical query and timestamped layer. No broker or queue was introduced because the existing worker and PostgreSQL already own collection, scheduling and retention.

The shared map remains the only renderer. STORM reads the existing SKYLINE aircraft snapshot and trail hooks when its aviation overlay is enabled; it does not install a second ADS-B collector. SKYLINE reads the stored STORM radar frame, alert GeoJSON, satellite metadata and temperature field through existing routes. `frontend/src/features/skyline/weatherMap.ts` orders every weather layer before `skyline-estimate-segments`, the lowest aviation layer, and `frontend/src/features/integration/contracts.ts` holds the module-neutral layer registry so future modules reuse the same identities and timestamp rules.

Selection is deliberately shared through each module's existing store and URL: STORM uses `?aircraft=`, `?airport=` and `?alert=`; SKYLINE uses `?aircraft=` and its airport route. Aircraft context always resolves the latest confirmed fix, not the optional estimated-motion render position. Surface station observations, model forecasts, official aviation weather and radar reflectivity remain separate sections with explicit provenance and caveats. Regional analytics use one latest observation per in-region station; they are not area-weighted and do not derive precipitation coverage from radar imagery.

The Overview card uses the same `/api/storm/overview` response as the STORM status surface. It is an absolutely positioned overlay inside the existing map stage so adding it does not consume a grid row or shrink the map; details open over the event stream. A failed summary renders an explicit unavailable state rather than zero counts.

## Resource envelope

The production steady-state hard caps sum to 1,664 MiB. The one-shot migration has a separate 256 MiB limit. Host Docker overhead and filesystem cache are outside that service total.

| Service | Memory cap |
| --- | ---: |
| PostgreSQL/PostGIS | 896 MiB |
| FastAPI | 384 MiB |
| Worker | 256 MiB |
| Nginx | 128 MiB |

The `api` and `data` networks are internal. The web service joins the separate `edge` network for its loopback port. The worker and the API join `collector_egress`: the worker for collection, and the API only for the allowlisted radar tile proxy plus the geocoding and point-forecast routes. Adapters use fixed HTTPS provider hosts, ignore ambient proxies, and reject redirects. The optional adsb.lol key is passed only to the worker at runtime. The Docker egress network permits internet reachability by the worker process and, for the API, by those bounded routes alone.
