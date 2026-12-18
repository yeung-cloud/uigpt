#!/bin/sh
set -eu
# Refresh internal service DNS after API replacement. Use only sandbox DNS.
resolver=$(awk '$1=="nameserver" { print $2; exit }' /etc/resolv.conf)
case "$resolver" in
    ''|*[!0-9a-fA-F.:]*) exit 1 ;;
    *:*) resolver="[$resolver]" ;;
esac
sed "s/@RESOLVER@/$resolver/g" /opt/veylo/nginx.conf >/tmp/veylo-nginx.conf
exec /usr/sbin/nginx -c /tmp/veylo-nginx.conf -g 'daemon off;'
