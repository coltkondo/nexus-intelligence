# STORM API

All routes are relative to the application origin and live under
`/api/storm`. Most routes read stored records only and cannot trigger
collection. Two bounded exceptions, `/geocode` and `/point`, make on-demand
Open-Meteo requests for place search and arbitrary map points; both use small
in-process TTL caches. The [data source notes](STORM_DATA.md) describe provenance
and cadence.

## Conventions

- Timestamps are UTC ISO-8601 strings. `generated_at` is the database clock for
  that response.
- `state` is `ok`, `degraded` or `unavailable`. A degraded response still
  carries stored data, with `issues[]` and `partial=true` where the contract
  supports it.
- Provider failures produce `degraded` or `unavailable` plus an issue
  (`provider_error`, `stale`, `cooldown`, `never`), never a misleading empty
  `ok` list. An `ok` response with `items: []` means the filter genuinely
  matched nothing.
- Unknown resources return `404`. Invalid coordinates, bounding boxes, ranges,
  limits or patterns return `422`. Only a database failure returns `503`, from
  the shared readiness dependency.
- `bbox` is `west,south,east,north` in WGS84. Antimeridian boxes are split.
- `limit` caps at 500 on the list routes and 1,000 on station observations;
  defaults are stated per route. Every list response reports `truncated`.
- Attributions are returned with the data they describe.

## Routes

| Route | Purpose |
| --- | --- |
| `GET /api/storm/status` | Counts, newest timestamps, provider states and issues |
| `GET /api/storm/providers` | Per-provider product state, 24-hour request usage |
| `GET /api/storm/stations` | Station metadata with the latest observation |
| `GET /api/storm/stations/{identifier}/observations` | Observation history |
| `GET /api/storm/locations` | Saved forecast locations with grid state |
| `GET /api/storm/locations/summaries` | Compact comparison of every enabled location |
| `GET /api/storm/locations/{slug}/summary` | Location intelligence from stored forecasts and stations |
| `POST /api/storm/locations` | Add a browser-managed saved location |
| `PATCH /api/storm/locations/{slug}` | Rename, enable or reprioritize a saved location |
| `PUT /api/storm/locations/order` | Replace the saved-location order |
| `DELETE /api/storm/locations/{slug}` | Remove a browser-managed saved location |
| `GET /api/storm/geocode` | Bounded Open-Meteo place search |
| `GET /api/storm/point` | Cached forecast and nearby stations for any point |
| `GET /api/storm/forecast` | One stored forecast run and its values |
| `GET /api/storm/alerts` | Active and retained alerts |
| `GET /api/storm/alerts/geojson` | Active alert areas as a GeoJSON FeatureCollection |
| `GET /api/storm/alerts/{id}` | One alert with official text, geometry and history |
| `GET /api/storm/radar/frames` | Catalogued radar products and frames |
| `GET /api/storm/radar/tiles/{provider}/{product}/{z}/{x}/{y}.png` | Provider imagery through the bounded tile proxy |
| `GET /api/storm/layers` | Layer descriptors for the map |
| `GET /api/storm/aircraft/{address}/context` | Confirmed aircraft fix, trail, alerts, airports, station, forecast and radar context |
| `GET /api/storm/airports/{icao}/context` | Official METAR/TAF, alerts, station, forecast and radar context for an airport |
| `GET /api/storm/analytics/region` | Station-based regional alert, temperature, wind, pressure and forecast analytics |
| `GET /api/storm/overview` | Compact provider, warning, radar, saved-location and significant-alert summary |

### `GET /api/storm/status`

Returns `state`, `partial`, `counts`, `latest`, `providers`, `issues` and
`attribution`. `latest` holds the newest observation, alert, forecast and
raster frame time.

```json
{
  "state": "ok",
  "partial": false,
  "counts": {
    "stations": 4,
    "observations": 4,
    "locations": 4,
    "forecast_runs": 8,
    "forecast_values": 316,
    "alerts_total": 2,
    "alerts_active": 2,
    "raster_products": 7,
    "raster_frames": 182
  },
  "latest": {
    "observation": "2026-12-07T22:00:00Z",
    "alert": "2026-12-07T22:55:58.092371Z",
    "forecast": "2026-12-07T22:56:01.441043Z",
    "raster_frame": "2026-12-07T22:55:00Z"
  },
  "issues": []
}
```

With one provider failing, the same route returned `"state": "degraded"`,
`"partial": true` and
`{"provider":"iem","product":"radar-catalog","code":"provider_error","message":"http_503"}`.

### `GET /api/storm/providers`

Adds `requests_24h` (provider to ledger count) to the status provider list.
Each provider entry carries `state` (`fresh`, `stale`, `failing`, `cooldown`,
`never`), `last_attempt_at`, `last_success_at`, `last_error`,
`consecutive_failures`, `last_record_count` and `scope`. The attribution block
names NWS, Open-Meteo, nowCOAST and IEM with license links.

### `GET /api/storm/stations`

Filters: `bbox`, `q`, `state`, `limit` (default 100, max 500) and `offset`.
Items include the station identifier,
name, coordinates, elevation, timezone, optional fields, `aviation_weather_linked`
when a SKYLINE ICAO record exists, and the newest stored observation.

```json
{
  "id": 4,
  "provider": "nws",
  "station_identifier": "KATL",
  "name": "Atlanta, Hartsfield - Jackson Atlanta International Airport",
  "latitude": 33.64028,
  "longitude": -84.42694,
  "elevation_m": 313.0296,
  "timezone": "America/New_York",
  "state_code": null,
  "county": null,
  "station_type": null,
  "aviation_weather_linked": true,
  "latest_observation": {
    "observed_at": "2026-12-07T22:00:00Z",
    "text_description": "Mostly Clear",
    "temperature_c": 13.0,
    "wind_speed_kmh": 22.212
  }
}
```

### `GET /api/storm/stations/{identifier}/observations`

`identifier` accepts the station identifier (`KDCA`) or the numeric station id
(`1`). Filters: `hours` (1–168, default 24) and `limit` (1–1,000, default 500).
Values are returned oldest-first for charting; `count` is the returned count
and `truncated` reports the cap.

```json
{
  "station": {"station_identifier": "KATL", "name": "…"},
  "hours": 24,
  "count": 1,
  "truncated": false,
  "state": "ok",
  "items": [
    {
      "observed_at": "2026-12-07T22:00:00Z",
      "collected_at": "2026-12-07T22:55:55.681490Z",
      "text_description": "Mostly Clear",
      "temperature_c": 13.0,
      "dewpoint_c": 7.0,
      "relative_humidity_pct": 66.93,
      "wind_direction_deg": 310.0,
      "wind_speed_kmh": 22.212,
      "wind_gust_kmh": 31.5,
      "barometric_pressure_hpa": 1017.9484,
      "visibility_m": 16093.44,
      "cloud_layers": [{"amount": "FEW", "base_m": 944.88}]
    }
  ]
}
```

### `GET /api/storm/locations`

Returns each saved location with coordinates, timezone, priority, `origin`
(`config` or `user`), NWS grid resolution state and the newest stored forecast
time per provider and product. Configured locations are operator-owned;
browser-added locations have `origin: "user"`.

### `GET /api/storm/forecast`

Query: `location` (slug, required), `provider` (`nws` or `open_meteo`,
optional), `product` (`hourly`, default, or `daily`), `hours` (1–168, default
48) and `limit` (1–500, default 192).

```json
{
  "location": {"slug": "washington-dc", "name": "Washington, DC"},
  "provider": "nws",
  "product": "hourly",
  "state": "ok",
  "partial": false,
  "available_providers": ["nws", "open_meteo"],
  "run": {
    "model": "NWS grid LWX 96,72",
    "issued_at": "2026-12-07T22:37:21Z",
    "recorded_at": "2026-12-07T22:56:00.975766Z",
    "last_confirmed_at": "2026-12-07T22:57:02.917936Z",
    "valid_from": "2026-12-07T22:00:00Z",
    "valid_to": "2026-12-10T22:00:00Z",
    "age_seconds": 120.5,
    "content_hash": "9c9aa8ba20…"
  },
  "values": [
    {
      "valid_at": "2026-12-07T22:00:00Z",
      "valid_to": "2026-12-07T23:00:00Z",
      "is_daytime": true,
      "temperature_c": 10.56,
      "relative_humidity_pct": 39.0,
      "dewpoint_c": -2.78,
      "precipitation_probability_pct": 0.0,
      "wind_speed_kmh": 22.53,
      "wind_direction_deg": 315.0,
      "pressure_msl_hpa": null,
      "surface_pressure_hpa": null,
      "short_forecast": "Mostly Sunny"
    }
  ]
}
```

`run: null` with `state: degraded` means the provider failed and no prior run
exists. Pressure fields stay separate: `pressure_msl_hpa` and
`surface_pressure_hpa` are never combined, and null means the source did not
supply the value.

Hourly and daily `valid_at` values are converted from provider wall-clock time
using the response's UTC offset. Daily values also carry `sunrise_local` and
`sunset_local` as provider wall-clock `HH:MM` strings. All timestamps remain UTC;
clients format them in the location's IANA timezone.

### `GET /api/storm/geocode`

Query: `q` (2–96 characters, required) and `limit` (1–10, default 6). Results
come from Open-Meteo Geocoding, based on GeoNames, and include coordinates,
timezone and population when supplied. An empty result is a valid `200` with
`items: []`; a provider failure returns `503`.

```json
{
  "query": "Paris",
  "generated_at": "2026-12-08T00:31:15.920207Z",
  "items": [
    {
      "id": 2988507,
      "name": "Paris",
      "admin1": "Île-de-France Region",
      "country": "France",
      "country_code": "FR",
      "latitude": 48.85341,
      "longitude": 2.3488,
      "timezone": "Europe/Paris",
      "population": 2138551
    }
  ],
  "cached": false,
  "source": {
    "provider": "geocoding",
    "name": "Open-Meteo Geocoding",
    "license_name": "CC BY 4.0"
  }
}
```

The query is whitespace-normalized and the response is cached for 24 hours in
a 256-entry in-process cache. Identical queries do not spend another provider
request. `Cache-Control: private, max-age=3600` applies to the browser.

### `GET /api/storm/point`

Query: `latitude` (−90–90), `longitude` (−180–180), `timezone` (an IANA name or
`auto`, default `auto`) and optional `name` (up to 120 characters). This is the
one route that fetches a forecast outside the worker. Open-Meteo returns seven
forecast days; the response exposes the current and future hours without
pretending they are a station observation.

`point` never creates a saved location or a worker forecast run. Its response
uses the same `LocationIntel` shape as a location summary:

- `place.kind` is `point` and `place.slug` is null.
- `observed` is the nearest stored NWS station with an observation within
  100 km, its latest observation, bounded history, distance, staleness and
  completeness. If no station is within range, `observed.station` is null and
  the UI shows only modeled values.
- `modeled` is the nearest model hour to now, at most three hours away.
- `hourly` and `daily` are Open-Meteo model series, never labeled as measured.
- `alerts` contains only active stored NWS alerts whose stored geometry
  intersects the point. Alert coverage is limited to the configured states.
- `nearby` lists up to five stored stations within 100 km.
- `caveats` states the separation and any missing coverage.

Coordinates are normalized to three decimals for cache reuse. Responses are
cached for ten minutes in a 128-entry cache, coalesced per key, limited to
2 MiB and eight seconds, and sent with `Cache-Control: private, max-age=300`.
A provider failure returns `503` rather than invented values.

### `GET /api/storm/locations/summaries`

Returns one entry per enabled saved location for the comparison view. Measured
and modeled values remain separate fields: `observed_temperature_c` and its
station fields come from the nearest station with a stored observation;
`modeled_temperature_c`, `modeled_apparent_temperature_c` and the daily extremes
come from the stored Open-Meteo run. `alerts_active` counts intersecting active
alerts. No provider calls are made.

### `GET /api/storm/locations/{slug}/summary`

Returns `LocationIntel` from stored NWS/Open-Meteo runs for a configured or user
saved location. The hourly provider prefers the stored Open-Meteo run for
48-hour global coverage, then NWS. Daily data includes the current local day.
The response reports forecast age, source timestamps, observed station details,
active alerts, nearby stations and explicit caveats. Browser cache is 60
seconds.

### Saved-location writes

`POST /api/storm/locations` accepts `name` (1–64 characters), `latitude`,
`longitude` and an optional IANA `timezone` (default `UTC`), returning `201`.
The slug is generated from the name, and the new row receives the next priority
and `origin: "user"`. At most `NEXUS_STORM_SAVED_LOCATION_LIMIT` user locations
(default 20) may exist; exceeding it returns `409`. Configured locations are not
counted.

`PATCH /api/storm/locations/{slug}` accepts any of `name`, `enabled` and
`priority` (0–10,000), returning `204`. `PUT /api/storm/locations/order`
accepts a unique `slugs` list covering existing locations and rewrites their
priorities in tens. `DELETE /api/storm/locations/{slug}` removes a user location
and its stored forecast runs, returning `204`. PATCH and DELETE return `409` for
a `config` row because those are managed by `NEXUS_STORM_LOCATIONS`. Unknown
slugs return `404`; duplicate or unknown order entries return `422`.

### `GET /api/storm/alerts`

Filters: `active` (default true), `area` (exact UGC zone), `region` (two-letter
UGC prefix such as `GA`), `event`, `severity`, `urgency`, `certainty`, `status`
(provider status), `lifecycle`, `office`, `kind` (`warning`, `watch`, `advisory`,
`statement`, `other`), `q` (headline or affected-area search), `since_hours`,
`bbox`, `sort` (`priority`, `issued`, `expires`, `severity`), `limit` (default
100, max 500) and `offset`. `total` counts matching rows. Each item also reports
its lifecycle `state` (`active`, `scheduled`, `expired`, `cancelled` or
`withdrawn`), `issuing_office`, `kind`, `display_priority`, `source_url`,
`geometry_quality` and intersecting `saved_locations`.

```json
{
  "id": 1,
  "provider": "nws",
  "provider_alert_id": "urn:oid:2.49.0.1.840.0.b9f1…",
  "event": "Special Weather Statement",
  "headline": "Special Weather Statement issued December 7 at 5:45PM EST by NWS Jacksonville FL",
  "severity": "Moderate",
  "certainty": "Observed",
  "urgency": "Expected",
  "status": "Actual",
  "issuing_office": "NWS Peachtree City GA",
  "kind": "warning",
  "display_priority": 331,
  "source_url": "https://api.weather.gov/alerts/urn:oid:…",
  "state": "active",
  "sent_at": "2026-12-07T22:45:00Z",
  "effective_at": "2026-12-07T22:45:00Z",
  "expires_at": "2026-12-08T00:00:00Z",
  "cancelled_at": null,
  "withdrawn_at": null,
  "geometry_quality": "direct",
  "geometry_available": true
}
```

`display_priority` is an application-only ordering hint derived from official
severity and event type. It never changes official fields or text.

### `GET /api/storm/alerts/geojson`

Returns active stored geometry as a GeoJSON `FeatureCollection` for the map.
It accepts the same filters as the alert list except `offset`. Each feature has
`id`, `geometry`, and properties for severity, kind, office, expiry, lifecycle,
geometry quality, display priority, `expiring_soon` and source URL. The response
also carries `feed_state`, `issues[]` and `generated_at`; a degraded or
unavailable feed must not be read as an all-clear. Alerts without usable
geometry stay in the list route and are omitted here rather than being replaced
by an invented box or circle.

### `GET /api/storm/alerts/{id}`

Adds `description`, `instruction`, `response`, `area_desc`, `zones`,
`parameters`, `source_metadata`, `references`, `history`, `geometry` (a GeoJSON
`MultiPolygon` or null), `geometry_source`, intersecting `saved_locations`,
`radar`, the safety notice and attribution. `history` contains content-hash
version snapshots, including the current version. The path uses the local
integer id because NWS identifiers contain `:` and `/`.

`geometry_source` is `provider_polygon` when NWS supplied the geometry or
`zone_union` when NEXUS resolved official zone boundaries. `geometry_quality`
distinguishes `direct`, `zone_derived`, `zone_partial` and `none`. Saved-location
intersections are omitted when geometry is absent or only partially resolved.

### `GET /api/storm/radar/frames`

Filters: `provider` (`nowcoast` or `iem`), `product`, `hours` (1–48, default
3), `bbox` and `limit` (default 200, max 500). `limit` applies to each product
independently, newest frames first; a provider-wide request therefore cannot
starve later products. Returns `products` with coverage, CRS, image format,
license and attribution, and `frames` with frame time, source (`provider` or
`retrieval`), URL template and age. `truncated` is true when any product had
more frames in the requested window than the per-product limit.

```json
{
  "provider": "iem",
  "product": "n0q",
  "frame_time": "2026-12-07T22:55:00Z",
  "frame_time_source": "provider",
  "crs": "EPSG:3857",
  "image_format": "image/png",
  "url": "https://mesonet.agron.iastate.edu/c/tile.py/1.0.0/ridge::USCOMP-N0Q-202612072255/{z}/{x}/{y}.png",
  "attribution": "Radar imagery from the Iowa Environmental Mesonet, Iowa State University",
  "age_seconds": 181.5
}
```

The URL is the provider template. The browser uses the local tile route below
instead of this URL so the provider host stays out of the browser and every
frame request is checked against stored rows.

### `GET /api/storm/radar/tiles/{provider}/{product}/{z}/{x}/{y}.png`

Returns one 256×256 PNG for a stored raster frame. `time` is required and must
match a stored frame time for the provider and product; the timestamp comes from
the provider catalog, never from the request clock.

| Parameter | Rule |
| --- | --- |
| `provider` | `nowcoast` or `iem` |
| `product` | A product stored for that provider |
| `z`, `x`, `y` | Integers, `0 ≤ z ≤ 10`, tile coordinates within the zoom grid |
| `time` | ISO-8601, equal to a stored `frame_time` |

nowCOAST frames are fetched as WMS 1.3.0 `GetMap` requests (CRS:84 bounds from
EPSG:3857 tile math, 256×256, `image/png`). IEM frames substitute the tile
coordinates into the stored XYZ template. Only `nowcoast.noaa.gov` and
`mesonet.agron.iastate.edu` are allowed; redirects are refused.

Successful responses are `200` with `image/png`,
`cache-control: public, max-age=86400, immutable` and `x-radar-frame` (the
provider frame time). The proxy keeps at most 512 tiles for six hours, fetches at
most eight images at once, and times out each upstream request after six
seconds.

| Status | Meaning |
| --- | --- |
| `404` | The provider/product/frame combination is not stored |
| `422` | Unknown provider, zoom above 10, or out-of-grid tile coordinates |
| `503` | Storage unavailable, provider error, timeout, or a non-PNG response |

### `GET /api/storm/layers`

Layer descriptors used by the map: `storm.stations` (point), `storm.alerts`
(polygon), `storm.forecast.locations` (point), `storm.radar.nowcoast` and
`storm.radar.iem` (raster), each with record count, coverage, source notices and
the overall `state`.

## Atmospheric layers

Atmospheric routes are read-only, on demand and independent of the stored
radar/alert archive. The browser calls the local API; no provider host appears
in the client. A fresh field request is one bounded Open-Meteo call for a
viewport lattice. Satellite metadata and tiles are fetched from NASA GIBS by
the API only.

### `GET /api/storm/atmosphere/layers`

Returns the shared registry in `items` plus the Open-Meteo and NASA GIBS
`sources`. Every layer includes:

| Field | Meaning |
| --- | --- |
| `id` | Stable layer identifier (`wind`, `temperature`, `pressure_msl`, `surface_pressure`, `precipitation`, `cloud_cover`, `humidity`, `wind_gusts`, `satellite_geocolor`, `satellite_clean_ir`, `satellite_visible`). |
| `kind` | `vector`, `scalar` or `raster`. |
| `provider`, `product` | `open_meteo` / `ecmwf_ifs025`, or `nasa_gibs` / the GOES-East product. |
| `variable` | Model sample key for vector/scalar layers; null for raster. |
| `units` | `m/s`, `°C`, `hPa`, `mm`, or `%`. |
| `coverage`, `coverage_label` | Geographic coverage and its human label. |
| `spatial_resolution`, `source_resolution_deg` | Source grid and display lattice description; model source is 0.25°. |
| `classification` | `forecast` or `satellite_observation`; never `observation` for model output. |
| `time_control` | `forecast_hour` or `satellite_frame`. |
| `legend` | Title, unit, stops and caveat. |
| `default_opacity`, `available`, `caveat` | Rendering defaults and explicit limitations. |
| `night_usable` | Satellite-only; false for visible Band 2. |

The response has `state` (`ok`, `degraded`, `unavailable`), `generated_at`, and
`issues`. When `NEXUS_STORM_ATMOSPHERE_ENABLED` is false the registry is
returned with `state: "unavailable"`; field and satellite routes return `503`.

### `GET /api/storm/atmosphere/field`

Query parameters:

| Parameter | Rule |
| --- | --- |
| `bbox` | Required `west,south,east,north` in WGS84. Must be ordered, within valid coordinates, at least 0.1° wide/high and must not cross the antimeridian. Maximum 108 characters. |
| `quality` | `low`, `balanced` (default) or `high`; display lattice caps are 7, 11 and 15 samples on the major axis. |

The response is one `AtmosphereField`:

- `state`, `stale`, `cached`, `fetched_at`, `generated_at`, `issues`;
- `provider`, `product`, `model`, `classification`, `issued_at` (null because
  Open-Meteo does not expose a model-run time), `time_basis`
  (`forecast_valid_time`);
- `forecast_hours` (24 by default), `valid_times[]`, `bbox`, `nx`, `ny`,
  `sample_count`, `source_resolution_deg`, `spacing_lon_deg`, `spacing_lat_deg`;
- `samples[]` in row-major south-to-north/west-to-east order, each with
  `latitude`, `longitude`, `elevation_m` and `values`.

Sample value keys are `temperature`, `relative_humidity`, `precipitation`,
`cloud_cover`, `pressure_msl`, `surface_pressure`, `wind_speed`,
`wind_direction` and `wind_gusts`. Every key is an array aligned to
`valid_times`; missing provider values are null, never zero. `wind_direction`
is meteorological direction **from** in degrees true; travel rendering uses
`(direction + 180) % 360`. Precipitation is hourly accumulation in mm.

A provider failure after a successful fetch returns the bounded stale field
with `state: "degraded"`, `stale: true` and an issue. With no cache, the route
returns `503` and no synthetic field. A validation failure returns `422`.

### `GET /api/storm/atmosphere/satellite`

Returns `products[]` for GeoColor, clean infrared and visible Band 2, plus the
GIBS source notice, `state`, `cached`, `fetched_at`, `issues` and caveat. Each
product has `id` (`geocolor`, `clean_ir`, `visible`), `product` (the GIBS
identifier), coverage, resolution, `max_zoom`, `night_usable`, attribution,
current availability, `latest_time` and up to 24 provider `frames[]` in
ISO-8601 UTC.
`latest_time` comes from GIBS metadata, not from the request clock. Missing
frames stay missing.

### `GET /api/storm/atmosphere/satellite/tiles/{product}/{time}/{z}/{x}/{y}.png`

Returns one 256×256 PNG from the allowlisted GIBS product for a valid provider
timestamp. `product` is the short ID (`geocolor`, `clean_ir`, `visible`), not
the full GIBS identifier. `time` must be ISO-8601 and may not be more than 15
minutes in the future. Zoom is capped by the product matrix (7 for GeoColor and
visible, 6 for infrared), and `x`/`y` must be inside the zoom grid.

Successful responses use `image/png`, `cache-control: public, max-age=86400,
immutable` and `x-satellite-time`. The proxy allows only
`gibs.earthdata.nasa.gov`, refuses redirects, bounds image size and keeps a
bounded in-process LRU plus a 128 MiB / 512-file on-disk tile cache (six-hour
entries, oldest-first pruning, OS temp directory). At most four satellite tile
fetches and two field fetches run concurrently per API process. Unknown products return `404`; invalid timestamps,
tiles or zoom return `422`; provider/transport failures return `503`.

Satellite imagery is never returned as radar. Attribution is “Satellite imagery
from NASA GIBS / NOAA GOES-East ABI”. Visible imagery is daylight-only.

## Cross-module integration

Phase 5F adds four read-only routes that compose stored STORM, SKYLINE and
airport records. They never call a weather or ADS-B provider and never write to
the archive. Times remain ISO-8601 UTC and every response separates observation,
forecast, issuance and generated times.

### `GET /api/storm/aircraft/{address}/context`

Returns weather context for the latest confirmed fix of a six- or seven-character
hex ADS-B address (`6334db`). Optional `radius_km` is 5–250 (default 80).
The response contains:

- `aircraft`: identifier, callsign, type, latest confirmed latitude/longitude,
  observation and collection times, age, stale flag, altitude, ground speed,
  track and ground state;
- `trail`: up to 300 confirmed fixes from the past three hours, oldest first,
  with `truncated` when more were retained;
- `alerts`: active official alert geometries intersecting the point or within
  the radius, plus intersecting/nearby/geometry-unavailable counts and method;
- `airports`: up to five configured airports within the radius with stored METAR
  flight category and TAF status;
- `surface_observation`: the nearest stored STORM station within 100 km;
- `surface_forecast`: the nearest saved-location surface forecast within 150 km;
- `radar`: enabled stored radar products and their latest provider frame time;
- `altitude_note`, `caveats`, `attribution` and the STORM `safety_notice`.

The route uses the confirmed position, not the browser's estimated-motion
position. It does not infer an encounter, turbulence, route deviation, pilot
intent or avoidance from map overlap, and it does not estimate reflectivity from
image pixels. Unknown addresses return `404`; malformed addresses return `422`.

```bash
curl -fsS 'http://127.0.0.1:8090/api/storm/aircraft/6334db/context?radius_km=80'
```

### `GET /api/storm/airports/{icao}/context`

Returns stored weather context for a configured airport. `icao` must match
`^[A-Z][A-Z0-9]{3}$` and is case-sensitive. The response contains the airport
reference and coordinates, official `metar` and `taf` sections, active alert
context within 40 km, the nearest STORM station within 60 km, the nearest saved
location surface forecast within 150 km, radar context, `storm_href` and
`skyline_href`, caveats and attribution. The general surface forecast is labelled
as not official aviation weather. Unknown airports return `404`.

### `GET /api/storm/analytics/region`

Station-based regional analytics for a bounding box and rolling window.

| Parameter | Rules |
| --- | --- |
| `bbox` | `west,south,east,north` (maximum 108 characters); inverted or out-of-range bounds return `422`. |
| `hours` | 1–168, default 24. The window ends at the server clock and both ends are returned in `window`. |

The response includes the region, method (`station_based`), alert counts by event
and severity for active geometries intersecting the region, one latest
observation per in-region station, temperature and wind distributions with
sample counts/percentiles/bins, hourly pressure means, saved-location forecast
comparisons, up to 20 recent alert history entries, `alerts_without_geometry_in_scope`,
source notices, issues and caveats. Percentiles use linear interpolation;
pressure uses MSL pressure when present, otherwise barometric pressure, averaged
per UTC hour. No value is area-weighted and no precipitation coverage is
calculated from radar reflectivity.

```bash
curl -fsS 'http://127.0.0.1:8090/api/storm/analytics/region?bbox=-85.2,34.5,-84.5,35.2&hours=24'
```

### `GET /api/storm/overview`

Compact summary for the NEXUS Overview: provider health, active alert and warning
counts, latest radar and alert times, enabled radar product count, saved-location
summaries, up to five significant alerts, timestamped layer descriptors, coverage
bounds, issues and a `/storm` link. Counts are derived from stored rows; no
placeholder or regional metric is fabricated when a provider is unavailable.

## Errors

```json
{"detail": "Weather station not found"}
```

`422` bodies use the FastAPI validation structure and name the offending field,
for example an inverted bounding box or an unknown provider.

[Data sources](STORM_DATA.md) · [Deployment](DEPLOYMENT.md#configure-storm)
