# Phase 5G — STORM reconciliation and production hardening

Audit date: December 8, 2026
Scope: Phases 5A–5F, the current uncommitted workspace, and the isolated
`nexus-storm-verify` Compose project.
Verdict: **core STORM functionality is verified locally on a CPU-only
deployment; homelab deployment and remote access were not authorized and are
not verified.** Phase 5 is complete for the verified local surface, with the
provider-dependent and deployment caveats recorded in section 14.

This report is deliberately based on live provider responses, stored database
rows, API responses, browser behavior and executed tests. Source inspection was
used to find risks and explain results, not as a substitute for verification.
No commit, push, image publication or homelab change was made.

## 1. Executive summary

STORM now runs as a same-origin weather workspace over a worker-fed PostGIS
archive. The worker collects NWS alerts, station metadata, observations and
forecasts; Open-Meteo saved-location forecasts; nowCOAST/IEM radar catalog
metadata; and on-demand ECMWF/GOES-East data through bounded API caches. The
browser reads only `/api/storm/*`; radar and satellite bytes are proxied by the
API, never fetched by the browser from providers.

The full verified release candidate passed **272 backend tests**, **112 frontend
unit tests** and **59 Playwright browser tests**. Ruff, TypeScript, ESLint,
Prettier and the Vite production build passed. The isolated database is at
migration head `0008_storm_alert_intelligence` with no Alembic drift.

Live verification at the 16:57Z reconciliation read found:

- 4 configured NWS stations, 55 retained observations, 4 saved locations,
  65 forecast runs, 2,730 forecast values, 11 stored alert versions, 3 active
  warnings, 7 radar products and 989 radar frames.
- The upstream NWS feed returned four features including one CAP Test Message.
  Exactly the three operational Flood Warnings (two Georgia, one Virginia) are
  stored and active; the test message is rejected and counted as ignored.
- KDCA's stored observation matched the upstream NWS observation exactly:
  15:00Z, 8.0 °C, 45.75 % humidity, 320° at 14.832 km/h, 1026.414 hPa, clear.
  NEXUS correctly marks it stale because the provider has not published a newer
  observation, rather than inventing a current value.
- Radar frame limits now apply per product: `limit=2` returned 14 frames (2 for
  each of 7 products) with `truncated=true`; `limit=500` returned 248 complete
  frames. Live radar and satellite tiles returned real PNG bytes with immutable
  caching and provider timestamps.
- All nine provider/product rows were `fresh` with no last error at the 16:57Z
  read.

Defects corrected during this audit:

1. NWS repeated `area` parameters hid every configured state after the first.
2. NWS CAP Test/Exercise messages could enter the operational alert archive.
3. SQL NULL semantics hid alerts without one of the expiry columns from
   lifecycle queries, including the browser's default active view.
4. Radar frame limits were applied globally across products and could starve
   later products.
5. Radar tile timestamps without a timezone offset were accepted.
6. Synchronous provider fetches could follow redirects, use environment proxies
   and read unbounded bodies.
7. Radar memory caches and satellite disk caches were not byte-bounded.
8. Retention defaults were not the intended operational budget, and provider
   request logs had no independent retention setting.
9. The saved-location comparison showed observed condition text on the modeled
   row and omitted the model valid time.
10. Overview's coverage label claimed CONUS coverage for a combined world-wide
    radar extent, and the alert layer inherited radar coverage metadata.
11. Open-Meteo's requested model was documented but persisted as `null`.
12. A browser test assumed the live satellite image would always lag the model;
    it now pins satellite metadata so the mismatch test is deterministic.
13. Satellite timestamps outside the provider's history/future window were
    reported as 503 provider unavailability instead of 422 input errors.
14. Compose did not forward documented STORM atmosphere, forecast-horizon/
    model, or custom-location settings from the environment file.

Full evidence, including the exact commands and residual limitations, follows.

## 2. Requirements traceability matrix

Status vocabulary is exactly: **Verified**, **Implemented but unverified**,
**Partial**, **Blocked by provider**, **Missing**, **Failed**. A requirement is
marked Verified only where this audit observed the behavior end to end, or
where live provider data plus a stored/API/browser check establishes it.

### 2.1 Phase 5A — weather data foundation

| ID | Requirement | Implementation | Supporting tests | Live verification and status |
| --- | --- | --- | --- | --- |
| 5A.1 | Collect official NWS alerts, station metadata, latest observations and hourly/daily forecasts for configured stations/states; collect Open-Meteo forecasts for configured saved locations; persist independent schedules. | `backend/app/storm/collector.py`, `providers/nws.py`, `providers/open_meteo.py`, `worker.py`, `config.py` | Storm provider, scheduling and persistence tests in `backend/tests/test_storm.py`; `test_storm_retention.py` | **Verified.** 4 stations, 55 observations, 65 runs and 3 active warnings stored. Nine provider rows fresh. Open-Meteo run refreshed at 16:49Z; NWS alerts at 16:56Z. One saved location is refreshed per forecast cycle by design. |
| 5A.2 | Present model output as forecast, never observation; keep MSL and surface pressure distinct; keep missing measurements unknown. | `storm/units.py`, `providers/*`, `storm/api.py`, `frontend/src/features/storm/intel.ts`, `Inspector.tsx`, `charts.ts` | `test_pressure_conversion_keeps_pascal_and_hectopascal_distinct`, `test_open_meteo_parses_hourly_and_daily_with_distinct_pressure_series`, frontend `intel.test.ts` | **Verified.** KDCA measured 8.0 °C and modeled 7.8 °C are separate; station MSL pressure is null while barometric pressure is 1026.414 hPa; precipitation and wind missing values render as unknown, not zero. |
| 5A.3 | Expose saved locations, forecast provenance/freshness, alert lifecycle, provider health and radar catalog through read-only `/api/storm/*`; failures are degraded with issues, not empty success. | `storm/api.py`, `storm/integration.py`, `frontend/src/features/storm/api.ts` | API contract tests, lifecycle clause test, provider-state tests, browser outage tests | **Verified.** All live read routes returned 200; the final status was `ok`, `partial=false`. Forced alert/forecast failures produce explicit unavailable/degraded states; the active view returned 3 alerts after the lifecycle fix. |
| 5A.4 | Survey nowCOAST and IEM radar services and store product, frame-time, coverage, attribution and retrieval metadata; imagery is out of scope for 5A. | `storm/providers/raster.py`, `storm/models.py`, `collector.py`, migration `0006_storm` | nowCOAST/IEM catalog tests and tile tests | **Verified.** 7 products and 989 frames are stored with provider timestamps and coverage. Phase 5B deliberately extends this with on-demand imagery, which is bounded and does not change the 5A metadata contract. |
| 5A.5 | Reuse SKYLINE METAR, TAF and airport data through an optional ICAO link instead of a second aviation pipeline. | `storm/integration.py`, `frontend/src/features/storm/AviationContext.tsx`, `backend/app/aviation/*` | Integration contract tests; airport/aircraft E2E | **Verified.** KDCA airport context returned official METAR/TAF, STORM station/alert/radar context, and a cross-link. Live aircraft context used the existing SKYLINE snapshot; no ADS-B collector was added. |
| 5A.6 | Keep provider requests in the worker; the browser must not call weather providers. | Worker collector; same-origin API and tile proxies | Browser request observation and tile tests | **Verified for the exercised browser.** A 4.2 s live `/storm` load made 31 `/api/` requests (33.8 KB) and 22 radar-tile requests, with zero direct provider requests. The hundred-tab scale claim is architectural, not load-tested; see section 11. |

### 2.2 Phase 5B — radar workspace

| ID | Requirement | Implementation | Supporting tests | Live verification and status |
| --- | --- | --- | --- | --- |
| 5B.1 | Top-level Storm module with status bar, layers, MapLibre map, inspector, timeline, collapse/expand and mobile sheets without losing navigation. | `frontend/src/features/storm/*`, `MapPanel.tsx`, `navigation.ts`, `styles.css` | `storm.spec.ts`, workspace navigation and mobile tests | **Verified.** Playwright exercised navigation, expansion, desktop and mobile layouts, and all routes. |
| 5B.2 | Genuine provider imagery with visibility, opacity, timestamp, coverage, stale/unavailable states, legend and attribution; never invent imagery or clear areas. | `storm/tiles.py`, `StormMap`/`StormRadar`, `Timeline`, `Legend` | Tile proxy tests; `storm.spec.ts` genuine-tile, outage and stale tests | **Verified.** Live IEM tile returned 1,002 bytes `image/png` with `X-Radar-Frame: 2026-12-08T16:55:00Z`; an unknown frame returns 404 and a provider outage is explicit. No synthetic radar is generated. |
| 5B.3 | Playback in provider order with play/pause, step, scrub, live, speed, loop, range and latest; missing frames are gaps; never extrapolate into the future. | `timeline.ts`, `store.ts`, `Timeline.tsx` | Timeline unit tests and playback/scrub E2E | **Verified.** Playback advanced and wrapped correctly at 1×, 2× and 4×; rapid scrub produced no errors; only provider frames are selected. |
| 5B.4 | Bounded local tile proxy accepting only stored frames and allowlisted hosts; browser stays off provider hosts. | `storm/api.py` tile route, `storm/tiles.py` | 11 tile tests: bounds, URLs, allowlist, redirect refusal, cache/byte limits | **Verified.** Live tile fetch succeeded; unknown product/frame 404, bad zoom/naive timestamp 422, unlisted provider 422. Only `nowcoast.noaa.gov` and `mesonet.agron.iastate.edu` are accepted. |
| 5B.5 | Do not request unselected frames, do not rerender the workspace per frame, stop on unmount. | `StormRadar`, store subscriptions, map source swap | Playback request-count and unmount E2E | **Verified.** 22 tiles on initial load, playback test requested only consecutive frames, and no radar requests arrived after unmount. |
| 5B.6 | Present STORM as informational situational awareness, not a warning service. | status/footer copy across STORM UI | Browser text assertions | **Verified.** Safety notice is rendered in STORM, alerts, Overview and integration panels. |

### 2.3 Phase 5C — location intelligence

| ID | Requirement | Implementation | Supporting tests | Live verification and status |
| --- | --- | --- | --- | --- |
| 5C.1 | Select by map, geocoding, saved location, station or URL; debounce search, normalize coordinates, do not poll on map movement. | `intel.py`, `api.py` point/geocode routes, `Inspector.tsx`, `store.ts` | Intel unit tests; URL/point/geocode E2E | **Verified.** Paris resolved with `Europe/Paris`; Washington URL and station links hydrated; map movement did not issue point-forecast requests. |
| 5C.2 | Inspector with name, coordinates, timezone, measured conditions/modeled fallback, apparent temperature, humidity, dew point, wind/gusts, pressure type, visibility, clouds, precipitation, summary, nearby stations, alerts, sources, timestamps, distance, freshness and coverage; keep measured/modeled separate. | `api.py` location/point summaries, `Inspector.tsx`, `AviationContext.tsx` | Frontend intel tests; live summary; browser inspector tests | **Verified.** KDCA showed measured 8 °C, station distance 6.55 km, stale flag, station pressure type; modeled block showed 7.8 °C at 17:00Z and Open-Meteo attribution. Missing values stayed null. |
| 5C.3 | 24/48-hour hourly timeline and seven-day outlook with icons, high/low, precipitation probability/amount, wind/gusts, sunrise/sunset; UTC stored and local time displayed. | Open-Meteo normalization, `HourlyTimeline`, `DailyOutlook`, `timeline.ts` | Forecast normalization, timezone and timeline tests; E2E | **Verified.** Live Washington summary returned 49 hourly and 7 daily entries; timestamps are stored UTC and rendered in `America/New_York`; local sunrise/sunset fields are preserved. |
| 5C.4 | Seven coordinated charts with shared cursor, units, gaps, measured history versus forecast, no interpolated observations. | `StormCharts.tsx`, `charts.ts` | 9 chart tests; chart E2E | **Verified.** Playwright checked shared cursor, fixed percentages, missing gaps and measured/forecast separation. |
| 5C.5 | Clustered stations with selection, latest conditions, time, distance, stale/incomplete flags. | `StormMap` station layers, `/stations` API | Station API tests; station E2E | **Verified.** Four live stations rendered clustered; KDCA's stale state was shown; selection opens the station inspector. |
| 5C.6 | Saved locations add/rename/delete/reorder with persisted preferences and compact comparison; include user locations in worker refresh; no notifications. | `SavedLocations.tsx`, `/locations` routes, migrations `0007` | Saved-location CRUD E2E; location API tests | **Verified.** Browser added, renamed, reordered, reloaded and deleted a location; four configured locations remain. The comparison card now shows modeled condition and model valid time. |
| 5C.7 | Serve summaries/cached point forecasts/nearby stations/history/CRUD locally; no duplicate provider calls; radar remains usable when forecasts fail. | `intel.py` process caches, `/point`, `/locations/*`, browser query keys | Cache/point tests; forecast-failure E2E | **Verified.** Live summary and point routes were local reads; forecast failure left radar playback intact. Process-local caches and no per-client throttle remain limitations. |

### 2.4 Phase 5D — severe weather intelligence

| ID | Requirement | Implementation | Supporting tests | Live verification and status |
| --- | --- | --- | --- | --- |
| 5D.1 | Genuine official alert areas with severity styling, warning/watch distinction, selection, labels, expiry emphasis, overlap-safe fills; alerts without geometry stay in the list, never a substitute box. | `storm/alerts.py`, `collector.py` geometry plans, `StormAlerts.tsx`, map layers | Alert normalization/fixtures, overlap and no-invention E2E | **Verified.** Three active Flood Warnings have direct MultiPolygons; selection synchronizes map and console; alerts without usable geometry remain unplotted. |
| 5D.2 | Resolve missing geometry from cached official NWS zones, preserve provenance, mark partial coverage, keep official text unchanged. | `collector.py` `_geometry_plan`, `storm/providers/nws.py` zones, `0008` zone table | Zone normalization/plan unit tests; no current live zone-only alert | **Implemented but unverified live.** Code and unit tests cover direct, zone-derived, partial and none; the audit feed contained only direct geometry, so the live zone-resolution path was not exercised end to end. This is the one 5D capability without live evidence. |
| 5D.3 | Severe-weather console with active/warnings/watches/recent/ended/all views; event, severity, office, region, status, time filters; headline/area search. | `StormAlerts.tsx`, `api.py` alert filters | 5 alert filter tests; console E2E | **Verified.** Live console displayed 3 active warnings and filters worked; browser fixtures covered other lifecycle views and search. |
| 5D.4 | Alert inspection with official event, severity, urgency, certainty, office, areas, description, instructions, active period, update history, source, intersections and radar context; no LLM summary. | `/alerts/{id}`, `StormAlerts.tsx`, `AlertInspector` | Alert detail E2E; API tests | **Verified.** Live detail route exposed unchanged official text and instructions; no generated summary exists. |
| 5D.5 | Use PostGIS intersections, never claim precise effect with absent/partial geometry, deduplicate list/map/intersections. | `api.py` `_nearby_alerts`, `saved_locations_for_alerts`, `_dedupe_alert_rows` | Intersection and dedupe tests; live point checks | **Verified.** Live points at the Murray/Whitfield centroid and Brunswick centroid each returned the matching Flood Warning; Washington returned none. No point was reported affected from a missing geometry. |
| 5D.6 | Preserve withdrawn/cancelled/expired through retention; provider outage never deletes stored alerts or implies all-clear; state the safety notice. | `prune_storm`, alert lifecycle clause, UI outage states | Lifecycle clause, retention and outage E2E | **Verified.** 11 alerts remain stored with 3 active; the outage test shows “no all-clear signal”; the safety notice is present. |
| 5D.7 | No WATCHTOWER notifications or delivery. | No notification code or subscription | Source/test review | **Verified.** No delivery channel, push subscription or notifier exists. |

### 2.5 Phase 5E — atmospheric visualization

| ID | Requirement | Implementation | Supporting tests | Live verification and status |
| --- | --- | --- | --- | --- |
| 5E.1 | Shared registry with provider, product, coverage, source/display resolution, units, classification, times, legend, opacity, availability and cleanup. | `storm/atmosphere.py`, `/atmosphere/layers`, `AtmospherePanel.tsx` | Registry tests; 6 atmosphere E2E tests | **Verified.** Live registry returned 11 layers (8 sampled ECMWF fields, 3 GOES-East products) with metadata and attribution. |
| 5E.2 | Genuine wind vectors, meteorological FROM label with opposite travel bearing, component/antimeridian handling; no fabricated particles or dense field. | `atmosphere.wind_vector`, map vector source, `AtmospherePanel` | 12 frontend atmosphere tests; wind E2E | **Verified.** Live 0.1–14.2 m/s vectors were sampled; labels report FROM and drawn vectors point TO. No particles or dense synthetic field are generated. |
| 5E.3 | Scalar layers with genuine sampled model fields, Celsius/Fahrenheit, hPa/inHg, m/s/mph, ranges, source resolution, lattice and caveat; no street-level precision. | `atmosphere.py` field query/sampling, `AtmospherePanel`, map raster | Field/units/quality tests; atmosphere E2E | **Verified.** Live balanced field returned 99 samples on an 11×9 lattice, 0.25° source resolution, 24 valid times and explicit sampling caveats. |
| 5E.4 | Keep MSL and surface pressure distinct; contours only from MSL; no undocumented high/low markers. | `AtmospherePanel` contour generation, field definitions | Contour tests; full-layer E2E | **Verified.** MSL and surface are separate products; pressure contours and derived labels exist only for MSL; no high/low markers are generated. |
| 5E.5 | GIBS/NOAA GeoColor, clean IR and visible imagery with actual timestamps, historical selection, attribution, loading/unavailable states; visible daylight-only; never called radar. | `atmosphere.py` satellite metadata/tile proxy, `AtmospherePanel` | Satellite URL/disk-cache tests; real-GIBS E2E | **Verified.** Live GeoColor latest 16:00Z and clean IR 16:20Z; each had 24 frames. A live GeoColor tile returned 161,874 bytes `image/png`, immutable cache and `X-Satellite-Time: 16:00Z`. |
| 5E.6 | Keep radar observation, satellite observation and forecast valid time separate; unified selection/alignment with mismatch disclosure. | `AtmospherePanel` time coordination | Atmosphere E2E (including deterministic mismatch fixture) | **Verified.** UI shows all three times independently and discloses a >5-minute mismatch. The test now pins satellite metadata so a live alignment cannot turn the assertion into a false failure. |
| 5E.7 | Bound field requests by viewport/quality, cache them, limit satellite zoom/frame, avoid global ingestion and GPU/runtime dependency, clean up resources. | `parse_bbox`, semaphores, `TileCache` byte bounds, satellite disk cap, map cleanup | Bbox/quality, cache, disk and cleanup tests | **Verified.** Rejected 180×160° and >85° latitude; max quality lattice 15×15; radar 64 MiB memory, satellite 64 MiB memory and 128 MiB/512-file disk; disabling layers removed all sources. |
| 5E.8 | No database migration, provider write path or new worker schedule. | 5E implementation boundary | Migration/test review | **Verified.** No 5E migration or worker schedule exists; atmosphere is on-demand and read-only. |

### 2.6 Phase 5F — cross-module weather intelligence

| ID | Requirement | Implementation | Supporting tests | Live verification and status |
| --- | --- | --- | --- | --- |
| 5F.1 | Optional SKYLINE aircraft positions, estimates, selection, airports, category, trails and SKYLINE links in STORM; reuse existing snapshot, no new ADS-B pipeline. | `storm/integration.py`, `StormMap` aviation sources, `AviationContext.tsx` | Cross-module E2E; integration tests | **Verified.** Live aircraft context used an existing confirmed fix and trail; STORM exposes the aviation overlay without a second collector. |
| 5F.2 | Opt-in STORM radar/alerts/satellite/atmosphere in SKYLINE, weather beneath aviation layers, actual times beside freshness. | `MapPanel` weather sources, SKYLINE toggles, timestamp strip | SKYLINE weather E2E and failure isolation | **Verified.** Playwright checked aviation layering/order, weather timestamps and weather-outage isolation. |
| 5F.3 | Selected-aircraft context with official alert proximity, airport weather, stored surface forecast, recent confirmed track and radar; separate surface/radar/altitude conditions; no inferred encounter or advice. | `integration.py` aircraft context, `AviationContext.tsx` | Integration contract tests; aircraft deep-link E2E | **Verified.** Live `6334db` returned a confirmed fix, trail, KIAD/KBWI/KDCA VFR conditions, station conditions, forecast and radar time. The altitude/encounter caveat is rendered. |
| 5F.4 | Airport inspection with STORM radar, alerts, forecasts, station observations and existing METAR/TAF; label general forecast as non-aviation; bidirectional links. | `integration.py` airport context, airport STORM tab | Airport context E2E | **Verified.** Live KDCA returned official METAR/TAF plus STORM context; links preserve `KDCA`; the general forecast is labelled not official aviation weather. |
| 5F.5 | STORM regional analytics for alerts by event/severity, station temperature/wind distributions, pressure trends, forecast summaries, saved comparisons and recent events; station-based, sample counts, no invented precipitation coverage. | `integration.py` `/analytics/region`, `RegionAnalysis.tsx` | Analytics tests; region E2E | **Verified.** A Georgia region returned 2 matching active alerts; Washington returned 3 reporting stations and 8 hourly pressure means. The UI states statistics are not area-weighted and precipitation coverage is not calculated. |
| 5F.6 | Overview with provider status, active warning count, saved summaries, latest radar, significant alerts and `/storm` link; no placeholders or fabricated metrics. | `integration.py` `/overview`, `StormOverview.tsx` | Overview E2E; integration tests | **Verified after correction.** Live Overview returned 3 active warnings, 4 saved locations, 7 products and 3 significant warnings. Radar coverage is now labelled as combined stored radar coverage, and the alert layer no longer inherits radar bounds. |
| 5F.7 | Reusable contracts for normalized events, alert lifecycle, source health, intersections, historical queries and timestamped layers; no broker or future module implementation. | `storm/contracts.py` | Contract validation tests | **Verified.** Six contract families are present and validated; no broker, queue or WATCHTOWER implementation exists. |
| 5F.8 | Preserve ATLAS and Overview architecture; weather failures must not break aviation, radar playback or airport inspection. | Shared map/lifecycle boundaries | Full 59-test suite and failure-isolation cases | **Verified.** ATLAS and SKYLINE suites passed unchanged; weather outages left aviation selection and radar playback mounted. |

## 3. Final architecture

```
Browser (React/Vite, MapLibre)
  |  same-origin /api/storm/*
  v
FastAPI (nexus api) ── PostGIS (nexus db)
  |                         ^
  | read-only queries       | worker writes
  +── in-process caches     |
      radar 64 MiB / 6 h    |
      atmosphere field      |
      satellite 64 MiB      |
      satellite disk 128 MiB|
                            |
Worker (app.worker) ────────+
  |  bounded HTTPS, no redirects, host allowlists
  +── NWS alerts / zones / stations / observations / forecasts
  +── Open-Meteo saved-location forecasts
  +── nowCOAST / IEM radar catalogs
  +── provider health, request ledger, retention
```

- **Frontend:** `frontend/src/features/storm/` owns the workspace, store,
  timeline, inspector, alert console, atmosphere panel, saved locations,
  charts, integration panels and API client. `MapPanel.tsx` owns the shared
  MapLibre lifecycle; STORM and SKYLINE share sources and cleanup rather than
  creating separate maps. There is no provider credential or provider URL in
  the browser.
- **API:** `backend/app/storm/api.py` exposes read-only STORM routes and the
  radar/satellite proxies. `storm/intel.py` adds the only browser-triggered
  provider calls (`/geocode`, `/point`) through bounded, allowlisted caches.
  `storm/integration.py` composes STORM, SKYLINE and airport records without
  provider access or writes.
- **Worker:** `storm/collector.py` persists provider health, request ledger,
  stations, observations, forecast runs/values, alerts/geometries/versions,
  radar catalog and retention. Collection is scheduled by the existing worker,
  uses transactional writes and survives restart.
- **Database:** 13 `nexus.storm_*` tables at head
  `0008_storm_alert_intelligence`, owned by `nexus_migrator`; `nexus_app` has
  only the table privileges needed for runtime reads/writes/retention and no
  schema `CREATE`.
- **Data classification:** forecast values are `forecast`; NWS alerts are
  `official_alert`; radar is `observation`; GOES-East is
  `satellite_observation`; station records are `observation`. Model valid time
  and observed time are separate fields in contracts and UI.
- **Scheduling:** alerts 180 s, observations 600 s, forecasts 1,800 s, radar
  catalog 300 s, station metadata 86,400 s. All are configurable and clamped.
- **Failure boundary:** no provider call from the browser; provider timeout,
  HTTP errors, malformed payloads and missing fields become issues or
  unavailable states. Stored data is retained and explicitly marked stale; it
  is not silently replaced with zeroes or clear conditions.

## 4. Provider coverage and limitations

| Provider | Products | Classification | Coverage in this deployment | Cadence | Limits and attribution |
| --- | --- | --- | --- | --- | --- |
| NOAA/NWS | Alerts, zones, station metadata, observations, grid hourly/daily forecasts | Official alerts and observations; NWS gridded forecasts | `DC,MD,VA,GA`; 4 stations (KDCA, KIAD, KBWI, KATL) | Alerts 180 s; observations 600 s; forecasts 1,800 s; metadata 86,400 s | Configured scope only; alert zone resolution cap 24/collection; provider delays can leave an observation stale. Attribution: NOAA National Weather Service. |
| Open-Meteo | `best_match` hourly/daily model forecast | Forecast | 4 configured saved locations, one refreshed per cycle | 1,800 s | No model-run issuance time; the requested model is `best_match` and provider echo is absent. Attribution: Weather data by Open-Meteo.com. |
| NOAA nowCOAST | CONUS, Alaska, Hawaii, Caribbean, Guam reflectivity mosaics | Observation | 5 products, provider frames from the WMS catalog | 300 s catalog | Provider imagery only; no invented coverage; download budget and proxy caps apply. Attribution: nowCOAST/NOAA. |
| Iowa Environmental Mesonet | `n0q`, `n0r` radar compositions | Observation | 2 products, rolling archive | 300 s catalog | Archive grows only while the worker is running; one composition per collection. Attribution: Iowa Environmental Mesonet, Iowa State University. |
| NASA GIBS / NOAA GOES-East | GeoColor, clean IR Band 13, visible Band 2 | Satellite observation | Full-disk provider imagery; 24 frames per product | On demand; metadata cache 300 s | Visible is daylight-only; latest image lags real time; product tile path is allowlisted and zoom-capped. Attribution: NASA GIBS / NOAA GOES-East ABI. |
| NWS zone boundaries | County/forecast zones | Official geometry | Cached on demand; current audit archive had no zone-only alert | With alert collection | Zone fetch is bounded per collection; a cap can leave later alerts partial. |

Final live provider status: **9/9 fresh**, `state=ok`, `partial=false`, no last
error. Station metadata was last successfully refreshed at 2026-12-07T23:23Z
by design (daily cadence), while observations and forecasts were refreshed
within minutes. This distinction is visible in `/providers` and is correct.

Provider budgets are configured but not consumed by the browser: NWS 2,000,
Open-Meteo 1,500 and raster 2,000 requests per day, with the worker request
ledger shared across processes. The observed ledger contained 517 requests over
the audit window (about 17.5 hours, roughly 710/day), including verification
and manual collection; this is below the configured daily caps. Provider quota
behavior over a full day remains a deployment observation.

## 5. Live-data verification evidence

### 5.1 NWS alerts: upstream versus stored

At approximately 16:46Z the upstream call

```
https://api.weather.gov/alerts/active?area=DC%2CMD%2CVA%2CGA
```

returned HTTP 200 with 4 features:

| Upstream feature | CAP status | Stored? | Active in API? |
| --- | --- | --- | --- |
| Test Message, Montgomery | Test | No | No |
| Flood Warning, Whitfield, GA | Actual/Update | Yes | Yes |
| Flood Warning, Murray/Whitfield, GA | Actual/Update | Yes | Yes |
| Flood Warning, Brunswick/Greensville, VA | Actual/Update | Yes | Yes |

The database held 11 alert rows in total (including expired versions); exactly
3 were active at the API lifecycle query. A direct SQL search for `Test` in the
event or description returned 0. The worker log at 16:56:49Z recorded
`records=3 invalid=0 ignored=1`. This proves both the operational-status filter
and the area-parameter repair, not merely that the code contains a filter.

### 5.2 NWS station observation: KDCA

| Field | Upstream NWS latest | Stored NEXUS observation | Assessment |
| --- | --- | --- | --- |
| Time | 2026-12-08T15:00:00Z | 2026-12-08T15:00:00Z | Exact |
| Description | Clear | Clear | Exact |
| Temperature | 8 °C | 8.0 °C | Exact |
| Humidity | 45.751790094093 % | 45.751790094093 % | Exact |
| Wind | 320° at 14.832 km/h | 320° at 14.832 km/h | Exact |
| Gust | null | null | Missing remains missing |
| Barometric pressure | 102641.44 Pa | 1026.4144 hPa | Exact conversion |
| Visibility | 16093.44 m | 16093.44 m | Exact |
| Cloud layer | CLR at 3810 m | CLR at 3810 m | Exact |

At 16:46Z the observation was 1.78 hours old and the UI marked it **stale**.
The provider itself had not published a newer observation; NEXUS did not
substitute the model value or a fabricated current condition.

### 5.3 Open-Meteo modeled forecast

The stored Washington-DC hourly run was refreshed at 16:49:56Z. Its modeled
valid time was **17:00Z**, temperature 7.8 °C, apparent 4.7 °C, humidity 60 %,
dew point 0.6 °C, wind 7.6 km/h from 280°, gust 10.8 km/h, MSL pressure
1023.9 hPa, surface pressure 1020.8 hPa, visibility 31.3 km, cloud 4 %,
precipitation 0.0 mm and weather code 0. A subsequent independent request to
the upstream endpoint at the same local hour returned 8.0 °C, 59 %, 6.1 km/h,
1024.3 hPa and 1021.2 hPa. The small differences are consistent with a newer
model run; the stored timestamps, field separation and provider attribution
were correct. The requested model is now persisted as `best_match`, the
provider did not echo a model (`model_echoed=false`), and no issuance time is
invented. Daily metadata now carries the same `model_identification` string as
hourly metadata.

The live Washington summary rendered:

- **Measured:** 8 °C, KDCA 6.55 km, clear, 15:00Z, stale.
- **Modeled:** 8 °C, clear sky, Open-Meteo, valid 17:00Z.

The modeled condition no longer displays observed text, and the card shows the
model valid time. The browser comparison card was inspected after the fix:
`MODELED ... Clear sky ... open_meteo · 12:00 PM`, while the measured line
remains a separate `MEASURED` block.

### 5.4 Radar and satellite bytes

| Check | Observed |
| --- | --- |
| Products | 7 (5 nowCOAST, 2 IEM) |
| Frames | 989 stored at the 16:57Z read |
| `limit=2` | 14 frames, exactly 2 per product, `truncated=true` |
| `limit=500` | 248 frames, all 7 products, `truncated=false` |
| IEM tile | HTTP 200, 1,002 bytes, `image/png`, `X-Radar-Frame: 2026-12-08T16:55:00Z`, `Cache-Control: public, max-age=86400, immutable` |
| Naive tile timestamp | HTTP 422 |
| Unknown provider | HTTP 422 |
| Unknown satellite product | HTTP 404 |
| Satellite metadata | GeoColor 16:00Z, clean IR 16:20Z; 24 frames each |
| GeoColor tile | HTTP 200, 161,874 bytes, `image/png`, `X-Satellite-Time: 2026-12-08T16:00:00+00:00` |

### 5.5 Fabricated or hardcoded production data

A source search across STORM backend, frontend and integration code found no
production demo branch, mock provider, placeholder count or invented fallback.
Matches for “demo”, “sample” and “fixture” are confined to tests, E2E fixtures,
documentation, input placeholders and comments that explicitly reject
fabrication. STORM production paths do not seed synthetic event, weather or
radar rows. The NWS Test Message, which could be mistaken for a warning, is
excluded at ingestion and counted.

### 5.6 Consistency across layers

| Layer | Value | Classification | Time source |
| --- | --- | --- | --- |
| Radar | nowCOAST/IEM reflectivity | Observation | Provider frame time |
| Alert | 3 NWS Flood Warnings | Official alert | NWS sent/expiry timestamps |
| Station | KDCA 8 °C | Observation | NWS observation timestamp |
| Model | 7.8 °C / 17:00Z | Forecast | Provider valid time; no issuance time |
| Satellite | GeoColor / clean IR | Satellite observation | GIBS `Layer-Time`/Date header |
| Saved summary | 8 °C modeled + station block | Forecast / observation | Stored run and station timestamps |
| Aircraft | Latest confirmed fix | Aircraft observation | SKYLINE snapshot time |

No layer time was substituted for another in the Overview, STORM time
coordination strip or integration panels.

## 6. Test results

All checks were run against the current uncommitted workspace on the Windows
development host; no hosted CI run or production deployment was performed.

| Suite | Command | Result |
| --- | --- | --- |
| Backend | `backend/.venv/Scripts/python.exe -m pytest -q` from `backend` | **272 passed**, 2 SQLite datetime deprecation warnings |
| Backend lint | `ruff check --config backend/pyproject.toml backend scripts` | Passed |
| Backend format | `ruff format --check --config backend/pyproject.toml backend scripts` | 69 files already formatted |
| Frontend types | `npx tsc --noEmit` | Passed |
| Frontend lint | `npx eslint src e2e --max-warnings=0` | Passed |
| Frontend format | `npx prettier --check src e2e` | Passed |
| Frontend unit | `npx vitest run` | **112 passed** (13 files) |
| Frontend build | `npm run build` | Passed (Vite chunk warning remains) |
| Browser | `NEXUS_E2E_URL=http://127.0.0.1:5174 npx playwright test` | **59 passed** in 1.7 m |
| Migration | `alembic current` / `alembic check` | `0008_storm_alert_intelligence (head)` / no new operations |

The browser suite includes CORE/workspace navigation, ATLAS, SKYLINE, airport,
STORM radar, location intelligence, alerts, atmosphere, motion and
cross-module integration. Existing tests were not deleted or weakened. One
test was made deterministic by pinning satellite metadata in a page route; it
still asserts the mismatch disclosure and no longer depends on live providers
happening to disagree. The live-data and fixture paths are separately covered.

### 6.1 Failure-mode verification

| Scenario | Observed behavior and evidence |
| --- | --- |
| Provider timeout | Bounded fetch raises `timeout`; collector records a failure and keeps stored data. Unit coverage includes timeout/transport errors. |
| HTTP 429 | Retry-After is parsed and capped; the provider enters cooldown without a second request when the delay exceeds the retry budget. `test_throttle_stops_retries_and_reports_retry_after`, `test_long_retry_after_fails_without_a_second_attempt`. |
| Provider 5xx | Transient 5xx retries and succeeds; persistent failure becomes an issue/degraded state, not an empty success. `test_transient_server_error_retries_then_succeeds`; outage browser fixtures. |
| Malformed response | Missing/misaligned fields, wrong units, invalid geometry and non-object JSON are rejected or counted; valid rows are retained. Open-Meteo/NWS parser tests. |
| Missing observation values | KDCA gust was null upstream and stored null; the browser shows an unknown value, not zero. Live comparison and `intel.test.ts`. |
| Missing radar frame | Unknown stored frame returns 404; a provider outage produces an explicit unavailable message; stale frames are labelled STALE. `storm.spec.ts` and live checks. |
| Expired cache | Tile/atmosphere caches expire and re-fetch; stale atmosphere is bounded and disclosed. Cache expiry/stale tests. |
| Worker restart | Isolated worker restarted; stored rows remained and the next collection refreshed health. Readiness stayed healthy. |
| Database restart | Isolated PostgreSQL restarted; data and system identity remained; readiness briefly returned 503 and recovered to 200 in about one second. |
| Temporary network loss | Worker `collector_egress` was disconnected; collection failed after about 3 s with `transport_error`, the API kept 3 stored alerts in a degraded state, and a later collection restored `ok`. No alert was deleted. |
| Unsupported geographic region | Atmosphere bbox outside model coverage/large boxes return 422; radar outside a product footprint has no invented imagery; the UI does not present it as clear. |
| Duplicate/unselected playback | Playback uses provider frames only; rapid scrub requested no unselected frames; unmount produced no further radar requests. |

The only test change during this audit was:

- `frontend/e2e/storm-atmosphere.spec.ts`: the “time mismatch” case now pins
  satellite `latest_time` to a value different from the model valid time. The
  previous version failed legitimately when live model and satellite timestamps
  happened to align; the UI behavior was correct.

No automated route-level regression test exists for the per-product radar
frame limit; that defect was verified with live `limit=2` and `limit=500`
requests. This is a test-coverage gap, not a known failure.

## 7. Performance measurements

### 7.1 API response times

Three requests per route, local loopback API, medians in milliseconds:

| Route | HTTP | Body | Median | Range |
| --- | ---: | ---: | ---: | ---: |
| `/api/storm/status` | 200 | 8,248 B | 30.1 ms | 7.5–77.3 |
| `/api/storm/overview` | 200 | 11,234 B | 44.5 ms | 39.9–57.9 |
| `/api/storm/providers` | 200 | 7,959 B | 5.2 ms | 3.9–27.7 |
| `/api/storm/alerts?limit=20` | 200 | 3,636 B | 29.4 ms | 6.9–31.4 |
| `/api/storm/alerts/geojson?limit=200` | 200 | 2,794 B | 5.4 ms | 4.9–22.8 |
| `/api/storm/radar/frames?limit=5` | 200 | 27,798 B | 7.3 ms | 6.6–23.4 |
| `/api/storm/radar/frames?limit=500` | 200 | 146,880 B | 10.2 ms | 10.1–28.9 |
| `/api/storm/locations/summaries` | 200 | 3,726 B | 24.0 ms | 22.5–44.9 |
| `/api/storm/locations/washington-dc/summary` | 200 | 37,544 B | 22.5 ms | 10.6–30.9 |
| `/api/storm/stations?limit=10` | 200 | 3,826 B | 29.7 ms | 28.9–31.7 |
| `/api/storm/atmosphere/layers` | 200 | 11,505 B | 2.3 ms | 2.2–23.9 |
| `/api/storm/atmosphere/field?...` | 200 | 90,778 B | 22.0 ms | 4.7–206.5 (cold) |
| `/api/storm/atmosphere/satellite` | 200 | 3,880 B | 24.5 ms | 2.3–685.5 (cold) |
| `/api/storm/analytics/region?...` | 200 | 6,521 B | 43.6 ms | 27.4–45.9 |

These are local development-host measurements, not HP ENVY measurements.
Cold atmosphere calls include provider metadata/field work; cached calls are
single-digit to low-tens of milliseconds. No route exceeded 700 ms in this
sample. The largest response observed was the 146,880-byte radar catalog at
`limit=500`; the API caps frames and fields.

A short read-only concurrency sample (240 requests across `/status`,
`/overview` and `/alerts`, 12 workers) completed with **240/240 HTTP 200** in
3.237 s (74.1 requests/s), median 147.6 ms and p95 237.1 ms. A container
snapshot during the sample showed API 124.98 % CPU and 134.9 MiB, worker
49.63 % CPU and 93.36 MiB (coinciding with a collection), and database 20.99 %
CPU and 80.68 MiB. This is a short local read sample, not a capacity or
production-host benchmark; it shows no request errors or pool exhaustion.

### 7.2 Browser load and interaction

Headless Chromium, 1440×900, live isolated stack, Vite dev server:

| Metric | Measured |
| --- | --- |
| DOMContentLoaded | 162 ms |
| Load event | 163 ms |
| First Contentful Paint | 372 ms |
| JS heap after 4 s | 37.3 MB |
| API requests during load | 31 |
| API response bytes | 33.8 KB |
| Radar tile requests | 22 |
| Console/page errors | 0 |

Playback at 1×, 2× and 4× advanced and wrapped provider frames correctly; a
rapid scrub issued no errors. The existing radar tests completed in 3.8 s,
including browser setup, playback and scrub. The atmosphere full-layer install
test completed in 3.0 s. These durations include Playwright overhead and are
not a frame-rate guarantee.

### 7.3 Findings and corrections

- **Unbounded caches:** radar tile cache was entry-bounded but could hold
  ~1 GiB of maximum-size tiles. It now has a 64 MiB byte budget and rejects
  oversized tiles. Satellite disk cache is capped at 128 MiB/512 files;
  satellite memory has its own 64 MiB budget. Tests cover eviction and
  oversized-tile rejection.
- **Provider request bounds:** synchronous fetches now use a helper that
  refuses redirects, ignores environment proxies, enforces host allowlists and
  streams with a hard byte cap/timeout. Radar tile proxy remains at 2 MiB per
  tile, zoom ≤10, eight concurrent fetches and no redirects.
- **Duplicate polling:** no duplicate STORM polling was found in the browser
  request trace. The STORM store owns playback outside React; only leaf
  components subscribe to frame changes. Radar source creation and cleanup are
  exercised by the atmosphere cleanup test and the radar unmount test.
- **Expensive queries:** lifecycle and spatial filters use indexes and bounded
  windows; alert count limits are 500 in Overview, 1,000 in regional queries
  and 200 recent rows. Radar per-product queries use `row_number()` over the
  requested window. No missing STORM index was identified in the exercised
  paths.
- **Unbounded API responses:** all public filters have explicit maxima
  (`limit` ≤500, observations ≤1,000, bbox ≤108 characters, atmosphere field
  ≤120°×70° and ≤15×15 samples). The Atmosphere and satellite proxies have
  byte and time caps.
- **Memory leaks / repeated map sources:** no leak was observed in the short
  browser run; layer disable/remove paths and unmount behavior are exercised.
  A multi-hour soak remains unverified.

## 8. Resource utilization

### 8.1 Containers at idle

`docker stats --no-stream` on the isolated stack:

| Container | CPU | Memory | Limit | Use |
| --- | ---: | ---: | ---: | ---: |
| API | 0.06 % idle / 124.98 % under read load | 131.4 idle / 134.9 MiB load | 384 MiB | 34.2–35.1 % |
| Worker | 0.00 % idle / 49.63 % during coincident collection | 91.68–93.36 MiB | 256 MiB | 35.8–36.5 % |
| PostgreSQL/PostGIS | 0.01 % idle / 20.99 % under read load | 67.57–80.68 MiB | 896 MiB | 7.5–9.0 % |

Both application containers run as `10001:10001`, read-only root filesystems,
all capabilities dropped and `no-new-privileges`. Only the API publishes a
host port, and it is bound to `127.0.0.1:8095`. The GPU desktop is not required;
the stack ran CPU-only.

### 8.2 Database and cache growth

At the 16:57Z read the database was **21 MB**. Largest STORM relations:

| Relation | Live rows | Total size |
| --- | ---: | ---: |
| `storm_raster_frames` | 989 | 1,168 kB |
| `storm_forecast_values` | 2,730 | 960 kB |
| `storm_forecast_runs` | 65 | 160 kB |
| `storm_alerts` | 11 | 328 kB |
| `storm_provider_requests` | 517 | 184 kB |

Retention defaults are observations 30 days, forecast runs 14 days, alerts 180
days, provider request ledger 14 days and radar catalog metadata 48 hours.
Forecast pruning always keeps the newest run per location/provider/product,
even when that run is older than the window. Alert versions and geometries
cascade with their alert.

Projected steady state, from the measured row sizes and configured cadence
(not a benchmark): about 17,000 forecast values/day × 14 days ≈ 240k values,
roughly 90–100 MB for values before indexes; forecast runs roughly 1 MB/day,
14 MB retained; radar metadata a few thousand rows (provider rolling window)
rather than tens of thousands; observations are small. A steady database in the
low hundreds of MB is expected on this workload. This is an estimate, not a
soak measurement, and no hard PostgreSQL volume quota is configured.

Cache bounds: radar tiles 64 MiB memory/6 h, satellite tiles 64 MiB memory and
128 MiB/512 files on disk, atmosphere field cache keyed by bbox/quality with a
10-minute fresh/6-hour stale limit. Radar has no disk cache. Satellite disk
cache lives under the container temporary directory, so it is bounded but not
shared between replicas.

Provider request ledger: 517 rows over roughly 17.5 hours ≈ 710 requests/day,
well below the configured NWS 2,000, Open-Meteo 1,500 and raster 2,000 budgets.
This includes verification/manual collection and is not a 24-hour production
sample.

## 9. Security findings

### 9.1 Controls verified

| Area | Control | Evidence |
| --- | --- | --- |
| Coordinate input | Latitude/longitude bounded to WGS84; point `name`/timezone validated | `latitude=91` returned 422; Pydantic `PointQuery`; unit tests |
| Bounding boxes | Four finite numbers, longitude ±180, latitude within model coverage, ordered, area-limited | `-200,0,-100,10` and `0,0,0,0` returned 422; 180×160° atmosphere box returned 422 |
| Pagination | Explicit maxima; no unbounded list route | `limit=100000` returned 422; station/alert/raster maxima 500; observations 1,000 |
| Time windows | Bounded hours/days; radar tile timestamp must include an offset | Naive radar timestamp returned 422; forecast 1–168 h; alert 1–720 h |
| Raster allowlists | Only `nowcoast.noaa.gov` and `mesonet.agron.iastate.edu`; only stored frames | Unknown provider 422; unknown frame 404; 11 tile tests |
| Satellite allowlist | Only `gibs.earthdata.nasa.gov`; product allowlist; 7-day history; zoom ≤ product max | Unknown product 404; too-old frame 422; actual GIBS tile 200 |
| Redirect handling | No redirects followed; environment proxies disabled for bounded sync fetches | `fetch_sync_bounded` and both tile clients; unit tests |
| SSRF | The API builds upstream URLs itself; no request parameter accepts a URL. Provider-supplied URLs are validated against exact hosts and HTTPS. | Source review; `safe_provider_url`; allowlist tests |
| Timeouts | Collector timeout 8 s; tile fetch 6 s; atmosphere bounded by settings; Nginx API read timeout 8 s | Compose/runtime configuration; live cold calls below 700 ms |
| Response size | Sync JSON cap configured; radar/satellite tiles 2 MiB; atmosphere default 8 MiB; geocode 512 KiB | Streaming byte checks; oversized payload tests |
| External links | Alert source links and basemap URLs are validated to HTTPS/allowed hosts before rendering | `safe_provider_url`, `frontend/src/features/map/style.ts`, alert tests |
| Secrets | No provider or DB credential in frontend source, build args or browser requests | Source search; same-origin API; Compose environment scoping |
| Access control compatibility | Same-origin API; no CORS middleware; Nginx CSP `connect-src 'self'`; private network only | `frontend/nginx.conf`; no CORS route; loopback publish |
| Process isolation | Non-root UID, read-only root, all caps dropped, no-new-privileges, loopback-only published port | `docker inspect` and `ps` |
| SQL safety | Bound parameters; no user-supplied identifiers; role grants limited | SQLAlchemy queries; grants query |

HTTP security checks executed against the running API:

| Request | Result |
| --- | --- |
| `/point?latitude=91…` | 422 |
| `/stations?bbox=-200…` | 422 |
| `/stations?limit=100000` | 422 |
| `/radar/frames?limit=100000` | 422 |
| `/atmosphere/field?bbox=-180,-80,180,80&quality=high` | 422 |
| `/radar/tiles/iem/n0q/12/0/0.png` | 422 |
| `/radar/tiles/evil/n0q/2/0/0.png` | 422 |
| `/radar/tiles/…?time=no-offset` | 422 |
| `/atmosphere/satellite/tiles/not-a-product/…` | 404 |

### 9.2 Residual security limitations

- **No application authentication or authorization.** The architecture relies
  on a private network/Tailscale boundary and a loopback-only published port.
  Adding a remote public origin without an authenticating proxy would expose
  read routes and the on-demand provider caches.
- **No per-client rate limit on `/geocode` and `/point`.** They are bounded by
  host allowlists, timeouts, byte caps and process caches, but a client on the
  private network can request many distinct coordinates and cause upstream
  calls. The worker ledger does not charge these browser-triggered calls.
- **The tile proxy host allowlist is enforced in application code, not by a
  network egress ACL.** A compromised API process could still reach other hosts
  allowed by the Docker network. The existing `collector_egress` separation is
  the control; no unrestricted image proxy or arbitrary URL fetch is exposed.
- **No WAF/CSP for API responses.** Nginx sets CSP for the SPA and passes API
  responses; JSON is not executable, but a future HTML error page should keep
  `nosniff` and the existing headers.
- No secrets were printed or committed during this audit. `.env.production` is
  operator-managed and was not read.

No critical or high-severity security defect remained after the fixes. The
SSRF/redirect/unbounded-fetch issue was the material security correction in
this phase.

## 10. Defects discovered and corrected

| # | Severity | Defect and impact | Correction | Verification |
| --- | --- | --- | --- | --- |
| 1 | High | NWS URL repeated `area=DC&area=MD…`; the provider selected only the first state, hiding alerts in every later configured state. | One comma-separated `area` value in `providers/nws.py`. | `test_nws_alerts_url_carries_each_configured_area`; live GA and VA alerts stored. |
| 2 | High | CAP Test/Exercise messages were accepted as live alerts, risking a false warning in the console. | `_operational_alert` filters non-`Actual` statuses; `AlertBatch.ignored_count`; collector logs. | `test_nws_alerts_excludes_non_operational_messages`; live `ignored=1`, 0 test rows. |
| 3 | High | SQL `COALESCE`/nullable comparisons made alerts without `ends_at` or `expires_at` disappear from lifecycle-filtered queries; the default active view could show zero during a real warning. | Explicit `IS NOT NULL` branches in `_alert_state_clause`. | SQLite regression test; live active view returned 3. |
| 4 | Medium | Radar `limit` was applied to the combined result, so one product could consume the cap and later products were truncated. | `row_number()` partitioned by provider/product; per-product cap; accurate `truncated`. | Live `limit=2` returned 14 (2×7); `limit=500` returned 248; no automated route test yet. |
| 5 | Medium | Radar tile times without a timezone offset were accepted, making the cache key ambiguous. | Explicit timezone/offset validation before cache lookup. | Live naive request 422. |
| 6 | High | Synchronous provider fetches followed redirects, honored environment proxies and could read unbounded bodies; a malicious or compromised provider response could consume memory or reach an unintended host. | Added `fetch_sync_bounded`/`SyncFetchError` with HTTPS/exact-host allowlist, no redirects, `trust_env=False`, timeout and streaming byte cap; used by intel, atmosphere and satellite metadata. | Allowlist, redirect, header, byte-limit tests; live tiles remain bounded. |
| 7 | Medium | Radar and satellite caches were entry-bounded but could hold hundreds of MiB or a GiB of large tiles. | Byte-budgeted `TileCache` (64 MiB radar, 64 MiB satellite); 128 MiB/512-file satellite disk cap; oversized tile rejection. | Cache budget/eviction and disk pruning tests. |
| 8 | Medium | Retention defaults did not match the operational budget; provider logs had no independent retention. | 30-day observations, 14-day forecasts, 180-day alerts, 14-day provider logs, 48-hour radar metadata; all configurable; test assertions and docs. | `test_storm_retention.py`; config/env examples. |
| 9 | Medium | Saved comparison card used observed text/code on the modeled row and omitted model time, misclassifying forecast data. | `SavedLocations.tsx` uses `modeled_weather_code`/`weatherLabel` and `modeled_at`. | Browser card inspection; 59-test suite. |
| 10 | Low | Overview label claimed “Contiguous United States provider coverage” for a combined world-wide radar extent; alert layer inherited radar coverage bounds. | Honest combined-radar label; alert layer coverage `None`. | Live `/overview` inspection after rebuild. |
| 11 | Low | Open-Meteo `requested_model` was hardcoded `null` despite documentation; provenance could not distinguish a requested model from a provider echo. | `normalize(..., requested_model=...)`; collector passes the configured model; both hourly/daily metadata record `best_match` and `model_echoed=false`. | New backend test; live row shows `best_match` and model identification. |
| 12 | Low (test reliability) | Atmosphere mismatch test depended on live satellite metadata being later than the model; it failed when both aligned, although the UI was correct. | Pin satellite metadata in the test route while retaining the mismatch assertion. | Targeted test and full 59-test suite pass. |
| 13 | Low | Satellite timestamps outside the 7-day/future window returned 503, misclassifying a client input error as a provider outage. | Map `future_satellite_time` and `satellite_time_too_old` to HTTP 422 with an explicit window message. | Live old/future tile requests return 422 after rebuild. |
| 14 | Medium (production config) | The documented STORM atmosphere, forecast-horizon/model, and custom-location environment values were not passed by Compose, so changing them had no effect. | Forward the settings in `compose.yaml` and document the mapping in the production runbook. | `docker compose config` rendered defaults and explicit overrides; backend suite remained at 272 passed. |

Documentation updated for retention, provider coverage, deployment settings,
radar limits/timezone behavior and the Open-Meteo provenance contract. No test
was deleted or weakened; one test was made deterministic as described.

## 11. Outstanding limitations

1. **Remote access is unverified.** No authorized remote origin or Tailscale
   route was available. The application was exercised only through loopback
   `127.0.0.1:8095` and Vite `127.0.0.1:5174`.
2. **Homelab deployment is unverified.** No production deployment was
   authorized. CPU-only Compose and the production build were exercised; the HP
   ENVY, its storage, its DNS/TLS path and its resource limits were not.
3. **Zone-derived alert geometry is not live-verified.** The current NWS feed
   contained only direct polygons. The unit path covers zone resolution,
   partial coverage and failure; an active zone-only alert is needed for
   end-to-end evidence.
4. **CI browser smoke still depends on live providers.** The workflow leaves
   STORM enabled and the live radar/atmosphere/location tests query real
   upstream services. A provider outage, an empty alert feed, or changed model
   timing can fail CI even when the application is correct. Minimum fix: seed
   deterministic STORM fixtures and route the browser tests to them, or gate
   live smoke separately from the required quality gate.
5. **No application auth or per-client throttle.** Appropriate for the
   existing private-network deployment only. If remote access is exposed
   beyond the private boundary, add an authenticating reverse proxy and request
   limits before enabling it.
6. **Process-local caches.** Geocode/point, radar and atmospheric caches are
   per API process; multiple replicas or restarts start cold and can duplicate
   upstream work. There is no shared cache. Keep a single API replica or add a
   shared cache before horizontal scaling.
7. **No hard database disk quota.** Retention is time-based and cache bytes are
   capped, but PostgreSQL has no per-database size limit. Monitor volume usage;
   add an alert/cleanup policy for the host volume before long-term unattended
   operation.
8. **No sustained soak.** Measurements cover minutes, not 24–72 hours. Provider
   quota consumption, cache churn, memory growth, PostgreSQL bloat/vacuum and
   alert volume over a full cycle remain deployment observations.
9. **Radar per-product limit lacks a route-level automated regression.** Live
   checks cover it; add a database-backed API test.
10. **Vite still warns about the MapLibre chunk size.** The production build is
    510.58 kB + 1,118.63 kB (gzip 148.10 + 308.77 kB) plus MapLibre worker. It
    loaded successfully; the warning is a performance/polish limitation.
11. **Provider scope.** Alerts are limited to configured states and stored
    geometry; Open-Meteo is `best_match` with no issuance time; NWS observations
    can be delayed; satellite frames lag and visible is daylight-only; radar
    history depends on worker uptime and the provider window.
12. **No production observability stack.** STORM exposes provider health,
    counts and request ledger, but there is no alerting, metrics backend or
    external uptime probe in this repository.

## 12. Deployment and rollback instructions

### 12.1 Preconditions

- A generated `.env.production` (never committed) with independent admin,
  migrator and application database passwords.
- Docker Engine with Compose v2 and enough disk for the database volume.
- The private HTTPS/Tailscale origin, if remote access is intended, configured
  outside this repository.
- No GPU is required. The verified stack ran CPU-only.

### 12.2 Start or upgrade the isolated/production stack

From the repository root:

```bash
export ENV_FILE=.env.production
docker compose --env-file "$ENV_FILE" -f compose.yaml config --quiet
docker compose --env-file "$ENV_FILE" -f compose.yaml up -d --build --wait --wait-timeout 180
docker compose --env-file "$ENV_FILE" -f compose.yaml run --rm --no-deps migrate alembic current
docker compose --env-file "$ENV_FILE" -f compose.yaml run --rm --no-deps migrate alembic check
```

`migrate` is a one-shot service; the API and worker start only after it
completes. The expected head is `0008_storm_alert_intelligence`. Confirm the
published port is loopback-only:

```bash
docker compose --env-file "$ENV_FILE" -f compose.yaml port web 8080
# expected: 127.0.0.1:8090
curl -fsS http://127.0.0.1:8090/api/ready
curl -fsS http://127.0.0.1:8090/api/storm/status
curl -fsS http://127.0.0.1:8090/api/storm/providers
```

The ready response must be `{"status":"ready"}`. Provider status should be
fresh after the first scheduled collections; a newly started worker may show
`never` until its first successful cycle. Trigger one bounded development
collection only when the development override is intentionally enabled; do
not use manual collection as a production scheduler.

### 12.3 Smoke checks after authorization

```bash
curl -fsS 'http://127.0.0.1:8090/api/storm/radar/frames?limit=2'
curl -fsS 'http://127.0.0.1:8090/api/storm/alerts?lifecycle=active&limit=20'
curl -fsS 'http://127.0.0.1:8090/api/storm/overview'
```

Check that all 7 radar products appear, at most 2 frames per product are
returned, active alerts match the provider scope, and Overview warning counts
are not presented as an all-clear. In the browser, verify one real radar tile,
one alert detail, one saved-location summary, one atmospheric field and one
satellite tile. A 200 response alone is not a deployment success.

### 12.4 Rollback

Phase 5G adds no migration. The safe rollback for a 5G-only regression is to
redeploy the previous application image while keeping schema head `0008`:

```bash
docker compose --env-file "$ENV_FILE" -f compose.yaml up -d --no-build \
  --force-recreate --wait --wait-timeout 120
```

If rolling back before Phase 5D, do not run the old image against the newer
schema. Take a database dump before any downgrade, then use the documented
Alembic downgrade only when its destructive effect is understood:

```bash
docker compose --env-file "$ENV_FILE" -f compose.yaml run --rm --no-deps \
  migrate alembic downgrade 0007_storm_saved_locations
```

That downgrade removes 0008 alert intelligence structures and cannot restore
rows created after the upgrade; restore the pre-upgrade dump instead when
preserving alert history matters. Stop the API and worker before restoring a
dump so no writer races the restore. Never run a downgrade against production
without a verified backup.

### 12.5 What was actually performed

| Check | Result |
| --- | --- |
| `docker compose config --quiet` | Passed for the isolated project |
| Image builds | API and worker built from the current workspace |
| Migration | `0008_storm_alert_intelligence (head)`, `alembic check` clean |
| Startup order | Migrate completed; API and worker healthy |
| API readiness | 200 |
| Worker heartbeat | Fresh; scheduler rows every 10 s |
| DB/worker restart | Stored data survived; readiness returned after restart |
| Production host | **Not performed — no authorization** |
| Remote access | **Not performed — no authorized origin** |

## 13. Recommended next improvements

Priority is based on risk to continuous operation, not feature ambition.

1. **P0 — Make CI deterministic for STORM.** Seed recorded alert, radar,
   forecast, atmosphere and satellite fixtures in the Compose smoke job; keep
   live-provider checks as a separate optional smoke. This removes the largest
   false-failure source in the required gate.
2. **P0 — Add authenticated access control before any non-private exposure.**
   Terminate TLS and authentication at the reverse proxy, add per-IP/request
   limits for `/api/storm/point` and `/api/storm/geocode`, and document the
   trusted proxy boundary.
3. **P1 — Live-test zone-derived alerts.** Capture an official zone-only alert
   fixture or wait for a live one; assert `zone_derived`/`zone_partial`
   provenance, saved-location intersection and UI labeling end to end.
4. **P1 — Add the radar per-product route regression** against PostgreSQL,
   including `limit=2`, `truncated=true` and a bbox filter.
5. **P1 — Add a 24–72 hour soak and disk/volume monitoring.** Record DB size,
   dead tuples, cache hit rate, provider request counts, worker restarts and
   browser memory. Add an operator alert when the volume crosses a threshold.
6. **P2 — Decide cache topology for scaling.** A shared Redis/HTTP cache or
   sticky single-replica policy avoids duplicate geocode/point/radar work.
7. **P2 — Add provider canaries and alerting.** Alert on consecutive failures,
   cooldown, stale provider rows and an alert feed that stays empty while a
   known active event exists.
8. **P2 — Reduce the MapLibre bundle warning** with route-level code splitting
   if the initial transfer becomes a problem on the target host.
9. **P2 — Add ETag/conditional GETs for the large read routes** if multiple
   clients begin polling; today the local API is fast and bounded.
10. **P3 — Add a documented retention tuning table** with observed row sizes
    after the soak, so the operator can choose 30/14/180 days from evidence.

## 14. Final STORM readiness assessment

| Area | Assessment |
| --- | --- |
| Phase 5A data foundation | **Verified** locally; live provider and DB/API/browser agreement |
| Phase 5B radar workspace | **Verified** with genuine tiles, playback, proxy bounds, stale states and cleanup |
| Phase 5C location intelligence | **Verified** with live station/model separation, charts, saved locations and failure isolation |
| Phase 5D severe weather | **Core verified**; zone-derived geometry is implemented but not live-verified |
| Phase 5E atmosphere | **Verified** with sampled ECMWF fields, real GIBS imagery and separate timestamps |
| Phase 5F cross-module | **Verified** across STORM, SKYLINE and Overview; ATLAS unchanged |
| Security | No critical/high residual after fixes; private-network assumptions documented |
| Reliability | Graceful provider failure, restart, stale-data and cache bounds verified; no soak |
| Performance | Local latency and memory acceptable; production host unmeasured |
| Deployment | Isolated CPU-only Compose and migrations verified; homelab deployment not authorized |
| Remote access | **Blocked**: no authorized remote origin |

**Decision:** Phase 5 core functionality is independently verified and ready
for continued **local/private** operation on the tested CPU-only architecture.
Phase 5 is **complete for the verified local surface**. It is **not yet
production-verified** on the homelab or remote-access path, and it should not be
described as such until an authorized deployment smoke test is completed.

The minimum remaining work for an unconditional production-readiness statement
is:

1. Authorized deployment on the HP ENVY, with the documented migration,
   readiness, provider and browser smoke checks.
2. An authorized remote-access test through the actual Tailscale/HTTPS origin,
   including mobile layout and CSP behavior.
3. A deterministic CI fixture path (or an accepted, documented live-provider
   gate), plus a live zone-derived alert check.
4. A short soak with disk, memory, provider quota and database-growth
   measurements.

No SIGNAL work, commit, push, image publication, deployment or homelab change
was performed. The workspace remains uncommitted for review.
