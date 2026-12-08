#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec "${NEXUS_PYTHON_BIN:-python3}" "$HERE/release_tool.py" prune-backups "$@"
