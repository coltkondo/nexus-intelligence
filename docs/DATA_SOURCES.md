# Data sources

## Phase 1

The console serves Natural Earth's 1:110m land polygons directly from `frontend/public/data/ne_110m_land.geojson`. The file is unchanged from Natural Earth Vector v5.1.2. It is public domain and provides a low-resolution basemap suitable for global context. [Pinned source](https://github.com/nvkelso/natural-earth-vector/blob/v5.1.2/geojson/ne_110m_land.geojson) · [Terms of use](https://www.naturalearthdata.com/about/terms-of-use/)

SHA-256 `9e0729ee253ca7d7a5c4ae9395fb1902264c5377c52e224d13dd85010e2835d9`.

The coordinate grid is generated in the frontend. The API and worker produce operational checks and scheduler heartbeats. Phase 1 runtime used only local map assets.

## Geospatial workspace phase

The default basemap is OpenFreeMap Dark. The browser loads the style, tiles, sprite, and glyph assets from `tiles.openfreemap.org`. MapLibre displays the attribution supplied by the provider, including OpenMapTiles and OpenStreetMap. The bundled Natural Earth land geometry supplies the fallback and local-only basemap. [OpenFreeMap setup](https://openfreemap.org/quick_start/) · [OpenFreeMap attribution and terms](https://openfreemap.org/#attribution)

Presets and the local selector use a small bundled catalog of approximate city centers and regional bounds. These are reference locations. Opt-in synthetic examples exercise the map, filters, and inspector separately from USGS observations and reset on reload.

## USGS earthquakes

The worker reads the official worldwide past-day GeoJSON summary. USGS updates this feed every minute. NEXUS polls every five minutes by default and keeps records after they disappear from the rolling feed. Coverage begins with the first successful snapshot and may contain gaps. [USGS feed](https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson) · [USGS format](https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php)

The adapter accepts features classified by USGS as an `earthquake`. It reads longitude, latitude, and optional depth in kilometers. USGS epoch milliseconds become UTC timestamps. An invalid event ID, position, or occurrence time drops that feature. Missing or invalid magnitude and depth stay unknown. Negative magnitudes and shallow negative depths are accepted within the adapter's validation bounds. The archive stores selected scalar metadata and a validated or canonical USGS event-page link. An older source revision cannot replace a newer one.

Source timestamps describe when an event occurred or USGS updated it. First and last observed timestamps describe collection by this NEXUS installation. Collection health tracks the upstream snapshot generation time and successful local commits separately. USGS results may be revised or delayed.

## adsb.lol aircraft observations

SKYLINE uses the adsb.lol v2 point query at `https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}`. The official schema specifies a circle with radius in nautical miles and a response containing `ac`, `now`, `total` and `msg`. NEXUS defaults to a 45 NM radius around Washington, DC and a 40 NM radius around Atlanta, Georgia. Coverage comes from volunteer receivers and varies with geography, altitude, and network availability. [Interactive API documentation](https://api.adsb.lol/docs) · [OpenAPI schema](https://api.adsb.lol/api/openapi.json)

The adapter accepts valid WGS84 positions with reported position age up to two minutes. It uses the feed's Unix millisecond timestamp minus the reported position age to estimate when the fix was observed. It retains the provider's six-character hexadecimal address and `~` prefix for non-ICAO addresses. Optional fields with missing or invalid values stay unknown. Feet become meters, knots become meters per second, and feet per minute become meters per second. The feed's barometric `ground` value is stored as an explicit ground observation. [Provider API and schema guide](https://www.adsb.lol/docs/open-data/api)

The provider documents 500 anonymous requests per 24-hour window per IP, shorter burst limits, and optional `x-api-key` authentication for assigned quotas. NEXUS locally reserves a conservative 350 requests in a rolling 24-hour window by default, across both regions, retries, development manual runs, and worker restarts sharing the same database. The two default ten-minute polls schedule 288 requests per day, leaving 62 reservations for retries and manual runs in a normal 24-hour cycle. A provider 429 applies a shared persisted cooldown based on `Retry-After`. Other workloads using the same provider identity or public IP may consume provider quota outside NEXUS. [Provider API and rate limits](https://www.adsb.lol/docs/open-data/api) · [Free API overview](https://www.adsb.lol/docs/open-data/free-adsb-api)

Each successful regional collection also stores aggregate observed-aircraft counts for that region: total, airborne, ground, and unknown ground status. These derived counts follow the same retention window as detailed fixes and describe only aircraft present in that snapshot within receiver coverage.

Attribute as **Aircraft data from adsb.lol, available under ODbL 1.0**. Preserve provider and license links in downstream displays and exports. Public use or redistribution of a derivative database can require share-alike and access to the derivative database or an alteration file under ODbL. The provider offers the data as-is. OpenSky is outside this integration and automated use requires an appropriate license. [adsb.lol privacy and licensing](https://www.adsb.lol/docs/privacy-license) · [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/)

The automated fixture is a small redacted excerpt of a recorded provider response. It contains synthetic identifiers and rounded coordinates for testing only. The running service uses the provider to collect real observations. [SKYLINE API](SKYLINE_API.md)

Phase 4B renders the local SKYLINE archive and latest snapshot. Aircraft, trail and summary reads from the browser spend no provider quota. The interface displays collection cadence, stale observations and source attribution. A copied aircraft record includes its observation time, source and ODbL notice.

Phase 4B.1 optionally projects recent airborne observations on the client. An estimate advances only reported speed and track, using source observation time. The defaults expire sixty seconds after the observation, or twenty seconds below 5,000 feet, then display the confirmed fix. The ten-minute provider default produces long periods outside these limits. Frontend synchronization does not increase provider collection frequency. Estimated positions stay out of the database, authoritative trails and measurement charts.

The radar still uses approximate airport camera presets. Phase 4C adds separate, validated OurAirports reference records for KDCA, KIAD, KBWI, and KATL, including runway geometry. The airport workspace uses those records and does not present them as live operational airport status.

## OurAirports airport and runway reference

Phase 4C imports a versioned OurAirports extract for the configured airports. The source files are the public airport and runway CSVs. The bundled dataset is `ourairports-2026-11-26+9cd57b5d5553`, retrieved December 7, 2026, with 4 airports and 16 runways. [OurAirports data](https://ourairports.com/data/) · [Data dictionary](https://ourairports.com/help/data-dictionary.html)

OurAirports publishes this data as public domain. NEXUS retains the source URL, dictionary URL, license, retrieval time, dataset version, and airport/runway SHA-256 digests in `nexus.airport_datasets`. Runway headings are true headings; runway designators are published magnetic designators. Coordinates and numeric measurements are range-checked, and missing values remain unavailable. Reference data is not live closure, lighting, or operational status. [Airport reference documentation](AIRPORT_REFERENCE.md)

## NOAA Aviation Weather Center METAR and TAF

The worker reads the AWC data API's decoded JSON for METAR and TAF, batches all configured ICAO identifiers into one request per product, retains the original raw report text, and stores normalized fields. [AWC Data API](https://aviationweather.gov/data/api/) · [METAR endpoint](https://aviationweather.gov/api/data/metar) · [TAF endpoint](https://aviationweather.gov/api/data/taf)

The default schedule is a METAR batch every 600 seconds and a TAF batch every 1,800 seconds. Four airports therefore schedule about 144 METAR and 48 TAF requests per day (192 total, excluding retries) against a 500-request local daily budget. Requests use a descriptive User-Agent, bounded timeout, retries with jitter, `Retry-After`, a persisted cooldown, a shared database ledger, and worker-only scheduling. The browser never contacts AWC. A successful response is not treated as complete station coverage; missing stations and invalid rows are reported without overwriting the last valid observation.

NOAA attribution is shown in the interface and API. Aviation weather can be delayed, corrected, or unavailable and is not an official weather briefing. [Weather interpretation and freshness](AVIATION_WEATHER.md)

## Derived airport analytics

Airport nearby counts and historical buckets are derived from the existing confirmed SKYLINE aircraft archive; they add no provider requests. Distances use PostGIS geography with 1,852 meters per nautical mile. Wind components are calculated from stored true wind direction and OurAirports true runway headings. Experimental runway inference uses only stored confirmed airborne fixes and never client estimates. [Methodology and limitations](AIRPORT_ANALYTICS.md)

## NOAA National Weather Service weather

STORM reads the official NWS API at `https://api.weather.gov` for active alerts, station metadata, latest observations, grid resolution and hourly/daily forecasts. [NWS API](https://www.weather.gov/documentation/services-web-api) · [Terms and disclaimer](https://www.weather.gov/disclaimer)

NWS asks clients to identify themselves with a `User-Agent` containing contact information. NEXUS defaults to `NEXUS-Intelligence/0.1 (self-hosted weather intelligence)` and `NEXUS_STORM_USER_AGENT` should carry an operator contact before deployment. Requests use bounded timeouts, exponential backoff with jitter, `Retry-After`, a persisted cooldown after throttling and a rolling 2,000-request daily ledger. `ETag`/`Last-Modified` validators are stored per provider and product, and `304` responses count as successful attempts. Provider `Cache-Control` and `Expires` bound the next request but never exceed the configured polling interval.

Alert collection is scoped to `NEXUS_STORM_ALERT_AREAS` (default `DC,MD,VA,GA`) rather than the national feed. Stations are limited to `NEXUS_STORM_STATIONS` (default `KDCA,KIAD,KBWI,KATL`); NEXUS never polls every station. Grid resolution is cached per location for 14 days. Missing or unsupported fields are null. NWS reports `county` as a zone URI, so the zone identifier is stored and the URL is not persisted as a name.

NOAA data is a U.S. Government work in the public domain and is attributed in API responses. Forecasts and alerts can be revised, delayed or unavailable and are not an official briefing.

## Open-Meteo model forecasts

STORM requests `https://api.open-meteo.com/v1/forecast` for configured and browser-saved locations with Celsius, km/h, millimetres, the location's IANA timezone and an explicit model (`best_match` by default). Hourly variables cover temperature, apparent temperature, humidity, dew point, precipitation, precipitation probability, wind, gusts, mean-sea-level pressure, surface pressure, cloud cover, visibility and weather code; daily variables cover maxima/minima, precipitation, sunrise/sunset and wind. Hourly and daily timestamps are converted from the provider's local wall clock to UTC with its `utc_offset_seconds`, so they identify the correct local hour and day while storage remains UTC. [Open-Meteo API](https://open-meteo.com/en/docs) · [License](https://open-meteo.com/en/license)

Units are validated against the provider's own unit objects, and pressure at mean sea level is stored separately from surface pressure. Open-Meteo does not publish a model run time, so `issued_at` is null and the row records the requested model with `model_echoed: false`. These rows are model output and are never presented as measured station observations. The free endpoint reported a 600-request-per-minute limit during verification; NEXUS also enforces a local 1,500-request daily ledger.

Open-Meteo data is provided under CC BY 4.0 with attribution “Weather data by Open-Meteo.com”.

### STORM atmospheric sampling

Phase 5E uses the same Open-Meteo forecast endpoint with an explicit `ecmwf_ifs025` model and millisecond wind units for a bounded atmospheric field request. Each request sends one comma-separated set of latitude/longitude coordinates from the viewport lattice and receives 24 hourly values for temperature, relative humidity, precipitation, cloud cover, MSL pressure, surface pressure, wind speed, wind direction and gusts. Units are validated from the provider response before normalization.

The source model is 0.25°; the display lattice is derived from the viewport and capped at 7×7, 11×11 or 15×15 samples. Values between lattice points are interpolated only for raster rendering. The API does not claim a global model raster, does not persist the field and does not invent a model issuance time: `issued_at` is null and the returned times are forecast valid times. Precipitation is the model's hourly accumulation in millimetres, not a rate and not radar reflectivity. The free endpoint is non-commercial, requires attribution and is subject to provider rate limits; NEXUS uses a ten-minute cache and a bounded six-hour stale fallback. [Open-Meteo API](https://open-meteo.com/en/docs)

## NASA GIBS / NOAA GOES-East satellite

STORM reads NASA Global Imagery Browse Services WMTS products for NOAA GOES-East ABI GeoColor, clean infrared Band 13 and visible Band 2. NASA GIBS is a provider-rendered visualization service, not raw radiance data, radar or a model field. The API discovers the latest available timestamp from GIBS response metadata and publishes the provider's frame sequence; the browser requests only local proxied tiles. [NASA GIBS API](https://nasa-gibs.github.io/gibs-api-docs/) · [Earthdata policy](https://earthdata.nasa.gov/about/esdis/eso/standards-and-references/data-and-information-policy)

GeoColor is about 1 km imagery with a level-7 matrix; clean infrared is about 2 km with level 6; visible Band 2 is daylight-only and is never presented as useful nighttime imagery. The latest image is delayed by provider processing, gaps remain gaps, and satellite timestamps are actual provider observation times rather than request times. Satellite imagery is attributed as “Satellite imagery from NASA GIBS / NOAA GOES-East ABI” and is never labelled precipitation radar. The API allows only the GIBS host, refuses redirects, caps tile zoom at the product matrix level, validates the timestamp, bounds response size and caches tiles in process.

Phase 5C also calls the same forecast endpoint on demand for an arbitrary map point, with seven forecast days and the previous 24 hours, and calls `https://geocoding-api.open-meteo.com/v1/search` for place search. Responses are validated, host-allowlisted, redirect-refusing, byte-limited and cached in process (ten minutes for point forecasts, 24 hours for geocoding). They are not written to the forecast archive. The browser still calls only the local API, never Open-Meteo directly. [Geocoding API](https://open-meteo.com/en/docs/geocoding-api)

## NOAA nowCOAST radar catalog

STORM reads WMS 1.3.0 capabilities from `https://nowcoast.noaa.gov/geoserver/observations/weather_radar/wms` and catalogues the CONUS, Alaska, Hawaii, Caribbean and Guam base reflectivity mosaics. [nowCOAST map services](https://nowcoast.noaa.gov/help/mapservices.shtml)

Each layer advertises a time dimension in ISO-8601 UTC at roughly four-minute cadence, along with EPSG:3857, EPSG:4326 and CRS:84 bounds. NEXUS stores the newest 36 frames per layer, the coverage, CRS, image format, attribution and a GetMap URL template. The worker requests only the capabilities document. When a stored frame is displayed, the API requests that single tile through a bounded allowlisted proxy and caches it in memory; the browser never contacts nowCOAST. nowCOAST data is public domain U.S. Government work.

## Iowa Environmental Mesonet radar catalog

STORM reads the TMS catalog at `https://mesonet.agron.iastate.edu/json/tms.json`, which lists `ridge_uscomp_n0q` and `ridge_uscomp_n0r` with a `layername` and `utc_valid` timestamp. [IEM OGC services](https://mesonet.agron.iastate.edu/ogc/) · [Disclaimer](https://mesonet.agron.iastate.edu/disclaimer/)

Archive tiles are available for 14 days with immutable cache headers; the latest mosaic uses a five-minute cache. NEXUS stores the layer name, frame time, documented CONUS coverage, CRS, attribution and XYZ tile template. As with nowCOAST, the worker never downloads imagery; the API fetches individual tiles for stored frames on demand and holds them in a bounded in-process cache. IEM data is provided by Iowa State University under its terms of use and is attributed in API responses.

## Onboard future sources

For each proposed connector, document the publisher, license, attribution, expected update cadence, rate limits, authentication, geographic coverage, and retention. Use an explicit host allowlist, bounded requests, schema validation, and idempotent writes. Keep source timestamps and ingest timestamps distinct. Handle external text and geometry as untrusted values. Evaluate each source's redistribution and privacy requirements before processing or publishing data.
