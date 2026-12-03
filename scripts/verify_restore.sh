#!/usr/bin/env bash
# Re-verify a restored link-shortener database in one command.
#
#   scripts/verify_restore.sh <database> [expected_rows] [expected_click_sum] \
#       [expected_deleted_rows]
#
# Connection settings follow the app: DB_HOST, DB_PORT, POSTGRES_USER and
# PGPASSWORD (or a working ~/.pgpass).
#
# Optional, for specific known Short Codes:
#   CHECK_CODE=Kx7Pq CHECK_CLICK_COUNT=4321 \
#   CHECK_DELETED_CODE=c000500 \
#   scripts/verify_restore.sh ...
#
# Expected numbers normally come from the source database before the loss:
#   psql -d link_shortener -c \
#     'SELECT count(*), sum(click_count), count(*) FILTER (WHERE deleted_at IS NOT NULL) FROM core_link;'
#
# Exit status is 0 only when every invariant and every supplied expectation
# matches.
set -euo pipefail

usage() {
    echo "usage: $0 <database> [expected_rows] [expected_click_sum] [expected_deleted_rows]" >&2
    exit 2
}

database="${1:-}"
[[ -n "$database" ]] || usage
expected_rows="${2:-}"
expected_sum="${3:-}"
expected_deleted="${4:-}"

PSQL="${PSQL:-psql}"
export PGHOST="${DB_HOST:-127.0.0.1}"
export PGPORT="${DB_PORT:-5432}"
export PGUSER="${POSTGRES_USER:-link_shortener}"
if [[ -n "${POSTGRES_PASSWORD:-}" ]]; then
    export PGPASSWORD="$POSTGRES_PASSWORD"
fi

query() {
    "$PSQL" -X -A -t -v ON_ERROR_STOP=1 -d "$database" -c "$1" | tr -d '\r'
}

failures=0
fail() {
    printf 'FAIL: %s\n' "$*" >&2
    failures=$((failures + 1))
}
pass() {
    printf 'ok:   %s\n' "$*"
}

rows=$(query 'SELECT count(*) FROM core_link;')
click_sum=$(query 'SELECT coalesce(sum(click_count), 0) FROM core_link;')
deleted=$(query 'SELECT count(*) FROM core_link WHERE deleted_at IS NOT NULL;')
null_owner=$(query 'SELECT count(*) FROM core_link WHERE owner_id IS NULL;')
distinct_codes=$(query 'SELECT count(DISTINCT short_code) FROM core_link;')
bad_codes=$(query "SELECT count(*) FROM core_link
                   WHERE short_code !~ '^[A-Za-z0-9_-]{1,11}\$';")

echo "database:        $database"
echo "rows:            $rows"
echo "click_count sum: $click_sum"
echo "deleted rows:    $deleted"
echo "null owners:     $null_owner"

(( bad_codes == 0 )) ||
    fail "$bad_codes short_code values are outside [A-Za-z0-9_-]{1,11}"
(( distinct_codes == rows )) ||
    fail "$rows rows but only $distinct_codes distinct short_code values"

if [[ -n "$expected_rows" ]]; then
    (( rows == expected_rows )) ||
        fail "row count $rows does not match expected $expected_rows"
fi

if [[ -n "$expected_sum" ]]; then
    (( click_sum == expected_sum )) ||
        fail "click_count sum $click_sum does not match expected $expected_sum"
fi

if [[ -n "$expected_deleted" ]]; then
    (( deleted == expected_deleted )) ||
        fail "deleted row count $deleted does not match expected $expected_deleted"
fi

if [[ -n "${CHECK_CODE:-}" ]]; then
    code_click_count=$(printf '%s\n' \
        "SELECT click_count FROM core_link WHERE short_code = :'code';" |
        "$PSQL" -X -A -t -v ON_ERROR_STOP=1 -v code="$CHECK_CODE" \
            -d "$database" -f - | tr -d '\r')
    if [[ -z "$code_click_count" ]]; then
        fail "Short Code $CHECK_CODE is missing from the restored database"
    elif [[ -n "${CHECK_CLICK_COUNT:-}" &&
            "$code_click_count" != "$CHECK_CLICK_COUNT" ]]; then
        fail "Short Code $CHECK_CODE has click_count $code_click_count, expected $CHECK_CLICK_COUNT"
    else
        pass "Short Code $CHECK_CODE has click_count $code_click_count"
    fi
fi

if [[ -n "${CHECK_DELETED_CODE:-}" ]]; then
    deleted_at=$(printf '%s\n' \
        "SELECT deleted_at FROM core_link WHERE short_code = :'code';" |
        "$PSQL" -X -A -t -v ON_ERROR_STOP=1 -v code="$CHECK_DELETED_CODE" \
            -d "$database" -f - | tr -d '\r')
    if [[ -z "$deleted_at" ]]; then
        fail "Short Code $CHECK_DELETED_CODE was not deleted in the restored database"
    else
        pass "Short Code $CHECK_DELETED_CODE kept deleted_at $deleted_at"
    fi
fi

if (( failures > 0 )); then
    echo "verification FAILED: $failures check(s)" >&2
    exit 1
fi

echo "verification passed"
