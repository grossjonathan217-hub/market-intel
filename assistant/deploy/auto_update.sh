#!/usr/bin/env bash
# Automatisches Update: holt neue Versionen von GitHub und startet den Assistenten neu.
# Läuft alle 15 Minuten per Zeitplan (systemd-Timer), eingerichtet mit:  deploy/einrichten.sh autoupdate
# Nach einem Update meldet sich der Bot im Chat und sagt, was neu ist.
set -euo pipefail
cd "$(dirname "$0")/.."

# data/ gehört dem Container (root) -> mit sudo schreiben
note() { sudo mkdir -p data && sudo tee "data/$1" >/dev/null; }
date -Iminutes | note last_update_check.txt

git fetch --quiet origin
OLD="$(git rev-parse HEAD)"
NEW="$(git rev-parse '@{u}')"
WEEKLY_REBUILD="${1:-}"

if [ "$OLD" = "$NEW" ] && [ "$WEEKLY_REBUILD" != "--rebuild" ]; then
  echo "$(date '+%F %T') schon aktuell"
  exit 0
fi

if [ "$OLD" != "$NEW" ]; then
  # Nur sicheres Vorspulen – lokale Änderungen werden nie überschrieben
  git merge --ff-only --quiet "$NEW"
  git log --format='%s' "$OLD..$NEW" | note update_note.txt
fi

# --pull holt dabei auch Sicherheits-Updates für Python/Linux im Container
sudo docker compose build --pull --quiet
sudo docker compose up -d
sudo docker image prune -f >/dev/null
echo "$(date '+%F %T') aktualisiert ${OLD:0:7} -> ${NEW:0:7}"
