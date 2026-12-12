#!/usr/bin/env bash
# Updates aus der App: läuft jede Minute per systemd-Timer (eingerichtet mit:  deploy/einrichten.sh autoupdate)
#  - alle 10 Minuten: bei GitHub nachsehen, ob es eine neue Version gibt -> data/update_available.txt (zeigt die App)
#  - Admin tippt in der App auf „Jetzt installieren“ (data/update_request) oder hat „automatisch“ an (data/update_auto)
#    -> neue Version holen, bauen, neu starten. Währenddessen steht der Fortschritt in data/update_state.txt,
#       alle Konten sehen dann das drehende Logo, und die App lädt sich danach von selbst neu.
#  - mit --rebuild (sonntags): Sicherheits-Updates für Python/Linux im Container einspielen
set -Eeuo pipefail
cd "$(dirname "$0")/.."

# data/ gehört dem Container -> mit sudo lesen/schreiben
note() { sudo mkdir -p data && sudo tee "data/$1" >/dev/null; }
has() { sudo test -f "data/$1"; }
drop() { sudo rm -f "data/$1"; }

update() {
  local reason="$1"
  trap 'echo "fehlgeschlagen $(date -Iminutes) (Zeile $LINENO)" | note update_state.txt; drop update_request' ERR
  echo "building $(date -Iminutes)" | note update_state.txt
  drop update_request
  git fetch --quiet origin
  local old new
  old="$(git rev-parse HEAD)"
  new="$(git rev-parse '@{u}')"
  if [ "$old" != "$new" ]; then
    # Nur sicheres Vorspulen – lokale Änderungen werden nie überschrieben
    git merge --ff-only --quiet "$new"
    git log --format='%s' "$old..$new" | note update_note.txt
  fi
  # --pull holt dabei auch Sicherheits-Updates für Python/Linux im Container
  sudo docker compose build --pull --quiet
  echo "restarting $(date -Iminutes)" | note update_state.txt
  sudo docker compose up -d
  sudo docker compose restart caddy >/dev/null 2>&1 || true   # neue Caddy-Einstellungen übernehmen
  sudo docker image prune -f >/dev/null
  # Bau-Zwischenspeicher klein halten: höchstens 1 GB behalten (schnelle nächste Updates), Rest löschen
  sudo docker builder prune -f --keep-storage 1GB >/dev/null 2>&1 || true
  drop update_available.txt
  echo "done $(date -Iminutes)" | note update_state.txt
  trap - ERR
  echo "$(date '+%F %T') aktualisiert ($reason) ${old:0:7} -> ${new:0:7}"
}

main() {
  if [ "${1:-}" = "--rebuild" ]; then
    update "wöchentlich"
    return 0
  fi

  if has update_request; then
    update "aus der App"
    return 0
  fi

  # Höchstens alle 10 Minuten bei GitHub nachsehen (schont Server und Netz)
  if has last_update_check.txt && [ -z "$(sudo find data/last_update_check.txt -mmin +9)" ]; then
    return 0
  fi
  date -Iminutes | note last_update_check.txt
  git fetch --quiet origin
  if [ "$(git rev-parse HEAD)" = "$(git rev-parse '@{u}')" ]; then
    # Letzter Versuch fehlgeschlagen? Dann bleibt „Neue Version bereit“ stehen, damit man es nochmal versuchen kann
    sudo grep -q '^fehlgeschlagen' data/update_state.txt 2>/dev/null || drop update_available.txt
    return 0
  fi
  git log --format='%s' "HEAD..@{u}" | note update_available.txt
  if has update_auto; then
    update "automatisch"
  fi
}

# in einer Zeile: Bash hat damit alles gelesen, bevor git dieses Skript beim Update austauscht
main "$@"; exit $?
