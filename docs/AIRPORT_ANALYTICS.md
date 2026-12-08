# Airport analytics: wind, traffic, and experimental runway inference

These features are descriptive and experimental. They are not an operational runway-suitability assessment, an official airport traffic count, or an authoritative source for flight planning.

## Runway wind components

The latest valid METAR and published runway true headings are used. Wind direction is the direction the wind is **from**, as reported. Runway designators are magnetic and are never compared with true wind directions. The calculation uses both values as true references:

```text
delta = normalize(wind_direction_true - runway_heading_true)  # -180..180
headwind = wind_speed * cos(delta)
crosswind = wind_speed * sin(delta)
```

- Positive headwind is a headwind; negative headwind is a tailwind.
- Positive crosswind is from the **right** of the runway heading; negative is from the left.
- A zero crosswind has no side.
- Calm winds return zero components.
- Variable or missing direction returns unavailable components rather than a false precise value. A reported variable range is not treated as one direction.
- Gust components use the reported gust speed separately; gust speed never replaces sustained speed.
- Missing runway heading, speed, or observation produces an explicit unavailable reason.

The interface shows the calculations for each runway end and labels the observation age. It does not recommend a runway.

## Nearby traffic

Traffic reads confirmed stored aircraft positions from the existing SKYLINE archive. Client-side motion estimates, interpolated positions, and fabricated paths are never written to the archive and are never counted.

Radii are 5, 10, 25, or 50 nautical miles; the airport workspace defaults to 10 NM. Distances use PostGIS geography, so nautical miles are converted with 1,852 meters and measured on the sphere rather than from raw degree differences. The airport detail endpoint uses the same geodesic predicate for its headline nearby count.

The summary reports unique aircraft in the selected radius, airborne, ground, unknown ground status, fresh/stale, observations, and available altitude/speed ranges. Nearby aircraft are **not** described as arrivals or departures. An aircraft near an airport may be overflying or may belong to another airport.

The nearby list supports search, ground-status filtering, sorting, bounded pages, and synchronized selection with the radar inspector. It uses the shared SKYLINE selection store rather than a second aircraft table architecture.

### Historical aggregation

`GET /api/skyline/airports/{icao}/traffic/history` groups confirmed positions in the selected radius by a UTC-aligned time bucket. Each bucket reports:

- Distinct aircraft observed (deduplicated by aircraft identifier, including across overlapping monitoring regions).
- Recorded position observations.
- Airborne unique aircraft and airborne observations.
- Ground unique aircraft and unknown-status unique aircraft.

Defaults are 24 hours and 3,600-second buckets; accepted ranges are 1–168 hours, 300–86,400 seconds, and 10–2,000 points. Empty buckets mean the installation has no stored collection coverage for that interval, not zero traffic. The chart labels gaps explicitly and shows collection interval, monitored regions, and the last successful aircraft collection separately. These are receiver observations, not passenger volumes, official airport operations, or arrival/departure counts.

## Experimental observed-track inference

`GET /api/skyline/airports/{icao}/runway-inference` analyses only **confirmed stored fixes not reported on the ground** within a 3 NM default radius and a 6-hour default window (radius 1–10 NM, hours 1–24). Ground status may be unknown; those fixes are counted as uncertain ground status rather than treated as verified airborne. It never uses client estimates or interpolated paths.

The methodology (`runway-inference/1`) scores candidate runway ends using:

- Geodesic distance from the runway centreline corridor (800 m maximum).
- Distance from the runway thresholds (4,000 m maximum).
- Ground-track alignment with the published true heading (35° maximum).
- Height above the surveyed airport elevation (2,500 m maximum; barometric values are treated as approximate).
- Ground status, speed, observation sequence, timestamps, gaps, and geographic continuity. A per-aircraft continuity check rejects a later fix when the implied movement is faster than 400 m/s or a 300 m+ altitude change contradicts the reported vertical-rate sign.

Sequences must have multiple observations from more than one aircraft. Nearby airports, overflight-like tracks, closed runways, missing altitude or track, sparse cadence, and contradictory evidence reduce or reject evidence. Wind direction is never used as runway-use evidence. Parallel or intersecting runways can produce ambiguity; the API lists plausible candidates and does not choose one arbitrarily.

Qualitative labels come from documented minimums:

| Label | Minimum pattern |
| --- | --- |
| Insufficient | <3 supporting observations, <2 aircraft, a gap over 1,800 s, or <8 supporting points |
| Low | ≥8 points and ≥180 s coverage with gaps ≤1,800 s |
| Moderate | ≥18 points, ≥6 observations, ≥3 aircraft, ≥1,200 s coverage, gaps ≤900 s, median alignment ≤20°, median cross-track ≤500 m |
| Strong | ≥36 points, ≥12 observations, ≥4 aircraft, ≥2,400 s coverage, gaps ≤700 s, median alignment ≤15°, median cross-track ≤300 m |

These are qualitative evidence labels, not calibrated probabilities. With the default ten-minute provider cadence, directional arrival/departure inference is normally disabled; the response includes the cadence reason and an insufficient-evidence result is a valid outcome.

The interface labels all results **“Experimental observed-track inference — not official runway status”**, separates them from published reference data, shows candidate ambiguity and conflicting-evidence counts, and exposes the methodology. Published runway closure, lighting, and geometry remain reference data, not live airport status.
