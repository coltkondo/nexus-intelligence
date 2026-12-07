# ATLAS earthquake API

All paths are relative to the NEXUS application origin. The API reads the local PostGIS archive. The worker contacts USGS separately. An upstream outage leaves the last stored events available.

| GET path | Response |
| --- | --- |
| `/api/earthquakes` | Exact filtered total and a page of observations ordered by occurrence and ID, newest first |
| `/api/earthquakes/{id}` | One retained observation and selected USGS metadata by internal numeric ID |
| `/api/earthquakes/geojson` | `application/geo+json` FeatureCollection of WGS84 points with a `total` and `truncated` flag |
| `/api/earthquakes/summary` | Exact filtered total, observation span, magnitude distribution, and minimum, mean, and maximum known depth |
| `/api/earthquakes/source` | Collection state, successful and attempted poll timestamps, upstream generation time, failure counts, and retained coverage |
| `/api/openapi.json` | Machine-readable schemas and validations |

## Filters and limits

- `start` is inclusive and `end` is exclusive. Send timestamps with offsets or `Z`. The default window is the 24 hours ending at the request time. Queries may cover up to 90 days, including older archive windows.
- `bbox=west,south,east,north` uses WGS84 degrees. Edges are inclusive. A west longitude greater than east crosses the antimeridian. For example, `bbox=170,40,-170,55` covers both sides of the date line.
- `min_magnitude`, `max_magnitude`, `min_depth`, and `max_depth` are inclusive. Depth is in kilometers. A bound excludes records missing that value.
- `q` searches a case-insensitive literal substring of the title, place, or USGS identifier. It accepts up to 100 characters.
- List `limit` defaults to 50 and permits up to 200. `offset` is bounded at 10,000. GeoJSON `limit` defaults to 2,000 and permits up to 2,000 points. Summary counts cover every match in the window, including matches beyond either response limit.
- Invalid filters yield HTTP `422`. An unknown event ID yields `404`. Storage-level failures yield `503`.

```powershell
Invoke-RestMethod 'http://127.0.0.1:5173/api/earthquakes?min_magnitude=2.5&limit=10'
Invoke-RestMethod 'http://127.0.0.1:5173/api/earthquakes/geojson?bbox=170,40,-170,55'
Invoke-RestMethod 'http://127.0.0.1:5173/api/earthquakes/summary?min_depth=10'
Invoke-RestMethod 'http://127.0.0.1:5173/api/earthquakes/source'
```

The `/source` state is `waiting` before a successful collection, `fresh` when successful collection and reported upstream generation are within three configured intervals, `stale` on collection failure or overdue data, and `paused` when scheduled collection is disabled. `last_success_at` records when data was committed to NEXUS. `feed_generated_at` records the timestamp reported by USGS when supplied. Archive and statistics timestamps describe stored observations and may omit events the rolling source never delivered to this installation.
