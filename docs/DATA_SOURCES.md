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

## Onboard future sources

For each proposed connector, document the publisher, license, attribution, expected update cadence, rate limits, authentication, geographic coverage, and retention. Use an explicit host allowlist, bounded requests, schema validation, and idempotent writes. Keep source timestamps and ingest timestamps distinct. Handle external text and geometry as untrusted values. Evaluate each source's redistribution and privacy requirements before processing or publishing data.
