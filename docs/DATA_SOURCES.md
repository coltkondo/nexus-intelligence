# Data sources

## Phase 1

The console serves Natural Earth's 1:110m land polygons directly from `frontend/public/data/ne_110m_land.geojson`. The file is unchanged from Natural Earth Vector v5.1.2. It is public domain and provides a low-resolution basemap suitable for global context. [Pinned source](https://github.com/nvkelso/natural-earth-vector/blob/v5.1.2/geojson/ne_110m_land.geojson) · [Terms of use](https://www.naturalearthdata.com/about/terms-of-use/)

SHA-256 `9e0729ee253ca7d7a5c4ae9395fb1902264c5377c52e224d13dd85010e2835d9`.

The coordinate grid is generated in the frontend. The API and worker produce operational checks and scheduler heartbeats. The application makes no requests to external data providers during Phase 1 runtime.

## Onboard future sources

For each proposed connector, document the publisher, license, attribution, expected update cadence, rate limits, authentication, geographic coverage, and retention. Use an explicit host allowlist, bounded requests, schema validation, and idempotent writes. Keep source timestamps and ingest timestamps distinct. Handle external text and geometry as untrusted values. Evaluate each source's redistribution and privacy requirements before processing or publishing data.
