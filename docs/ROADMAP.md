# Roadmap

## Phase 1 foundation

Establish the local map console, API, spatial database, schema migrations, scheduler, container builds, and automated checks. See [progress](PROGRESS.md) for the latest verification.

## Geospatial workspace

Build the responsive Overview around an interactive basemap and the layer, command, and inspection workflows. Add future-module routes and an opt-in demo. The first real ingestion connector is a separate milestone.

## ATLAS earthquake intelligence

Collect and retain USGS earthquake snapshots through the worker, expose read and freshness endpoints, and display real observations in ATLAS and Overview. Use this collector as the starting point for subsequent reviewed data sources.

## Future modules

| Module | Intended capability |
| --- | --- |
| SKYLINE | Aviation observations and map tracks |
| ATLAS | Earthquakes and natural events |
| STORM | Weather observations and advisories |
| SIGNAL | News and public information |
| QUANT | Financial and economic data |
| SENTINEL | Personal infrastructure telemetry |
| ARCHIVE | Historical playback and research |
| WATCHTOWER | Custom alerts and notifications |

Select and review the first external data source before implementation. Establish data ownership, request limits, reproducible fixtures, and an idempotent ingest path before enabling a feed. Plan retention, operator authentication, and access controls as the application starts handling additional data or users.
