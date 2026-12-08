# Aviation weather collection and interpretation

NEXUS reads METAR observations and TAF forecasts from the NOAA Aviation Weather Center (AWC). The worker collects them; browsers read only the local API cache.

## Provider contract

- METAR: `https://aviationweather.gov/api/data/metar`
- TAF: `https://aviationweather.gov/api/data/taf`
- Documentation: [AWC Data API](https://aviationweather.gov/data/api/)
- Attribution: NOAA Aviation Weather Center. AWC data is a U.S. Government work and is not a substitute for an official weather briefing.

Requests batch all configured ICAO identifiers:

```text
/api/data/metar?ids=KDCA,KIAD,KBWI,KATL&format=json&hours=2
/api/data/taf?ids=KDCA,KIAD,KBWI,KATL&format=json
```

The collector sends `NEXUS-Intelligence/0.1 (self-hosted airport intelligence)` as its User-Agent, applies a 15-second default timeout, an 8 MiB response cap, bounded retries with exponential backoff and jitter, `Retry-After` handling, a persisted provider cooldown, and a rolling 24-hour request ledger. The ledger is shared by API and worker processes through PostgreSQL.

The default schedule is one METAR batch every 600 seconds and one TAF batch every 1800 seconds. With four airports, a normal day schedules **144 METAR + 48 TAF = 192 requests**, excluding retries, against a default local budget of 500. The browser does not contact AWC. Scheduling remains in the worker.

| Setting | Default | Range |
| --- | --- | --- |
| `NEXUS_AIRPORTS` | `KDCA,KIAD,KBWI,KATL` | 1–12 four-character identifiers |
| `NEXUS_AVIATION_WEATHER_ENABLED` | `true` | boolean |
| `NEXUS_AVIATION_METAR_INTERVAL_SECONDS` | `600` | 300–86,400 |
| `NEXUS_AVIATION_TAF_INTERVAL_SECONDS` | `1800` | 600–86,400 |
| `NEXUS_AVIATION_METAR_LOOKBACK_HOURS` | `2` | 1–12 |
| `NEXUS_AVIATION_METAR_RETENTION_DAYS` | `30` | 1–90 |
| `NEXUS_AVIATION_TAF_RETENTION_DAYS` | `14` | 1–90 |
| `NEXUS_AVIATION_METAR_RECENT_MINUTES` | `75` | 10–360 |
| `NEXUS_AVIATION_METAR_STALE_MINUTES` | `120` | 15–720 |
| `NEXUS_AVIATION_WEATHER_DAILY_BUDGET` | `500` | 1–2,000 |
| `NEXUS_AVIATION_WEATHER_MIN_REQUEST_SECONDS` | `30` | 1–3,600 |
| `NEXUS_AVIATION_WEATHER_TIMEOUT_SECONDS` | `15` | 3–30 |

## Failure and recovery behavior

A successful HTTP response is not proof that every station reported. The collector inspects the decoded JSON, rejects malformed rows, counts invalid records, and tracks which requested stations were missing. Empty METAR responses, HTTP 204, HTTP 429, timeouts, malformed JSON, and unexpected schemas do not overwrite the last valid observations. An empty TAF response is a valid zero-station result because not every airport publishes a TAF; the previous forecast remains readable. A 429 or `Retry-After` sets a persisted cooldown. After an outage, the next successful poll resumes normally. A METAR correction updates the matching observation row and sets `is_correction`; a SPECI report remains a separate report type. TAF amendments and corrections are keyed by issue time, so a new issuance creates a new stored forecast. Duplicate observations are idempotent, and out-of-order reports cannot replace a newer observation for the same report time.

The most recent valid observation remains readable during an outage. Provider connection state, last attempt, last success, last valid observation, missing stations, cooldown, and the local request ledger are exposed at `/api/skyline/airports/sources`.

## METAR normalization

The raw METAR is retained. Provider-decoded fields are preferred, with conservative local derivation where needed. Stored values include:

- Report type (METAR/SPECI) and correction flag.
- Observation, report, and collection timestamps in UTC.
- Wind direction, speed, gusts, and variable-wind range in knots and m/s.
- Visibility in statute miles and meters, preserving greater-than/less-than qualifiers.
- Temperature and dew point in Celsius and Fahrenheit.
- Altimeter in inHg and hPa, plus sea-level pressure when available.
- Cloud layers with cover, base in feet/meters AGL, and cloud type.
- Cloud-information availability, so a clear-sky report is distinguishable from missing cloud data.
- Ceiling in feet/meters AGL, vertical visibility, and present weather.
- Flight category, its source, and a limitation note when measurements are incomplete.
- Provider metadata and a normalization version.

Missing values remain null. A calm wind is reported as calm, not as a zero-direction wind; variable winds preserve their range; fractional and qualified visibility are not rounded into unqualified values. Cloud bases and ceilings are heights above ground level, never aircraft altitude above mean sea level.

### Ceiling

The ceiling is the lowest reported broken or overcast layer, or the reported vertical visibility when that is lower/applicable. Few and scattered layers are not ceilings. `none_reported` means cloud information was present and no ceiling was reported; `unavailable` means the information needed to decide was not available.

### Flight category

The provider's decoded category is preferred. When derivation is required, NEXUS applies the U.S. conventions:

| Category | Ceiling (ft AGL) | Visibility (statute miles) |
| --- | --- | --- |
| VFR | > 3,000 | > 5 |
| MVFR | 1,000–3,000 | 3–5 |
| IFR | 500–<1,000 | 1–<3 |
| LIFR | < 500 | < 1 |

The most restrictive category supported by available measurements wins. Exact boundaries follow the table (for example, a 3,000-foot ceiling is MVFR and a 3-statute-mile visibility is MVFR). If a required measurement is missing, NEXUS does not assert VFR; it returns a partial/limitation state. The API and interface distinguish provider-reported from locally derived categories and expose a limitation note.

## TAF normalization

The raw TAF, issue time, validity window, amendment/correction/cancellation flags, provider metadata, and collection time are stored. Structured groups are retained separately:

- Initial prevailing conditions.
- `FM` prevailing changes.
- `TEMPO` temporary groups.
- `BECMG` becoming groups.
- `PROB30`/`PROB40` probabilistic groups.

Each group has its own validity window, status (`upcoming`, `active`, `ended`), wind, visibility, clouds, ceiling, weather, and derived category when available. Temporary and probabilistic conditions are overlays and are never flattened into prevailing conditions. No hourly values are interpolated between groups. Forecast validity is evaluated against stored start/end timestamps, including midnight, month, and year boundaries; the status is independent of when the TAF was collected. Not every airport publishes a TAF, and an expired TAF remains visible as expired until replaced.

## Freshness conventions

Four different times are shown separately:

1. Provider connection/collection health.
2. Time since the last local collection attempt or success.
3. Age of the underlying report.
4. Forecast validity and the last browser synchronization.

METAR display freshness defaults to **recent ≤ 75 minutes, aging ≤ 120 minutes, stale beyond 120 minutes**. These are dashboard conventions, not operational aviation validity rules. TAF freshness uses the forecast's actual validity window. Reference data shows its retrieval date and is never presented as live airport status.

All timestamps are stored and compared in UTC. The browser uses server-provided observation ages and timestamps where available; a skewed client clock can still affect purely client-side display intervals, which are labeled accordingly.
