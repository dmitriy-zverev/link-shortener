# Single-box deployment

One $10-class VPS (4 vCPU / 8 GB / 80 GB) running PostgreSQL, uvicorn and
nginx. See `docs/adr/0004-capacity-envelope.md` for why 800 Clicks/s is the
ceiling and `docs/adr/0003-no-redis-in-process-cache.md` for why there is no
Redis.

## Layout on the VPS

| Path | What |
| --- | --- |
| `/opt/link-shortener` | the repo's `link_shortener/` contents (manage.py lives here) |
| `/opt/link-shortener/.venv` | virtualenv built from `requirements.txt` |
| `/etc/link-shortener/env` | `EnvironmentFile` read by systemd, mode 0600 |
| `/etc/systemd/system/link-shortener.service` | `deploy/link-shortener.service` |
| `/etc/postgresql/16/main/conf.d/link-shortener.conf` | `deploy/postgresql.conf` |
| `/etc/nginx/sites-available/link-shortener` | `deploy/nginx.conf`, with `server app:8000;` changed to `server 127.0.0.1:8000;` |
| `/etc/letsencrypt/live/<domain>/` | certbot's `fullchain.pem` and `privkey.pem` |

`/etc/link-shortener/env`:

```sh
DJANGO_SETTINGS_MODULE=link_shortener.settings
SECRET_KEY=<generated>
POSTGRES_DB=link_shortener
POSTGRES_USER=link_shortener
POSTGRES_PASSWORD=<generated>
DB_HOST=127.0.0.1
DB_PORT=5432
```

## Reproduce

```sh
# 1. PostgreSQL, tuned, starts on boot
apt install postgresql
cp deploy/postgresql.conf /etc/postgresql/16/main/conf.d/link-shortener.conf
systemctl enable --now postgresql

# 2. App
useradd --system --home /opt/link-shortener link-shortener
install -d -o link-shortener -g link-shortener /opt/link-shortener
cp -r link_shortener/. /opt/link-shortener/
python3.12 -m venv /opt/link-shortener/.venv
/opt/link-shortener/.venv/bin/pip install -r requirements.txt
sudo -u link-shortener /opt/link-shortener/.venv/bin/python \
    /opt/link-shortener/manage.py migrate --noinput

install -m 0600 /dev/null /etc/link-shortener/env   # fill in as above
cp deploy/link-shortener.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now link-shortener

# 3. nginx + TLS
apt install nginx certbot python3-certbot-nginx
cp deploy/nginx.conf /etc/nginx/sites-available/link-shortener
# point the upstream at 127.0.0.1:8000 and ssl_certificate* at
# /etc/letsencrypt/live/<domain>/{fullchain,privkey}.pem
ln -s /etc/nginx/sites-available/link-shortener /etc/nginx/sites-enabled/
certbot --nginx -d <domain>
nginx -t && systemctl reload nginx
```

certbot writes and renews `/etc/letsencrypt/live/<domain>/fullchain.pem` and
`privkey.pem`; its renewal hook reloads nginx, so no manual step is needed
after the first issuance.

## Checks

```sh
curl -fsS https://<domain>/health/     # 200 and empty body
systemctl status link-shortener
```

## Load test

Locally, `docker compose up -d --build` then `./scripts/loadtest.sh`. The
script runs for 60 s by default and reports throughput, p50/p95/p99, the
slowest request, container CPU and the Click Count delta.

The acceptance run is five minutes against the VPS:

```sh
DURATION=300 CONCURRENCY=64 BASE_URL=https://<domain> ./scripts/loadtest.sh
```

It must be run on a machine that is not the VPS itself, otherwise `ab`
competes with the service for CPU.
