# STORM weather data

Phase 5A collects official alerts, station observations and forecasts from the
NOAA National Weather Service (NWS), global model forecasts from Open-Meteo,
and radar catalog metadata from NOAA nowCOAST and the Iowa Environmental
Mesonet (IEM). Phase 5C adds on-demand place search and point forecasts for
arbitrary map locations, both through the API and bounded Open-Meteo caches.
Apart from those two routes, the browser reads stored records; it never contacts
a provider. Aviation weather (METAR, TAF and airport reference data) stays in
the existing SKYLINE pipeline and is not duplicated here.

## Collection schedule

| Product | Default interval | Setting |
| --- | ---: | --- |
| Active alerts | 180 s | `NEXUS_STORM_ALERT_INTERVAL_SECONDS` |
| Station observations | 600 s | `NEXUS_STORM_OBSERVATION_INTERVAL_SECONDS` |
| Radar catalog | 300 s | `NEXUS_STORM_RASTER_INTERVAL_SECONDS` |
| Location forecasts | 1,800 s | `NEXUS_STORM_FORECAST_INTERVAL_SECONDS` |
| Station metadata | 86,400 s | `NEXUS_STORM_STATION_METADATA_INTERVAL_SECONDS` |
| NWS grid resolution | 14 days per location | `NEXUS_STORM_GRID_REFRESH_DAYS` |

Only the configured stations are polled (`NEXUS_STORM_STATIONS`, default
`KDCA,KIAD,KBWI,KATL`), never the full NWS station set. A forecast cycle
collects one enabled location — configured or browser-added, oldest attempt
first, then by priority and slug — so every saved location is refreshed in turn
and a single cycle stays bounded. Each provider has an independent advisory
lock, a persisted attempt timestamp, an exponential backoff, `Retry-After`
handling, a persisted cooldown on throttling, and a rolling 24-hour request
ledger.

| Budget | Default per rolling 24 h |
| --- | ---: |
| NWS | 2,000 requests |
| Open-Meteo | 1,500 requests |
| Radar catalogs | 2,000 requests |

Retries consume the same ledger. With the defaults, the schedule spends about
480 NWS, 192 Open-Meteo and 576 radar requests per day before retries.

## NOAA National Weather Service

Base: `https://api.weather.gov`. Endpoints used: `/points/{lat},{lon}` for grid
resolution, the returned gridpoint `forecast` and `forecast/hourly` URLs,
`/stations/{id}`, `/stations/{id}/observations/latest` and
`/alerts/active?area=DC%2CMD%2CVA%2CGA` (one comma-separated area filter, never
repeated parameters). Official alert geometry may be supplied directly as a
Polygon or MultiPolygon. When it is not, the adapter reads `affectedZones`
(preferring the official URLs) and falls back to UGC zone identifiers, then
fetches `/zones/{type}/{id}` and unions those boundaries. Zone requests share
the NWS alert budget and are capped per collection.

NWS requires an identifying `User-Agent` with contact information.
`NEXUS_STORM_USER_AGENT` defaults to a generic NEXUS string; set an operator
contact before deployment. Every request sends `Accept` for the expected media
type; failures are logged locally.

Responses are cached by `ETag`/`Last-Modified` per provider and product. A
`304 Not Modified` records a successful attempt without rewriting rows, and a
forecast `304` advances the stored run's `last_confirmed_at`. `Cache-Control`
`max-age` and `Expires` bound the next request, but never beyond the configured
polling interval, so a long provider cache does not starve the schedule.

Hourly series are capped at `NEXUS_STORM_FORECAST_HOURS` (72) and daily series
at `NEXUS_STORM_FORECAST_DAYS` (7). Values the provider omits stay null; they
are never zero-filled. NWS `windSpeed` ranges are converted to km/h and keep
the low and high bounds in `source_metadata`.

Alert collection is scoped by state (`NEXUS_STORM_ALERT_AREAS`, default
`DC,MD,VA,GA`) because the national feed is large; the adapter sends those
areas as one comma-separated `area` parameter. A same-scope poll that no longer
lists an alert sets `withdrawn_at`; a NWS `Cancel` message sets `cancelled_at`,
which is never cleared. Expiration derives from `expires` or `ends`, whichever
is present. CAP messages whose `status` is not `Actual` (for example `Test`,
`Exercise`, `Draft` or `System`) are counted and logged but never stored as
operational warnings. A missing status is accepted for provider compatibility.

The station payload reports `county` as a zone URI, so the adapter stores the
zone identifier (for example `GAC063`) in `county_zone` and leaves `county`
null rather than persisting a URL as a place name. `state` is null when NWS
omits both `state` and `relativeLocation`.

## On-demand place search and point forecasts

`GET /api/storm/geocode` calls
`https://geocoding-api.open-meteo.com/v1/search` through the same host
allowlist, no-redirect policy, byte cap and timeout used by the point proxy.
Queries are whitespace-normalized, results are validated (name, finite
coordinates, optional timezone and population), and the cache holds 256 entries
for 24 hours in process. This is the only geocoding provider used by the UI.

`GET /api/storm/point` calls `https://api.open-meteo.com/v1/forecast` with
seven forecast days and `past_hours=24`, returning hourly and daily model values
for an arbitrary point. It also attaches the nearest stored NWS station within
100 km and its bounded observation history, but never merges those measurements
into the model series. Coordinates are normalized to three decimals and the
128-entry cache expires after ten minutes; per-key locks coalesce concurrent
identical requests. The API container, not the browser, needs outbound HTTPS to
`geocoding-api.open-meteo.com` and `api.open-meteo.com` for these routes.

Neither route writes a saved location, a forecast run or a provider ledger entry.
A provider failure returns `503`; the caller does not receive fabricated values.

## Open-Meteo

Base: `https://api.open-meteo.com/v1/forecast`. The request pins
`temperature_unit=celsius`, `wind_speed_unit=kmh`, `precipitation_unit=mm`,
the location's IANA timezone, `forecast_days`, `past_hours=0` and the model list
(`NEXUS_STORM_OPEN_METEO_MODEL`, default `best_match`). Point forecasts use the
provider's `auto` timezone. The response is local wall-clock time; NEXUS
subtracts `utc_offset_seconds` before storing UTC. Hourly variables:
temperature, apparent temperature, relative humidity, dew point,
precipitation, precipitation probability, wind speed, wind direction, wind
gusts, `pressure_msl`, `surface_pressure`, cloud cover, visibility and weather
code. Daily variables: weather code, temperature max/min, apparent temperature
max/min, precipitation sum, precipitation probability max, sunrise, sunset and
wind maxima.

Units are validated against the provider's own `<hourly>_units` and
`<daily>_units` objects; an unexpected unit rejects the response instead of
mis-scaling values. `pressure_msl_hpa` and `surface_pressure_hpa` are separate
columns and separate API fields, never merged.

Open-Meteo does not report a model run or issuance time. `storm_forecast_runs`
stores `requested_model` (`best_match` by default), `model_echoed: false` and
the retrieval time; `issued_at` stays null. These rows are model output and are
never presented as measured observations.

Sunrise and sunset are preserved as provider wall-clock `HH:MM` strings in
`source_metadata`. Open-Meteo's hourly and daily timestamps are local wall-clock
values when a timezone is requested, so normalization subtracts the payload's
`utc_offset_seconds` before storing UTC. This identifies the correct local hour
and day without treating a local clock string as UTC. A cached point result is
not a new provider issuance and is never written to the forecast archive.

The free endpoint reported `X-RateLimit-Limit: 600` per minute during
verification. NEXUS additionally enforces its own daily ledger so a restart or
manual run cannot exhaust the shared quota.

## Radar catalog metadata

The worker stores availability, timestamps, coverage and attribution. It does not
download imagery. Phase 5B serves individual tiles from the API on demand, only
for stored frames, through a bounded allowlisted proxy.

**NOAA nowCOAST** serves WMS 1.3.0 capabilities at
`https://nowcoast.noaa.gov/geoserver/observations/weather_radar/wms`. Five
layers carry a time dimension and are catalogued: CONUS, Alaska, Hawaii,
Caribbean and Guam base reflectivity mosaics. Frames are advertised in
ISO-8601 UTC roughly every four minutes; the newest
`NEXUS_STORM_RASTER_FRAME_LIMIT` (36) frames per layer are retained. The
capabilities document supplies EPSG:3857, EPSG:4326 and CRS:84 bounds. Frame
URLs are GetMap templates with `CRS:84` bounds and a `time` parameter, used by
the Phase 5B tile proxy. The worker requests only the capabilities document;
when a stored frame is displayed, the API builds one `GetMap` request per tile,
and the browser never contacts nowCOAST.

**Iowa Environmental Mesonet** publishes a TMS catalog at
`https://mesonet.agron.iastate.edu/json/tms.json` describing
`ridge_uscomp_n0q` and `ridge_uscomp_n0r`, each with a `layername` and
`utc_valid`. Archive tiles are immutable for 14 days at
`/c/tile.py/1.0.0/{layer}/{z}/{x}/{y}.png`; the latest mosaic uses `/cache/`
with a five-minute cache. Coverage is the documented CONUS composite extent.
The API substitutes tile coordinates for stored frames; the worker never
downloads imagery.

Both catalogs are parsed with XML entity expansion disabled (nowCOAST) and
strict JSON schema checks (IEM). A catalog that advertises no layers raises a
provider error rather than storing an empty success.

## Stored tables

| Table | Purpose |
| --- | --- |
| `storm_stations` | NWS station metadata, WGS84 point, optional SKYLINE ICAO link |
| `storm_station_observations` | Measured observations, unique by station and observation time |
| `storm_locations` | Saved forecast locations, `origin` (`config`/`user`), NWS grid and zone resolution state |
| `storm_forecast_runs` | One issuance per location, provider and product with provenance and content hash |
| `storm_forecast_values` | Hourly and daily time series belonging to a run |
| `storm_alerts` | Official alert text, lifecycle timestamps and scope |
| `storm_alert_geometries` | Polygon and zone geometries, separate from alert text |
| `storm_alert_versions` | Content-hash snapshots of each stored official alert update |
| `storm_zones` | Cached official NWS zone boundaries with provenance and fetch time |
| `storm_raster_products` | Catalogued radar products, coverage, license and URL template |
| `storm_raster_frames` | Available frame timestamps and retrieval metadata |
| `storm_provider_health` | Per-provider product state, cooldown, cache validators and last counts |
| `storm_provider_requests` | Rolling request ledger used for budgets |

All timestamps are UTC `timestamptz`. Every normalized row carries `provider`
and `source_metadata`, and observation, forecast and alert rows also carry
`normalization_version`. Spatial columns use SRID 4326 with GiST indexes; time
and lookup columns use B-tree indexes. Unique keys make ingestion idempotent:
station identifier per provider, station plus observation time, location plus
provider and product plus content hash, alert provider plus provider alert ID,
and product plus frame time.

Retention defaults: observations 30 days, forecast runs 14 days, alerts 180
days after withdrawal, cancellation or expiry, raster catalog metadata 48 hours,
and the provider request ledger 14 days. All five are configurable with
`NEXUS_STORM_*_RETENTION_*`; `NEXUS_STORM_PROVIDER_LOG_RETENTION_DAYS` controls
the ledger. The raster window stores only frame timestamps, URLs and metadata,
not image bytes; rendered images are cached in memory and on disk for at most
six hours under byte and file-count caps. Pruning runs with the collection that
owns the data and never touches the newest forecast run for a location.

Alert version rows follow their alert's retention through the cascade. Cached
zone boundaries are retained as reference geometry and refreshed when a future
alert requests them; they are not treated as live alert status.

Migration `0007_storm_saved_locations` adds `storm_locations.origin` with a
`config`/`user` check constraint and grants `DELETE` to the runtime role. Rows
from `NEXUS_STORM_LOCATIONS` are `config`; browser-added rows are `user`.
Configured rows keep their priority across worker syncs but reject browser
rename and delete. Deleting a user row cascades to its forecast runs and values;
observations and alerts are independent. At most 20 user rows may exist by
default (`NEXUS_STORM_SAVED_LOCATION_LIMIT`, maximum 50), while up to eight
configured rows are separate.

Migration `0008_storm_alert_intelligence` adds the official office, references,
source URL, content hash and display priority to `storm_alerts`; geometry
quality and resolved-zone provenance to `storm_alert_geometries`; and the
`storm_alert_versions` and `storm_zones` tables. Zone boundaries are fetched
only for alerts without a direct provider polygon, capped by
`NEXUS_STORM_ZONE_FETCH_LIMIT` per collection, cached with source URL and
metadata, and reused by later alerts. A failed zone request leaves the alert
listed without geometry or labels it `zone_partial`; it never blocks collection
of the remaining alerts.

The migration grants `SELECT`, `INSERT`, `UPDATE` and `DELETE` on
`storm_alert_versions` and `storm_zones`, plus sequence usage, to `nexus_app`.
Only the migrator role owns the new tables and columns.

Each successful alert upsert also records a snapshot keyed by alert and content
hash. That preserves the current message and every later update, while a
same-scope successful poll marks missing alerts `withdrawn`. NWS cancellation
messages set `cancelled_at`; neither status is cleared by a later provider
request. Direct provider geometry is stored as supplied. A zone-derived union
is used only when official zone boundaries are available, and all source and
resolved zone identifiers remain on the geometry row.

## Forecast issuance

A run is identified by a SHA-256 digest of the provider, product, model,
issuance time and canonical point values. Re-collecting an identical payload
updates `last_confirmed_at` and provenance instead of inserting a second run.
When the provider changes its forecast, a new run is inserted and the previous
one remains readable. NWS issuance time comes from the gridpoint `updateTime`;
Open-Meteo has none, which is recorded explicitly.

## Canonical units

| Quantity | Unit |
| --- | --- |
| Temperature and dew point | °C |
| Precipitation | mm |
| Pressure | hPa |
| Wind speed and gusts | km/h |
| Wind direction | degrees true |
| Visibility | m |
| Cloud cover, humidity, probability | % |
| Elevation and height | m |
| Coordinates | WGS84 degrees |

Unsupported or missing values are null at every layer.

## Atmospheric visualization data

Phase 5E does not add a table, migration or collector. Atmospheric fields and
satellite metadata are fetched on demand by the API and kept in bounded process
caches; satellite tiles also have a bounded on-disk cache. This keeps the
homelab from continuously ingesting global model or satellite archives. Field
metadata is lost on restart; already fetched immutable satellite tiles may
survive an API restart until their six-hour cache window or disk budget expires.

Model fields are genuine Open-Meteo ECMWF IFS 0.25° point forecasts requested
for a bounded viewport lattice. They are not provider raster grids, station
observations or a global GRIB download. The response records the model, source
resolution, requested lattice dimensions and actual spacing, forecast valid
times, fetched time, cache/stale state and missing values. `issued_at` is null
because the provider does not expose a model-run timestamp. The browser labels
all model times as forecast valid times and never as observations.

Atmospheric API units are canonical for their products: m/s for wind and gusts,
°C for temperature, hPa for MSL and surface pressure, millimetres for hourly
precipitation accumulation, and percent for humidity and cloud cover. Wind
direction is degrees true and means the direction the wind comes **from**;
drawn vectors and the inspector's travel bearing use the opposite direction.
Display-only conversion may show °F, inHg or mph. This differs from the stored
STORM forecast archive, which keeps all wind speeds in km/h for its own
contract; atmospheric values are separate on-demand products.

Precipitation is accumulated during the forecast valid hour, not a rate and
not radar reflectivity. MSL pressure and surface pressure are separate fields;
surface pressure follows terrain and is not reduced to sea level. Contours are
derived only from the sampled MSL field; no high/low centers are classified.

Satellite rows are NASA GIBS provider metadata: the short product ID, full GIBS
product, coverage, resolution, actual latest provider timestamp, up to 24
temporal frames and attribution. Tiles are proxied individually and kept in a
512-entry in-process LRU plus a 128 MiB / 512-file disk cache under the API
container's OS temp directory. The browser does not receive a GIBS URL or call
GIBS directly. Visible
Band 2 is marked daylight-only; GeoColor and clean infrared remain available at
night. Satellite cloud imagery is never stored or labelled as precipitation
radar.

## Limitations

- Alert coverage is limited to configured states; a nationwide feed is not
  polled. The inspector states when no stored alert intersects the point.
- Station observations cover the configured stations only. Nearby conditions
  come from a station, not from the operator's exact location. A measurement
  older than 90 minutes (or three collection intervals, if longer) is marked
  stale even though the collector polls more often.
- On-demand geocode and point caches are process-local and are not counted in
  the worker request ledger. Multiple API replicas cache separately, and a
  restart starts cold; the frontend debounces and reuses query results but no
  server-side quota stops a client from requesting many distinct points.
- Open-Meteo rows identify the requested model, not a provider-reported run.
- Radar frames are provider frames only. Tiles are rendered from the
  provider's own imagery; missing steps stay gaps and future radar is never
  extrapolated.
- IEM publishes one composition per collection, so its archive grows only while
  the worker runs. nowCOAST supplies 36 frames per layer on a fresh install.
- NWS and Open-Meteo forecasts can be revised or delayed; freshness fields make
  the difference visible instead of hiding it.
- Atmospheric model fields are sampled and capped at 225 coordinates; the
  inspector reports the nearest original sample rather than claiming
  street-level precision. A field request must be refreshed after a viewport
  change. No animated particle field is generated from the coarse lattice.
- Satellite availability, cadence and latency belong to NASA GIBS/NOAA. The
  latest image is delayed, gaps stay unavailable, visible imagery is usable only
  in daylight, and the atmospheric field cache is process-local; the bounded
  satellite tile disk cache is a disposable cache, not a historical archive.

[STORM API](STORM_API.md) · [Operator configuration](DEPLOYMENT.md#configure-storm)
