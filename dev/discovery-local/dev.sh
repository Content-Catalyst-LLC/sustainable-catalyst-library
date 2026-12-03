#!/usr/bin/env bash
# SC-DISCOVERY-01 local stack helper (bash; zsh does not word-split variables).
#   ./dev.sh up | down | wp <args> | backend | ingest | eval
# SC_SEED_DIR (default ~/sc-discovery-01/seed) must contain raw/{posts,categories,tags}.json
# produced by seed/fetch_public.py from PUBLIC WordPress REST data.
set -euo pipefail
cd "$(dirname "$0")"
export SC_SEED_DIR="${SC_SEED_DIR:-$HOME/sc-discovery-01/seed}"
[ -f .env.local ] || { printf 'SC_LIBRARY_BACKEND_API_KEY=%s\nSC_RELATED=0\nSC_RELATED_FIELDS=\n' "$(openssl rand -hex 24)" > .env.local; chmod 600 .env.local; }
wp() { docker compose --profile tools run --rm -T wpcli "$@"; }
case "${1:-}" in
  up) docker compose up -d library-db wp-db wordpress ;;
  down) docker compose down ;;
  wp) shift; wp "$@" ;;
  install)
    wp core is-installed 2>/dev/null || wp core install --url=http://localhost:18480 --title="SC Local" \
      --admin_user=localadmin --admin_password="$(openssl rand -hex 12)" --admin_email=admin@example.test --skip-email
    wp rewrite structure '/%postname%/' --hard
    wp plugin activate sustainable-catalyst-library ;;
  seed) wp eval-file /scripts/seed.php ;;
  configure)  # point the plugin at the backend running natively on the Mac (port 18487)
    key=$(sed -n 's/^SC_LIBRARY_BACKEND_API_KEY=//p' .env.local)
    wp option update sc_library_backend_url http://host.docker.internal:18487
    wp option update sc_library_backend_api_key "$key" >/dev/null && echo "backend key set (local only)" ;;
  ingest) wp eval 'print_r(array_intersect_key(SC_Library_Python_Backend::run_bulk_sync(get_posts(["post_type"=>"post","post_status"=>"publish","posts_per_page"=>-1,"fields"=>"ids"]),"full"), array_flip(["records","completed","changed","unchanged","failed","requests"])));' ;;
  *) sed -n 2,6p "$0"; exit 2 ;;
esac
