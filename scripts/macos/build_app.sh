#!/usr/bin/env bash
# Use the active Deimos Python environment (nix develop or .venv-macos).
set -euo pipefail
exec "${PYO3_PYTHON:-python3}" "$(dirname "$0")/build_app.py" "$@"
