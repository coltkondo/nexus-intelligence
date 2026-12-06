# Roadmap

## Phase 1 foundation

Establish the local map console, API, spatial database, schema migrations, scheduler, container builds, and automated checks. See [progress](PROGRESS.md) for the latest verification.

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
