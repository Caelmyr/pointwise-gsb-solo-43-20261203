#!/usr/bin/env bash
# Re-verify all collar film returns (or one package) with the work-card protocol.
# Usage:
#   ./reverify_returns.sh [returns_root]          # default: /workspace/work/extracted/returns
#   ./reverify_returns.sh --package <dir>          # single package (new replacement part)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PYTHON:-python3}"
OUT="/workspace/work/out"

if [ "${1:-}" = "--package" ]; then
  PKG="$2"
  "$PY" "$HERE/analyze_films.py" --package "$PKG" --out "$OUT/film_verdicts-single.json"
else
  ROOT="${1:-/workspace/work/extracted/returns}"
  "$PY" "$HERE/analyze_films.py" "$ROOT" --out "$OUT/film_verdicts.json"
  "$PY" "$HERE/make_film_artifacts.py"
fi
