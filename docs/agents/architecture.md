# Where things live

Read this instead of searching. Each row is a seam: the file that owns the
behaviour, and the test file that pinpoints it.

| Seam | Code | Tests |
| --- | --- | --- |
| Redirect, `/health/`, Link API | `core/views.py` | `core/tests/test_redirect.py`, `test_api.py` |
| Click buffer and its flush | `core/counting.py` | `core/tests/test_counting.py` |
| Per-worker Short Code cache | `core/caching.py` | `core/tests/test_cache.py` |
| Short Code allocation and the URL rule | `core/utils.py`, `core/validation.py` | `core/tests/test_codes.py` |
| Disk ceiling (`507`) | `core/disk.py` | `core/tests/test_disk.py` |
| Retire and `410` | `core/views.py` | `core/tests/test_gone.py` |
| Lean schema and the fold migration | `core/models.py`, `core/migrations/` | `core/tests/test_migration.py` |
| Server-rendered UI (sign in, list, create, retire) | `core/ui_views.py`, `core/ui_forms.py`, `core/templates/core/` | `core/tests/test_ui.py` |
| UI styling (Pico, inlined, no build step) | `core/templates/core/base.html`, `core/templates/core/vendor/pico.min.css` | `core/tests/test_ui.py::UiAssetTests` |
| User model and djoser wiring | `users/` | — (no user tests yet) |
| Settings, URL order, ASGI | `link_shortener/` | — |

```
link_shortener/
├── link_shortener/   settings.py, urls.py, asgi.py, wsgi.py
├── core/             Link, Redirect, counting, cache, codes, disk, UI
└── users/            User model, serializers, djoser views
```

## Run the checks

```bash
./scripts/test.sh     # throwaway PostgreSQL, then the suite
ruff check .          # the same lint CI runs
```

## Constraints that are easy to violate

- **`302`, never `301`.** A `301` lets a browser skip the service and lose the
  Click. ADR 0001; this is the one decision that cannot be taken back.
- **One index, on `short_code`, and a ~200-byte row.** The row size is what
  makes five years fit in 80 GB. ADR 0004 before any schema change.
- **The Redirect is async.** It must not touch `request.user`, the session, or
  anything else lazy and synchronous.
- **URL order matters.** `health/` and `ui/` resolve before the root catch-all
  `re_path(r'^(?P<short_code>[A-Za-z0-9_-]{1,11})$')`; anything new goes above
  it, and its prefix belongs in `RESERVED_SHORT_CODES`.
- **No Redis.** The cache is `LocMemCache`, per worker, 60 s TTL, and a miss is
  never cached. ADR 0003.
- **Clicks are buffered, not written per request.** `record_click` touches
  memory; `flush_click_counts` applies the batch once a second.

## Deploying

`deploy/README.md` is the install. `deploy/RESTORE.md` is the restore runbook,
rehearsed at 1,000,001 rows in 1.84 s.
