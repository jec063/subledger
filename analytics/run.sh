#!/usr/bin/env bash
# Run from the repository root with the trusted local Compose stack already up.
set -euo pipefail
if [[ $# != 4 || ! $4 =~ ^[a-zA-Z0-9_-]+$ ]]; then
  echo "Usage: bash analytics/run.sh ORG_SLUG YYYY-MM-DD CURRENCY NEW_RUN_NAME" >&2
  exit 2
fi
umask 077
mkdir -p analytics/output
# Exchange a single-use code privately. The API manages the session in its
# own transaction. No bearer appears on the command line.
docker compose run --rm --no-deps -T --user "$(id -u):$(id -g)" \
  -e PYTHONPATH=/reports:/srv \
  -v "$PWD/analytics:/reports/analytics:ro" \
  -v "$PWD/analytics/output:/exports:rw" \
  api python -m analytics.local --organization "$1" --reference-date "$2" \
    --quick-currency "$3" --output "/exports/$4"
