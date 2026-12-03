# Restore a lost database

A disk failure costs at most one day of Links and Click Counts, because
`scripts/backup.sh` dumps nightly at 03:17 UTC and only keeps a local copy once
the dump has reached object storage.

This has been rehearsed: **1,000,001 Links restored in 1.84 s** on the dev
machine (see *Rehearsal* at the bottom). The numbers were measured, not
estimated.

## What exists

| Path | What |
| --- | --- |
| `/var/backups/link-shortener/` | local dumps, `link-shortener-<UTC timestamp>.dump` |
| `/etc/link-shortener/rclone.conf` | object-storage credentials, mode 0600 |
| `/etc/link-shortener/env` | `RCLONE_REMOTE`, `POSTGRES_*`, `PGPASSWORD` |
| `/opt/link-shortener/scripts/backup.sh` | takes a dump and uploads it |
| `/opt/link-shortener/scripts/verify_restore.sh` | checks a restored database |
| `link-shortener-backup.timer` | runs the backup nightly |

Dumps are PostgreSQL custom-format archives, written with `--no-owner
--no-privileges` so they restore into any role.

## Before the loss

Record the source-of-truth numbers while the service is healthy:

```bash
psql -U link_shortener -d link_shortener -c \
  "SELECT count(*), sum(click_count),
          count(*) FILTER (WHERE deleted_at IS NOT NULL)
   FROM core_link;"
```

Write them down somewhere off the box. They are the only way to prove a
restore is complete rather than merely successful.

## Restore

### 1. Get a dump

```bash
rclone --config /etc/link-shortener/rclone.conf \
  lsjson s3:link-shortener-backups --files-only
```

```bash
rclone --config /etc/link-shortener/rclone.conf \
  copyto s3:link-shortener-backups/link-shortener-20261203T031700Z.dump \
         /var/backups/link-shortener/link-shortener-20261203T031700Z.dump
```

If the box itself is gone, run the same command on the new host after
installing `rclone` and copying `rclone.conf` across.

### 2. Create a scratch database

Restore beside the live one first. Never restore over a database you have not
looked at.

```bash
sudo -u postgres createdb link_shortener_restore
```

### 3. Read the archive before trusting it

```bash
pg_restore --list /var/backups/link-shortener/link-shortener-20261203T031700Z.dump | head
```

An archive that lists nothing is not a backup.

### 4. Restore

```bash
sudo -u postgres pg_restore \
  --dbname link_shortener_restore \
  --no-owner --no-privileges --exit-on-error \
  /var/backups/link-shortener/link-shortener-20261203T031700Z.dump
```

`--exit-on-error` matters: without it `pg_restore` reports success while
leaving tables missing.

### 5. Verify

```bash
cd /opt/link-shortener
sudo -u link-shortener env DB_HOST=127.0.0.1 DB_PORT=5432 \
  POSTGRES_USER=link_shortener PGPASSWORD=… \
  ./scripts/verify_restore.sh link_shortener_restore 1000001 51450504321 2000
```

The three numbers are the row count, the `sum(click_count)` and the deleted
row count recorded before the loss. Add a spot check if you want one:

```bash
CHECK_CODE=Kx7Pq CHECK_CLICK_COUNT=4321 CHECK_DELETED_CODE=c000500 \
  ./scripts/verify_restore.sh link_shortener_restore …
```

The script exits 0 only when the row count, the Click Count total, the Short
Code charset and uniqueness, and every supplied expectation match. It prints
what it checked, so paste the output into the incident notes.

### 6. Cut over

```bash
sudo systemctl stop link-shortener
sudo -u postgres psql -c 'ALTER DATABASE link_shortener RENAME TO link_shortener_old;'
sudo -u postgres psql -c 'ALTER DATABASE link_shortener_restore RENAME TO link_shortener;'
sudo systemctl start link-shortener
curl -fsS https://sho.rt/health/
```

Keep `link_shortener_old` until a full day of Clicks has been counted on the
restored database. Drop it after that, not before.

### 7. Expect this

- **Clicks between the last dump and the failure are gone.** That is the
  documented one-day window; it is not recoverable.
- Short Codes are unaffected: they are allocated from a sequence that lives in
  the dump, and the code space has ~15 years of headroom, so a restore never
  causes a collision with links created after the last backup.
- nginx and the systemd units are not in the dump. Reinstall them from `deploy/`.

## Rehearsal

Performed before this runbook was written, on a throwaway cluster:

| | |
| --- | --- |
| Source rows | 1,000,001 |
| `sum(click_count)` | 51,450,504,321 |
| Deleted rows | 2,000 |
| Dump size | 13.9 MB |
| **Restore duration** | **1.84 s** |

Verified after restore: row count identical, Click Count total identical,
`deleted_at` preserved, Short Codes byte-identical including legacy tokens with
`-` and `_`, and specific Links (`Kx7Pq` → 4321) intact.

Re-run the rehearsal with `scripts/backup.sh` plus
`scripts/verify_restore.sh` against any scratch database. A backup you have
never restored is a file, not a backup.
