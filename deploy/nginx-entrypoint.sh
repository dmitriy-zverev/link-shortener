#!/bin/sh
# Generate a throwaway self-signed certificate for local verification.
#
# The nginx image runs every executable file in /docker-entrypoint.d before
# starting nginx. On the VPS this file is not used; certbot owns the
# certificate and deploy/nginx.conf points at /etc/letsencrypt/live/....
set -eu

TLS_DIR=/etc/nginx/tls
CERT="$TLS_DIR/server.crt"
KEY="$TLS_DIR/server.key"

if [ -s "$CERT" ] && [ -s "$KEY" ]; then
    exit 0
fi

mkdir -p "$TLS_DIR"
openssl req -x509 -nodes -newkey rsa:2048 -days 30 \
    -subj '/CN=localhost' \
    -keyout "$KEY" \
    -out "$CERT" >/dev/null 2>&1

echo "generated self-signed certificate at $TLS_DIR (local only)"
