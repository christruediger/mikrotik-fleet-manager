#!/usr/bin/env bash
#
# MikroTik Fleet Manager — Update-Script
#
# Auf der LXC (im Projektordner) ausführen: bash scripts/update.sh
# Holt den neuesten Stand per `git pull`, warnt vor fehlenden .env-Variablen
# (z.B. wenn ein Update neue Secrets/Settings in .env.example hinzugefügt hat)
# und baut/startet den Docker-Compose-Stack neu.

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ ! -d .git ]; then
  echo "FEHLER: Kein Git-Repo hier gefunden. Siehe README.md Abschnitt" >&2
  echo "'Updates einspielen' für das Erstsetup (git clone statt ZIP-Upload)." >&2
  exit 1
fi

echo "-- Hole aktuellen Stand..."
git fetch --quiet
LOCAL=$(git rev-parse HEAD)
REMOTE=$(git rev-parse '@{u}')
if [ "$LOCAL" = "$REMOTE" ]; then
  echo "Bereits auf dem neuesten Stand."
else
  git pull --ff-only
fi

# .env auf fehlende Variablen prüfen, die es in .env.example gibt (z.B. nach
# einem Update, das neue Secrets/Settings eingeführt hat — passiert z.B. beim
# Cloudflare-Tunnel-Feature mit INTERNAL_API_TOKEN).
if [ -f .env ] && [ -f .env.example ]; then
  MISSING=""
  while IFS= read -r key; do
    if ! grep -q "^${key}=" .env; then
      MISSING="${MISSING} ${key}"
    fi
  done < <(grep -oE '^[A-Z_][A-Z0-9_]*=' .env.example | sed 's/=$//')

  if [ -n "$MISSING" ]; then
    echo
    echo "WARNUNG: Folgende Variablen fehlen in .env (in .env.example aber vorhanden):"
    for v in $MISSING; do
      echo "  - $v"
    done
    echo "Bitte manuell in .env ergänzen (Werte siehe .env.example-Kommentare),"
    echo "bevor der Stack neu startet — sonst können einzelne Container fehlschlagen."
    echo
    read -p "Trotzdem fortfahren? [y/N] " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
      exit 1
    fi
  fi
fi

echo "-- Baue und starte Container neu..."
docker compose up -d --build

echo
echo "-- Status:"
docker compose ps

echo
echo "Update abgeschlossen. Bei Problemen: docker compose logs -f <service>"
