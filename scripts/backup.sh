#!/usr/bin/env bash
# Nightly PostgreSQL dump that must leave the box before it is kept.
#
# Runs as link-shortener-backup.service, installed from
# deploy/link-shortener-backup.service. Configuration comes from the systemd
# EnvironmentFile (/etc/link-shortener/env) or the process environment.
#
# Required:
#   RCLONE_REMOTE       rclone destination directory, e.g. s3:link-shortener-backups
# Optional:
#   BACKUP_DIR          local dump directory, default /var/backups/link-shortener
#   RETENTION_COUNT     local dumps to keep, default 7 (0 disables the count rule)
#   RETENTION_DAYS      delete local dumps older than N days, default 0 (disabled)
#   RCLONE_CONFIG       rclone config file, default rclone's own
#   BACKUP_ENV_FILE     env file to source for manual runs,
#                       default /etc/link-shortener/env
#
# The dump is written to a dot-prefixed partial file, validated, uploaded, and
# only then renamed into place. A failed upload exits non-zero and leaves no
# local dump that could be mistaken for a completed backup.
set -euo pipefail
umask 077

log() {
    printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2
}

die() {
    log "ERROR: $*"
    exit 1
}

# systemd already passes the EnvironmentFile; this makes a manual run behave
# the same way. Values are sourced, never printed.
env_file="${BACKUP_ENV_FILE:-/etc/link-shortener/env}"
if [[ -z "${POSTGRES_DB:-}" && -r "$env_file" ]]; then
    set -a
    # shellcheck disable=SC1090
    . "$env_file"
    set +a
fi

: "${RCLONE_REMOTE:?RCLONE_REMOTE must be set, e.g. s3:link-shortener-backups}"

BACKUP_DIR="${BACKUP_DIR:-/var/backups/link-shortener}"
RETENTION_COUNT="${RETENTION_COUNT:-7}"
RETENTION_DAYS="${RETENTION_DAYS:-0}"
PG_DUMP="${PG_DUMP:-pg_dump}"
PG_RESTORE="${PG_RESTORE:-pg_restore}"
RCLONE="${RCLONE:-rclone}"

# pg_dump and pg_restore read these; no credential is ever logged.
export PGHOST="${DB_HOST:-127.0.0.1}"
export PGPORT="${DB_PORT:-5432}"
export PGDATABASE="${POSTGRES_DB:-link_shortener}"
export PGUSER="${POSTGRES_USER:-link_shortener}"
if [[ -n "${POSTGRES_PASSWORD:-}" ]]; then
    export PGPASSWORD="$POSTGRES_PASSWORD"
fi

mkdir -p "$BACKUP_DIR"

name="link-shortener-$(date -u +%Y%m%dT%H%M%SZ).dump"
partial="$BACKUP_DIR/.$name.partial"
final="$BACKUP_DIR/$name"

cleanup() {
    rm -f -- "$partial"
}
trap cleanup EXIT

log "dumping database $PGDATABASE from $PGHOST:$PGPORT"
"$PG_DUMP" \
    --format=custom \
    --compress=9 \
    --no-owner \
    --no-privileges \
    --file="$partial" \
    "$PGDATABASE"

# A dump that cannot be listed cannot be restored; never upload it.
"$PG_RESTORE" --list "$partial" >/dev/null ||
    die "dump failed validation; refusing to upload"

log "uploading $name to $RCLONE_REMOTE"
if ! "$RCLONE" copyto "$partial" "$RCLONE_REMOTE/$name"; then
    die "upload failed; local dump discarded, no backup was kept"
fi

mv -- "$partial" "$final"
log "kept $final"

# Prune local copies only. Remote copies are managed by the bucket's own
# lifecycle policy; the backup that just left the box is never deleted here.
if (( RETENTION_DAYS > 0 )); then
    find "$BACKUP_DIR" -maxdepth 1 -type f -name 'link-shortener-*.dump' \
        -mtime +"$RETENTION_DAYS" -print -delete |
        while IFS= read -r old; do
            log "pruned local dump older than ${RETENTION_DAYS}d: $old"
        done
fi

if (( RETENTION_COUNT > 0 )); then
    kept=0
    while IFS= read -r old; do
        kept=$((kept + 1))
        if (( kept > RETENTION_COUNT )); then
            rm -f -- "$old"
            log "pruned local dump beyond the newest $RETENTION_COUNT: $old"
        fi
    done < <(find "$BACKUP_DIR" -maxdepth 1 -type f \
        -name 'link-shortener-*.dump' | sort -r)
fi
