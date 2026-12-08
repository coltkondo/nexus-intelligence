# SKYLINE aircraft API

Phase 4A collects regional aircraft observations in the worker and serves them from PostgreSQL. All routes use same-origin, read-only GET requests and return stored observations. Scheduled collection is opt-in. Phase 4B uses these endpoints for the SKYLINE radar and Overview aircraft layers. Phase 4B.2 adds retained regional traffic history. The same-origin OpenAPI document at `/api/openapi.json` describes the request and response schemas.

| Path | Response |
| --- | --- |
| `/api/skyline/regions` | Configured region centers, radii in nautical miles, and per-region synchronization status |
| `/api/skyline/aircraft` | Paginated latest regional snapshots with matching total. Default 50, maximum 200, maximum offset 10,000. |
| `/api/skyline/geojson` | GeoJSON Point FeatureCollection in longitude, latitude order, with matching total and truncation flag. Default 500 features, maximum 1,000. |
| `/api/skyline/aircraft/{address}` | Identity collection dates, newest retained fix, regions reporting that fix, and its freshness |
| `/api/skyline/aircraft/{address}/trail` | Recent retained fixes in chronological order. Set `hours` to 1–168 (default 6) and `limit` to 1–1,000 (default 250). If truncated, the response contains the newest matching points. |
| `/api/skyline/summary` | Matching distinct aircraft and counts by airborne, grounded, unknown ground status, and stale observations. Staleness overlaps the three ground-status categories. |
| `/api/skyline/history` | Retained observed-aircraft counts per successful regional snapshot. Set `region` for one region, or omit it to combine the newest snapshot from each enabled region within each configured collection interval. Set `hours` to 1–168 (default 24) and `limit` to 10–5,000 (default 2,000). |
| `/api/skyline/source` | Collection enablement, source and regional health, last successful synchronization, retention, and rolling quota usage and cooldown |

List, GeoJSON and summary share these optional filters:

| Query parameter | Meaning |
| --- | --- |
| `region` | Configured slug such as `washington-dc` or `atlanta`. Omit to select the newest fix per aircraft across enabled regional snapshots. |
| `bbox` | WGS84 `west,south,east,north` in degrees. A west edge greater than the east edge crosses the antimeridian. |
| `min_altitude_m`, `max_altitude_m` | Inclusive barometric altitude bounds in meters, from −2,000 to 50,000. Aircraft with unknown barometric altitude are omitted when either bound is supplied. |
| `min_speed_mps`, `max_speed_mps` | Inclusive ground speed bounds in meters per second, from 0 to 800. Aircraft with unknown speed are omitted when either bound is supplied. |
| `q` | Case-insensitive literal substring of aircraft identifier, callsign or aircraft type. Maximum 32 characters. |

History rows record one point per successful regional snapshot: total observed aircraft, airborne, on ground, and unknown ground status. Points are chronological and follow the configured retention window (seven days by default); the worker prunes older rows. A response is truncated to the newest points when the window contains more than `limit` of them. Counts describe aircraft observed within the region's receiver coverage, not complete air traffic. Disabled regions are excluded. Changing a region's coverage clears its retained history with its previous snapshot. The history route accepts only `region`, `hours` and `limit`; it does not apply the shared list filters.

A region-specific response returns each snapshot unchanged and sets `bucket_seconds` to null. A combined response sets `bucket_seconds` to the configured collection interval (600 by default), sums the newest snapshot from each enabled region in each interval, and labels the interval in the payload so clients can state how points are combined. Every response includes `monitored_regions`, the number of enabled regions the endpoint would combine. Every point includes `regions`: the number of contributing enabled regions. A combined point reporting fewer regions than `monitored_regions` shows partial coverage for that interval, and a lower total may reflect a missed collection rather than less traffic.

An unknown configured region or aircraft returns 404. Invalid parameters return 422. Storage errors return 503. Successful empty results contain empty arrays or zero counts. GeoJSON uses `application/geo+json`. Every response includes source attribution and a license URL for clients to retain when presenting or sharing the data.

Positions expose both barometric and geometric altitude in meters, ground speed and vertical rate in meters per second, ground track in degrees, and a nullable ground status. Track may describe reported heading on the ground. Vertical rate prefers the barometric value when both estimates are present and reports which value was used. Fields can be null. `observed_at` is the UTC fix time derived from the provider clock and position age, rounded to the nearest second. `collected_at` is when the fix was first committed locally. Aircraft addresses are observation identities. Callsigns and addresses may be reused, and a trail may contain gaps or observations from multiple flights. The API provides no destination, arrival or route prediction.

The latest successful snapshot replaces the previous regional snapshot atomically. Archived fixes remain available during retention even after aircraft leave a snapshot. List and map results retain the last successful snapshot during outages. A position is marked stale when its fix, successful synchronization, or provider snapshot is older than twice the poll period, when the region reports an error, or when collection is paused. Source health also distinguishes waiting, degraded, quota exhaustion, and a provider cooldown. Counts cover the observed snapshot and the applied filters, so they may omit traffic without receiver coverage.

Example using a local production-configured test stack:

```bash
curl --get http://127.0.0.1:8090/api/skyline/geojson \
  --data-urlencode 'region=washington-dc' \
  --data-urlencode 'bbox=-78,38,-76,40' \
  --data-urlencode 'limit=100'
curl -fsS http://127.0.0.1:8090/api/skyline/source
```

[Provider policy and attribution](DATA_SOURCES.md#adsblol-aircraft-observations) · [Operator configuration](DEPLOYMENT.md#configure-skyline)

## Airport intelligence routes

Phase 4C adds these same-origin read-only routes under `/api/skyline`. None of them contacts a provider; each serves stored reference, weather, forecast, traffic, or inference data. The browser's airport workspace uses only these routes.

| Path | Response |
| --- | --- |
| `/api/skyline/airports` | Configured airport conditions and nearby counts. Set `radius_nm` to 5, 10, 25, or 50 (default 10) and optionally `icao` to a comma-separated subset. |
| `/api/skyline/airports/geojson` | GeoJSON Point FeatureCollection of airports with category, freshness, and nearby count in properties. `radius_nm` as above. |
| `/api/skyline/airports/sources` | Reference provenance, METAR/TAF provider state, request budget, collection times, missing stations, cooldown, and aircraft coverage. |
| `/api/skyline/airports/{icao}` | Reference detail, latest weather and forecast summary, nearby count, runway counts, and source metadata. Optional `radius_nm` 5/10/25/50 (default 10) selects the nearby count. |
| `/api/skyline/airports/{icao}/weather` | Latest normalized METAR with raw text, units, category source, ceiling basis, freshness, and limitation note. |
| `/api/skyline/airports/{icao}/weather/history` | Bounded stored observation history. `hours` 1–168 (default 24), `limit` 10–1,000 (default 500). |
| `/api/skyline/airports/{icao}/forecast` | Latest TAF with raw text, validity, amendment flags, and structured prevailing/TEMPO/BECMG/PROB groups. Returns 404 when no TAF is stored. |
| `/api/skyline/airports/{icao}/runways` | Published runways, endpoint geometry, true headings, closed/lighting metadata, and true-reference wind components for each end. |
| `/api/skyline/airports/{icao}/traffic` | Nearby confirmed aircraft summary and paginated list. `radius_nm` 5/10/25/50, `limit` 1–500, `offset` 0–10,000, optional `q`, `ground`, and `sort`. `truncated` means another page exists. |
| `/api/skyline/airports/{icao}/traffic/history` | Time-bucketed confirmed observation counts. `radius_nm`, `hours` 1–168, `bucket_seconds` 300–86,400, `limit` 10–2,000. |
| `/api/skyline/airports/{icao}/runway-inference` | Experimental, explainable observed-track candidates. `radius_nm` 1–10 (default 3), `hours` 1–24 (default 6). |

ICAO identifiers must be four alphanumerics and are case-insensitive. Unknown configured airports return 404; invalid query bounds return 422. Weather and forecast times are UTC. Weather measurements use explicit units and nullable fields; missing values are never zero-filled. `flight_category_source` distinguishes `provider` from `derived`, and `flight_category_limitation` explains when the available measurements cannot establish a full category.

Airport and runway reference records are historical OurAirports data, not live operational status. Nearby aircraft counts and histories are observations within receiver coverage, not official airport traffic. Runway inference is experimental and never official runway status. See [airport reference](AIRPORT_REFERENCE.md), [aviation weather](AVIATION_WEATHER.md), and [airport analytics](AIRPORT_ANALYTICS.md).

```bash
curl -fsS 'http://127.0.0.1:8090/api/skyline/airports?radius_nm=10'
curl -fsS 'http://127.0.0.1:8090/api/skyline/airports/KDCA/runways'
curl -fsS 'http://127.0.0.1:8090/api/skyline/airports/KDCA/forecast'
curl -fsS 'http://127.0.0.1:8090/api/skyline/airports/KDCA/traffic/history?radius_nm=10&hours=24&bucket_seconds=3600'
```

## Cross-module weather context (Phase 5F)

SKYLINE does not add a weather or ADS-B provider. The frontend reuses the existing
aircraft snapshot, trail and airport queries and adds opt-in map overlays from
the stored STORM archive:

- latest nowCOAST base-reflectivity frame;
- active official NWS alert GeoJSON;
- NASA GIBS / NOAA GOES-East satellite imagery;
- the sampled surface-temperature field.

The weather sources are rendered beneath `skyline-estimate-segments`, the lowest
SKYLINE aviation layer, so aircraft symbols, clusters, trails, airports and labels
remain above them. Each active layer displays its own provider or valid time in
the SKYLINE weather controls, alongside aircraft-collection freshness from
`/api/skyline/source`. The layers are fetched only when enabled and use the
existing same-origin STORM routes; no new ingestion path exists.

The aircraft inspector embeds the STORM aircraft context response
(`/api/storm/aircraft/{address}/context`) and links to
`/storm?aircraft={address}`. The airport inspector adds a **STORM** tab using
`/api/storm/airports/{icao}/context` and links to `/storm?airport={icao}`.
STORM links back to `/skyline?aircraft={address}` and
`/skyline/airports/{icao}`. Selecting a deep link keeps the identifier or ICAO in
the URL and does not replace the SKYLINE observation or estimated-motion
semantics.

Weather unavailability affects only the optional panels and overlays; aircraft
selection, trails, filters and airport tabs remain usable.
