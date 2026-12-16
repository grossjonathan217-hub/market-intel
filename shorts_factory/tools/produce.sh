#!/usr/bin/env bash
# One command: validate -> render (3D) -> automatic QC.  Prints only a short summary.
#   tools/produce.sh stories/06_my_story.json [more.json ...]
set -e
cd "$(dirname "$0")/.."
python3 tools/validate_story.py "$@"
log=output/produce.log; mkdir -p output; : > "$log"
for s in "$@"; do
  python3 make_short.py "$s" --workers 4 >>"$log" 2>&1 || { echo "RENDER FAILED: $s (see $log)"; tail -5 "$log"; exit 1; }
done
python3 tools/qc.py $(for s in "$@"; do echo "output/$(basename "${s%.json}").mp4"; done)
