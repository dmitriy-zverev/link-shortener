#!/usr/bin/env bash
# Drive Redirects through nginx with ab and report throughput and latency.
#
#   ./scripts/loadtest.sh              # 60 s, 32 concurrent, 10 codes
#   DURATION=300 ./scripts/loadtest.sh # the 5-minute VPS acceptance run
#
# Seeding and count reads go through `docker compose exec`, so the stack must
# already be up: docker compose up -d --build
set -eu

cd "$(dirname "$0")/.."

BASE_URL="${BASE_URL:-https://localhost:8443}"
DURATION="${DURATION:-60}"
CONCURRENCY="${CONCURRENCY:-8}"
CODES=(loadtest01 loadtest02 loadtest03 loadtest04 loadtest05
       loadtest06 loadtest07 loadtest08 loadtest09 loadtest10)

RESULTS_DIR="${RESULTS_DIR:-$PWD/.loadtest}"
mkdir -p "$RESULTS_DIR"
AB_OUT="$RESULTS_DIR/ab.txt"
CPU_OUT="$RESULTS_DIR/cpu.txt"
DONE_FILE="$RESULTS_DIR/sampler.done"
: > "$AB_OUT"
: > "$CPU_OUT"
rm -f "$DONE_FILE"

compose() {
    docker compose "$@"
}

# --- seed -------------------------------------------------------------------
echo "seeding ${#CODES[@]} Short Codes..."
compose exec -T app python manage.py shell -c "
from core.models import Link
codes = '''${CODES[*]}'''.split()
for code in codes:
    Link.objects.get_or_create(
        short_code=code,
        defaults={'url': 'https://example.com/' + code},
    )
print('seeded', Link.objects.filter(short_code__in=codes).count())
"

click_total() {
    compose exec -T app python manage.py shell -c "
from django.db.models import Sum
from core.models import Link
codes = '''${CODES[*]}'''.split()
print(Link.objects.filter(short_code__in=codes)
      .aggregate(total=Sum('click_count'))['total'] or 0)
" | tr -d '\r' | tail -n 1
}

before=$(click_total)
echo "click_count before: $before"

# --- CPU sampler ------------------------------------------------------------
containers=()
while IFS= read -r name; do
    [ -n "$name" ] && containers+=("$name")
done < <(compose ps --format '{{.Name}}')
(
    while [ ! -f "$DONE_FILE" ]; do
        if [ "${#containers[@]}" -gt 0 ]; then
            docker stats --no-stream \
                --format '{{.Name}}\t{{.CPUPerc}}' \
                "${containers[@]}" >> "$CPU_OUT" 2>/dev/null || true
        fi
        sleep 5
    done
) &
sampler=$!

# --- load -------------------------------------------------------------------
per_run=$(( DURATION / ${#CODES[@]} ))
[ "$per_run" -ge 1 ] || per_run=1

started=$SECONDS
for code in "${CODES[@]}"; do
    echo "ab -k -t ${per_run}s -c ${CONCURRENCY} $BASE_URL/$code"
    ab -k -q -t "$per_run" -c "$CONCURRENCY" "$BASE_URL/$code" >> "$AB_OUT"
done
elapsed=$(( SECONDS - started ))
[ "$elapsed" -ge 1 ] || elapsed=1

touch "$DONE_FILE"
wait "$sampler" 2>/dev/null || true

# Give every worker's click buffer time to flush (interval is 1 s).
sleep 3
after=$(click_total)

# --- report -----------------------------------------------------------------
echo
echo "==================== throughput ===================="
awk -v elapsed="$elapsed" '
    /^Complete requests:/   { complete += $3 }
    /^Failed requests:/     { failed += $3 }
    /^Non-2xx responses:/   { non2xx += $3 }
    END {
        printf "complete requests: %d\n", complete
        printf "failed requests:   %d\n", failed
        # ab counts a 302 Redirect as non-2xx. That is the expected
        # response here, so this line is informational, not a failure.
        printf "3xx (302 Redirects, expected): %d\n", non2xx
        printf "wall time:         %d s\n", elapsed
        printf "achieved:          %.1f req/s (target 800)\n", complete / elapsed
    }
' "$AB_OUT"

echo
echo "==================== latency (worst run) ===================="
awk '
    /^ *[0-9]+%/ {
        percent = $1; sub("%", "", percent); value = $2
        if (value > p[percent]) p[percent] = value
    }
    END {
        printf "p50:  %d ms\n", p[50]
        printf "p95:  %d ms\n", p[95]
        printf "p99:  %d ms\n", p[99]
        printf "max:  %d ms (slowest request)\n", p[100]
    }
' "$AB_OUT"

echo
echo "==================== container CPU ===================="
ncpu=$(docker info --format '{{.NCPU}}' 2>/dev/null || echo 1)
awk -F'\t' -v ncpu="$ncpu" '
    NF == 2 {
        gsub("%", "", $2)
        n[$1]++; sum[$1] += $2
        if ($2 > max[$1]) max[$1] = $2
    }
    END {
        for (name in n) {
            printf "%-32s mean %6.1f%%  max %6.1f%%  (of %d cores: mean %.1f%%)\n",
                name, sum[name] / n[name], max[name], ncpu,
                (sum[name] / n[name]) / ncpu
        }
    }
' "$CPU_OUT"

echo
echo "==================== click counts ===================="
echo "before: $before"
echo "after:  $after"
echo "delta:  $(( after - before ))"
echo
echo "raw ab output: $AB_OUT"
echo "raw cpu samples: $CPU_OUT"
