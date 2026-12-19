#!/bin/bash
# Run the test files in parallel, each in its own process. Usage: scripts/test.sh [file ...]
cd "$(dirname "$0")/.."; unset PYTHONPATH LD_LIBRARY_PATH; export PYTHONNOUSERSITE=1
[ $# -gt 0 ] || set -- tests/test_*.py
LOGS=$(mktemp -d); declare -A JOBS
for file in "$@"; do
  .venv/bin/python -m pytest -q -p no:cacheprovider "$file" >"$LOGS/$(basename "$file").log" 2>&1 & JOBS[$!]=$file
done
status=0
for pid in "${!JOBS[@]}"; do
  name=${JOBS[$pid]}
  if wait "$pid"; then echo "PASS $name: $(tail -1 "$LOGS/$(basename "$name").log")"
  else status=1; echo "FAIL $name"; tail -40 "$LOGS/$(basename "$name").log"; fi
done
rm -r "$LOGS"; exit $status
