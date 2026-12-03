# Short Links

A browser requests `sho.rt/10000`, gets a `302` to the campaign URL, and the
Click is counted. Counts are aggregate only — there is no record of any
individual Click.

- `GET /<Short Code>` → `302`, `Cache-Control: private, no-store`
- a Short Code that never existed → `404`
- a retired Link → `410`, with its Click Count preserved
- one ~200-byte row per Link, so five years of Links fit on one small VPS

## Run it

Tests, with a throwaway PostgreSQL created and destroyed for you:

```bash
./scripts/test.sh
```

For the dev server, `scripts/test.sh` shows how the project starts a database.
Once one is up:

```bash
cd link_shortener
../.venv/bin/python manage.py runserver
```

- UI: <http://127.0.0.1:8000/ui/>
- API: <http://127.0.0.1:8000/api/links/>
- Redirect: <http://127.0.0.1:8000/10000>

## API

| Request | Result |
| --- | --- |
| `POST /api/links/` `{"url": "https://…"}` | create a Link owned by the caller |
| `GET /api/links/` | the caller's active Links with `click_count` |
| `GET /api/links/<code>/` | one Link |
| `PATCH /api/links/<code>/` | change the destination |
| `DELETE /api/links/<code>/` | retire: answers `410` afterwards, count kept |
| `GET /<code>` | Redirect, no authentication |
| `GET /health/` | `200` while the app and the database answer |

Authentication is a token: `POST /auth/token/login/` with `email` and
`password`, then `Authorization: Token <token>`. The full flow is in
`data/Link Shortener.postman_collection.json`.

## Where things are

| Path | What |
| --- | --- |
| `link_shortener/core/views.py` | Redirect, `/health/`, the Link API |
| `link_shortener/core/counting.py` | in-process Click buffer and its atomic flush |
| `link_shortener/core/caching.py` | per-worker Short Code cache |
| `link_shortener/core/utils.py` | base62 Short Code allocation |
| `link_shortener/core/disk.py` | refuse new Links at the disk ceiling |
| `link_shortener/core/validation.py` | the one rule for what a Link may point at |
| `link_shortener/core/models.py` | the single `Link` row |
| `deploy/` | systemd units, nginx, Postgres tuning, backup timer |
| `scripts/` | `test.sh`, `loadtest.sh`, `backup.sh`, `verify_restore.sh` |

Deeper context, in the order a new contributor needs it:

- `docs/agents/architecture.md` — the file behind each seam, and its tests
- `GLOSSARY.md` — Link, Short Code, Short Link, Redirect, Click, Lookup, Click Count
- `docs/adr/` — why `302` and never `301`, why sequential codes, why no Redis, why 164,000 Links/day
- `deploy/README.md` — install on the VPS; `deploy/RESTORE.md` — recover from disk loss

## Checks

`./scripts/test.sh` runs the suite; `ruff check .` runs the lint that CI also
runs. Both are what `.github/workflows/ci.yml` executes on every pull request.
