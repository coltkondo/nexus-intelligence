# STORM atmospheric visualization

Phase 5E adds a bounded atmospheric layer framework to STORM. It preserves the
radar catalog, radar tile proxy, official alerts, location intelligence and the
existing worker schedules. The atmospheric path is on-demand and read-only; it
does not add continuous global-grid ingestion.

## Provider evaluation

| Capability | Selected source | What it actually is | Limits |
| --- | --- | --- | --- |
| Wind, temperature, pressure, cloud, humidity and gusts | Open-Meteo ECMWF IFS 0.25° forecast, sampled at requested coordinates | Genuine global model point forecasts, not a downloadable global grid | Free API is non-commercial, CC BY 4.0, 10,000 requests/day, 5,000/hour and 600/minute; each viewport request is one upstream request with many coordinates |
| Precipitation | Open-Meteo hourly model accumulation | Millimetres accumulated during the valid hour, not a rate | Displayed in mm; never presented as radar reflectivity |
| Satellite visible, infrared and GeoColor | NASA GIBS WMTS for NOAA GOES-East ABI | Provider-rendered georeferenced satellite imagery, not radar or model output | GOES-East full-disk/CONUS coverage; GeoColor about 1 km and IR about 2 km imagery; 10-minute cadence with provider latency; latest imagery is delayed by provider processing |
| Dense particle wind field | Not implemented | A sampled 0.25° source lattice is too coarse for defensible particle advection at street or storm scale | The vector layer remains; no synthetic dense field is generated |
| Global high-resolution weather model rasters | Not ingested | NOMADS/GRIB would require a separate subsetting and decoding pipeline, materially more disk, CPU and maintenance | Deferred unless the homelab deployment justifies it |

The free Open-Meteo API supports multiple comma-separated coordinates in one
request. STORM uses that capability only for a bounded viewport lattice. It does
not assume that the point API is an unrestricted global raster service, and it
records the requested/returned sample coordinates, model identifier, valid times
and fetched time. The source model is explicitly `ecmwf_ifs025`, whose grid is
0.25°; the display lattice is separate and is labelled with its actual spacing.

NASA GIBS is a tiled visualization service, not raw radiance data. The browser
never contacts GIBS directly: the API proxies only allowlisted products and
timestamps, with a bounded cache. The satellite layer is always labelled as
satellite imagery and never as precipitation radar. Visible Band 2 is marked
daylight-only and is not presented as useful at night.

## Shared layer registry

`backend/app/storm/atmosphere.py` owns the layer identifiers and metadata:
provider, product, coverage, source resolution, display sampling, units,
observation/forecast classification, legend stops, default opacity, time
controls and caveats. `GET /api/storm/atmosphere/layers` publishes that registry.
The frontend uses the same identifiers for activation, rendering and cleanup.

Model layers are one of:

- vector: wind speed/direction at sampled points;
- scalar: temperature, MSL pressure, surface pressure, precipitation, cloud
  cover, relative humidity or wind gusts;
- raster: one selected GOES-East satellite product.

Every layer can be independently toggled. Scalar and wind layers share one
field response; switching them does not create duplicate provider requests or
MapLibre sources. Satellite selection is one raster at a time. Removing a layer
removes its source and paint/listener state, and style reloads rebuild only the
active set.

## Sampling and timing

A field request accepts a WGS84 bounding box and a quality (`low`, `balanced`,
`high`). Grid dimensions are derived from the box aspect and capped at 7, 11 and
15 samples per major axis. The API fetches 24 hourly forecast values for each
sample in one bounded upstream request. The returned lattice is row-major from
south to north and west to east, with its actual latitude/longitude spacing.

The browser may select any returned forecast valid time. Interpolation is used
only to render the scalar image between samples; the point inspector reports the
nearest original sample and its distance. Temperature and field ranges are
computed over the retrieved grid at the selected valid time. Pressure contours
are generated only for mean sea-level pressure with marching squares and are
labelled derived. Surface pressure follows terrain, so drawing surface isobars
would emphasize elevation rather than weather; it remains a distinct raster
product without contours. No high/low markers are drawn because the selected
field is too coarse to make that classification operationally meaningful.

Atmospheric time is forecast valid time. Radar frames retain their observed
provider timestamps, and satellite frames retain the GIBS observation timestamp.
The interface displays each resolved timestamp and the mismatch separately; it
never silently treats a forecast valid time as an observation. Satellite frames
are requested at the provider's 10-minute sequence; individual gaps remain
unavailable rather than being filled.

## Wind convention and boundaries

The source direction is meteorological: the direction the wind comes **from**.
The map vector travels toward `(direction + 180°) mod 360°`. Eastward and
northward components are `speed * sin(bearing)` and `speed * cos(bearing)`
respectively. Longitude is wrapped to [-180, 180]; vectors that would cross the
antimeridian are omitted rather than drawn as a false global line. The field
request rejects boxes that cross the antimeridian, and the UI clamps its view
request to a single hemisphere span.

## Resource bounds

- One field call per expanded viewport/quality, cached for 10 minutes with a
  bounded six-hour stale fallback. Panning alone does not poll the provider;
  the user applies the current view explicitly. Field fetches are limited to
  two concurrent upstream requests; satellite tile fetches to four.
- Up to 225 sampled coordinates and 24 hourly values per field request.
- Two-viewport image canvases are rendered at up to 512 px and cached in a small
  bounded client cache; inactive image sources are removed.
- Satellite metadata is cached for five minutes and tiles for six hours, with a
  512-entry, **64 MiB** in-process LRU plus a **128 MiB / 512-file** on-disk cache in the API
  container's OS temp directory. Disk entries are pruned oldest-first and ignored
  if the directory is not writable. Tile zoom is capped at the provider
  product's matrix level (7 for GeoColor/visible, 6 for infrared).
- No continuous global ingestion, no background atmospheric worker job and no
  GPU/desktop-specific dependency. Low-quality mode reduces the lattice and
  mobile uses the same bounded renderer.

## Verification

Phase 5E was verified against the live API and a visible Chromium browser on
December 8, 2026. The registry returned 11 layers, the CONUS balanced field
returned 77 samples and 24 valid times at 0.25° source resolution, and GIBS
returned 24 frames per satellite product with real PNG tiles. The same tile was
requested twice and appeared once in the bounded disk cache. All eight model
fields and all three satellite products installed in the map; disabling them
left no atmospheric sources or layers. Point inspection, Fahrenheit/inHg
conversion, time mismatch disclosure, mobile layout and the existing radar,
alert, location and workspace suites were run. See
[progress](PROGRESS.md#phase-5e-storm-atmospheric-visualization) for exact test
counts and the full limitation list.

## Attribution

Model data is attributed to Open-Meteo and ECMWF IFS 0.25°. Satellite imagery is
attributed to NASA GIBS / NOAA GOES-East ABI. Both are secondary context, not
operational warning or navigation products.