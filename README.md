<div align="center">

# Link Shortener

**Counted short links on a single small VPS.**

[![CI](https://github.com/dmitriy-zverev/link-shortener/actions/workflows/ci.yml/badge.svg)](https://github.com/dmitriy-zverev/link-shortener/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![Django](https://img.shields.io/badge/django-5.2-092E20.svg)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/postgresql-16-336791.svg)](https://www.postgresql.org/)

</div>

---

A marketing team publishes `sho.rt/x7Kp2`. A visitor clicks it, gets a `302`
to the campaign URL, and the Click is counted. There is no per-visitor
tracking and no per-Click row: each Link carries one aggregate Click Count.

The service is built to run on one $10-class VPS (4 vCPU / 8 GB / 80 GB),
which sets the design: a lean row, an in-process cache, and buffered writes.
Every number in [Capacity](#capacity-and-performance) was measured, not
estimated.

## Features

- **Counted Redirects** — `GET /<code>` answers `302` with
  `Cache-Control: private, no-store`, so no browser or proxy skips the count.
- **Aggregate counts only** — one `click_count` per Link, so a Click costs no
  row insert and no personal data is stored.
- **Retire, don't delete** — a retired Link answers `410 Gone` and keeps its
  Click Count; a code that never existed answers `404`.
- **Web UI and REST API** — sign in, create and retire Links at `/ui/`; drive
  the same operations from `/api/links/`.
- **Survives the box dying** — nightly dump that must reach object storage
  before it is kept, plus a rehearsed restore runbook.

## Architecture

```mermaid
flowchart LR
    B[Browser] -->|GET /x7Kp2| N[nginx]
    N --> A[uvicorn · Django ASGI]
    A -->|hit, 60 s| C[(per-worker cache)]
    A -->|miss| P[(PostgreSQL)]
    A -.->|Click buffered in memory,<br/>flushed once a second| P
    A -->|302| B
```

Three decisions explain most of the code:

| Decision | Why | Record |
| --- | --- | --- |
| `302`, never `301` | A `301` lets the browser skip the service and lose the Click permanently | [ADR 0001](docs/adr/0001-302-never-301.md) |
| Sequential base62 codes | Allocation never reads before it writes, so it cannot collide | [ADR 0002](docs/adr/0002-five-char-sequential-base62-codes.md) |
| In-process cache, no Redis | Redis on the same box buys no durability | [ADR 0003](docs/adr/0003-no-redis-in-process-cache.md) |
| 164,000 Links/day | The brief's 90M/day is 82 TB of Links alone | [ADR 0004](docs/adr/0004-capacity-envelope.md) |

## Quick start

**Prerequisites:** Python 3.12+ and PostgreSQL 14+.

```bash
git clone https://github.com/dmitriy-zverev/link-shortener.git
cd link-shortener
./scripts/test.sh
```

`scripts/test.sh` creates `.venv`, installs dependencies, boots a throwaway
PostgreSQL cluster on port 55470, runs the suite, and tears the cluster down.
It needs no prior configuration.

For a development server:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt

pg_ctl -D .pgdata -o "-p 55470 -k /tmp" -l .pgdata/log start

cd link_shortener
export POSTGRES_DB=postgres POSTGRES_USER=postgres \
       DB_HOST=127.0.0.1 DB_PORT=55470
../.venv/bin/python manage.py migrate
../.venv/bin/python manage.py runserver
```

| Surface | URL |
| --- | --- |
| Web UI | <http://127.0.0.1:8000/ui/> |
| API | <http://127.0.0.1:8000/api/links/> |
| Redirect | <http://127.0.0.1:8000/10000> |
| Health | <http://127.0.0.1:8000/health/> |

Or run the whole stack in containers: `docker compose up -d --build`, then
<http://localhost:8080>.

## API

Authentication is token based:

```bash
curl -sX POST http://localhost:8000/auth/token/login/ \
  -H 'Content-Type: application/json' \
  -d '{"email": "you@example.com", "password": "…"}'
# {"auth_token": "…"}
```

Send it back as `Authorization: Token <auth_token>`.

| Request | Result |
| --- | --- |
| `POST /api/links/` `{"url": "https://…"}` | Create a Link owned by the caller |
| `GET /api/links/` | The caller's active Links, with `click_count` |
| `GET /api/links/<code>/` | One Link |
| `PATCH /api/links/<code>/` | Change the destination |
| `DELETE /api/links/<code>/` | Retire it: `410` afterwards, count kept |
| `GET /<code>` | Redirect (no authentication) |
| `GET /health/` | `200` while the app and database answer |

Only `http` and `https` destinations are accepted. The Postman collection in
[`data/`](data/Link%20Shortener.postman_collection.json) covers the whole flow,
including registration and tokens.

## Capacity and performance

| Metric | Measured | Target |
| --- | --- | --- |
| Throughput | 1,684 req/s | 800 req/s |
| Latency p50 / p99 | 5 ms / 9 ms | ≤ 20 ms |
| App CPU at that rate | 32.9% of 10 cores | ≤ 80% |
| Row size (100k rows) | 202.5 B | ~200 B |
| Restore | 1,000,001 rows in 1.84 s | verified identical |
| Tests | 79 passing | — |

The load figure is a 60-second run on a development machine; reproduce it with
`DURATION=300 ./scripts/loadtest.sh` against the deployment. The capacity
envelope — 164,000 new Links/day, ~3.3M Clicks/day, 800 Clicks/s ceiling — is
in [ADR 0004](docs/adr/0004-capacity-envelope.md).

## Project structure

```
link_shortener/
├── link_shortener/     settings, URL order, ASGI entry point
├── core/               Link model, Redirect, counting, cache, codes, disk guard, UI
│   ├── tests/          one module per seam
│   └── migrations/     lean schema; per-Click rows folded and dropped
└── users/              custom User model and djoser wiring

deploy/                 systemd units, nginx, Postgres tuning, backup timer
scripts/                test.sh, loadtest.sh, backup.sh, verify_restore.sh
docs/adr/               why the design is what it is
```

## Deployment

`deploy/README.md` is the install: uvicorn behind nginx, tuned PostgreSQL, and
systemd units. `deploy/RESTORE.md` is the recovery runbook, rehearsed at
1,000,001 rows in 1.84 s.

Backups leave the box nightly; a local dump is kept only after the upload
succeeds. A lost disk therefore costs at most one day of Links and Click
Counts.

## Documentation

| Document | Contents |
| --- | --- |
| [GLOSSARY.md](GLOSSARY.md) | Link, Short Code, Short Link, Redirect, Click, Lookup, Click Count |
| [docs/adr/](docs/adr/) | The four decisions that shape the service |
| [docs/agents/architecture.md](docs/agents/architecture.md) | The file behind each seam, and the constraints not to break |
| [deploy/README.md](deploy/README.md) | Production install on one VPS |

## Development

```bash
./scripts/test.sh     # 79 tests against a throwaway PostgreSQL
ruff check .          # the same lint CI runs
```

Both run in [CI](.github/workflows/ci.yml) on every pull request: PostgreSQL 16,
the full suite, and lint.
