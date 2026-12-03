#!/usr/bin/env bash
# Run the test suite against a throwaway PostgreSQL, with no prior setup.
#
#   ./scripts/test.sh                  # whole suite
#   ./scripts/test.sh core.tests.test_disk
#
# Override the interpreter with PYTHON=python3.12 and the port with
# TEST_DB_PORT=55470.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-python3.12}"
PORT="${TEST_DB_PORT:-55470}"
PGDATA="$ROOT/.pgdata"
STARTED_CLUSTER=0

if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "error: $PYTHON not found. Django 5.2 needs Python 3.12+." >&2
    echo "       Point PYTHON at a 3.12 interpreter, e.g. PYTHON=python3.12 ./scripts/test.sh" >&2
    exit 1
fi

if [ ! -x .venv/bin/python ]; then
    "$PYTHON" -m venv .venv
fi

if ! .venv/bin/python -c 'import django' >/dev/null 2>&1; then
    .venv/bin/pip install --quiet --upgrade pip
    .venv/bin/pip install --quiet -r requirements.txt
fi

if ! pg_isready -h 127.0.0.1 -p "$PORT" >/dev/null 2>&1; then
    if [ ! -d "$PGDATA" ]; then
        initdb -D "$PGDATA" --username=postgres --auth=trust >/dev/null
    fi
    pg_ctl -D "$PGDATA" -o "-p $PORT -k /tmp" -l "$PGDATA/log" start >/dev/null
    STARTED_CLUSTER=1
fi

cleanup() {
    if [ "$STARTED_CLUSTER" = "1" ]; then
        pg_ctl -D "$PGDATA" stop >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT

cd link_shortener
env POSTGRES_DB=postgres \
    POSTGRES_USER=postgres \
    DB_HOST=127.0.0.1 \
    DB_PORT="$PORT" \
    ../.venv/bin/python manage.py test "$@"
