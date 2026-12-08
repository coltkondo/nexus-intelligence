# Airport reference data

NEXUS stores a small, versioned OurAirports extract for the configured airports. The browser never downloads reference data from the provider. The worker imports the bundle on its first aviation-weather poll if the reference tables are empty, and operators can refresh explicitly.

## Source and terms

- Airport and runway CSVs: [OurAirports data](https://ourairports.com/data/)
- Field definitions: [OurAirports data dictionary](https://ourairports.com/help/data-dictionary.html)
- License: public domain. Attribution is retained in the API and interface.

The bundled file is `backend/app/data/airports-2026-12-07.json`:

| Field | Value |
| --- | --- |
| Version | `ourairports-2026-11-26+9cd57b5d5553` |
| Airport CSV SHA-256 | `9cd57b5d5553a332a43d44e69eb2f0c893c64cc8a0d19c8391b912c5d4783f39` |
| Runway CSV SHA-256 | `1978bbf25835dda126fb8e33869b6755514bdb07f7949a209004ba79007dfcf6` |
| Retrieved | `2026-12-07T18:30:51Z` |
| Coverage | KDCA, KIAD, KBWI, KATL; 4 airports and 16 runways |

The version string combines the dataset date and the airport CSV digest prefix. The importer writes both checksums and the retrieval timestamp into `nexus.airport_datasets`.

## Stored fields

`nexus.airports` stores the ICAO key, IATA code, name, municipality, ISO region, country, WGS84 coordinates, elevation in meters, type, scheduled-service flag, published links, and an optional IANA timezone. `nexus.airport_runways` stores one row per published runway with both end identifiers, source runway ID, length and width in meters, surface, lighting, the published closed flag, endpoint coordinates and elevations, true headings, and displaced-threshold distances.

Runway designators are published identifiers. They are not reconstructed by rounding a heading. OurAirports headings are true headings; the interface never substitutes magnetic headings for them. Missing or zero measurements remain null or unavailable and are never invented.

Timezone values are curated for this small airport set because OurAirports does not publish an IANA timezone field. Local time is shown only when a valid zone is stored. Coordinates, elevations, lengths, widths, headings, and displaced thresholds are range-checked before an upsert.

## Import and refresh

The importer is idempotent. Airport rows are keyed by ICAO and runway rows by source runway ID; existing internal runway IDs are preserved. A failed download does not replace or delete stored reference records. Duplicate source rows are rejected.

```bash
# Validate the bundled file without writing
docker compose exec -T worker python -m app.aviation.reference --dry-run

# Install or refresh the bundled reference records
docker compose exec -T worker python -m app.aviation.reference

# Refresh from OurAirports (explicit operator action; requires outbound HTTPS)
docker compose exec -T worker python -m app.aviation.reference --download

# Import previously downloaded CSVs
docker compose exec -T worker python -m app.aviation.reference \
  --airports-file /tmp/airports.csv --runways-file /tmp/runways.csv
```

The refresh command uses the configured `NEXUS_AIRPORTS` list. Startup does not require an OurAirports download and does not ingest the worldwide dataset. Adding an airport to `NEXUS_AIRPORTS` requires a reference refresh that includes that ICAO; otherwise the API reports the missing reference record and does not invent weather or geometry for it.

Reference data is historical publication data, not live airport status. Runway closures and lighting reflect the retrieved dataset and may be out of date.
