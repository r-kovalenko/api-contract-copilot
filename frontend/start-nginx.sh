#!/bin/sh
set -eu

# Fixed allowlist: never substitute an arbitrary environment URL into nginx config.
case "${COPILOT_PROXY_MODE:-compose}" in
  compose) upstream='backend:8000' ;;
  staging) upstream='127.0.0.1:8000' ;;
  *) echo 'COPILOT_PROXY_MODE must be compose or staging' >&2; exit 1 ;;
esac
sed "s|COPILOT_UPSTREAM|$upstream|g" /opt/copilot/server.conf > /tmp/copilot-server.conf
exec nginx -c /opt/copilot/nginx.conf -g 'daemon off;'
