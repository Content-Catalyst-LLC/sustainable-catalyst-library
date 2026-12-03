#!/usr/bin/env bash
# Render pages from the feature plugin (port 18480) and the baseline plugin (port 18481, same DB)
# and report byte differences. Usage: ./compare.sh <baseline-plugin-dir> <outdir> <path>...
set -euo pipefail
cd "$(dirname "$0")"
base="$1"; out="${2:-}"; shift 2 || true; [ -n "$out" ] && [ "$out" != "--start" ] && mkdir -p "$out"
net=$(docker inspect sc-discovery-local-wordpress-1 --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}')
docker rm -f sc-discovery-baseline >/dev/null 2>&1 || true
args=(); while IFS= read -r line; do args+=("$line"); done < <(docker inspect sc-discovery-local-wordpress-1 --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -E '^(WORDPRESS_|SC_)' | sed '/^$/d')
envflags=(); for a in "${args[@]}"; do envflags+=(-e "$a"); done
docker run -d --name sc-discovery-baseline --network "$net" -p 127.0.0.1:18481:80 "${envflags[@]}" \
  -v sc-discovery-local_wp-html:/var/www/html -v "$base/sustainable-catalyst-library:/var/www/html/wp-content/plugins/sustainable-catalyst-library:ro" \
  wordpress:6.8-php8.3-apache >/dev/null
for i in $(seq 1 30); do curl -s -o /dev/null http://127.0.0.1:18481/ -H 'Host: localhost:18480' && break; sleep 1; done
[ "$out" = "--start" ] && exit 0
rc=0
for p in "$@"; do
  f=$(echo "$p" | tr '/?=&' '____')
  curl -s -H "Host: localhost:18480" "http://127.0.0.1:18480$p" -o "$out/feature$f.html"
  curl -s -H 'Host: localhost:18480' "http://127.0.0.1:18481$p" -o "$out/baseline$f.html"
  if cmp -s "$out/feature$f.html" "$out/baseline$f.html"; then echo "IDENTICAL $p ($(wc -c < "$out/feature$f.html")B)"; else echo "DIFFERENT $p"; rc=1; fi
done
docker rm -f sc-discovery-baseline >/dev/null
exit $rc
