#!/bin/sh
# Dump the database to backups/chordbook-<timestamp>.sql.gz and keep the newest KEEP files.
# Run from cron on the server, e.g.:  17 3 * * * /home/ubuntu/chordbook/deploy/backup.sh
set -eu

KEEP="${KEEP:-14}"
cd "$(dirname "$0")/.."
mkdir -p backups
file="backups/chordbook-$(date +%Y%m%d-%H%M%S).sql.gz"

docker compose -f compose.prod.yml --env-file .env.prod exec -T db \
  pg_dump -U chordbook --clean --if-exists chordbook | gzip > "$file.tmp"
mv "$file.tmp" "$file"

# a dump that is only a gzip header means pg_dump failed silently
[ "$(wc -c < "$file")" -gt 200 ] || { echo "backup looks empty: $file" >&2; exit 1; }

ls -1t backups/chordbook-*.sql.gz | tail -n +"$((KEEP + 1))" | xargs -r rm --
echo "ok: $file"
