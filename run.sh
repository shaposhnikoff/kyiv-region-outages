#!/bin/sh
set -eu

cd "$(dirname "$0")"
set -- --env-file local/.env
if [ -n "${GITHUB_TOKEN:-}" ]; then
    set -- "$@" --env GITHUB_TOKEN
elif ! grep -Eq '^GITHUB_TOKEN=[^[:space:]]' local/.env; then
    echo "Set GITHUB_TOKEN in local/.env or export it before running run.sh." >&2
    exit 1
fi

docker build -f local/Dockerfile -t kyiv-region-outages .
exec docker run --rm "$@" kyiv-region-outages
