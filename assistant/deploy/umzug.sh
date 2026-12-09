#!/usr/bin/env bash
# Zieht den Assistenten samt allen Daten auf einen neuen Server um (z. B. vom kleinen
# AMD-Server auf den großen kostenlosen Ampere-Server).
# Läuft in der Oracle Cloud Shell, im Ordner mit ssh.key:
#   bash umzug.sh NEUE_IP [ALTE_IP]
# Der alte Server wird nur angehalten, nicht gelöscht – er bleibt als Sicherung.
set -euo pipefail

NEW="${1:-}"
OLD="${2:-51.170.241.195}"
KEY="${KEY:-ssh.key}"
BRANCH="claude/busy-feynman-xxgifi"
REPO="https://github.com/grossjonathan217-hub/market-intel.git"
DIR="market-intel/assistant"

say() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m❌ %s\033[0m\n' "$*"; exit 1; }

[ -n "$NEW" ] || die "Bitte die IP des neuen Servers angeben:  bash umzug.sh NEUE_IP"
[ "$NEW" != "$OLD" ] || die "Neue und alte IP sind gleich."
[ -f "$KEY" ] || die "$KEY nicht gefunden – bitte im Ordner mit ssh.key starten (cd ~)."
chmod 600 "$KEY"

SSH_OPTS=(-i "$KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 -o ServerAliveInterval=30)
old() { ssh "${SSH_OPTS[@]}" "ubuntu@$OLD" "$@"; }
new() { ssh "${SSH_OPTS[@]}" "ubuntu@$NEW" "$@"; }

say "1/6 Verbindungen prüfen"
old true || die "Alter Server ($OLD) nicht erreichbar."
new true || die "Neuer Server ($NEW) nicht erreichbar. Ist er schon fertig gestartet (grün „Running“)? Dann 1 Minute warten und nochmal."
ARCH="$(new uname -m)"
echo "   Alter Server ok, neuer Server ok ($ARCH)."

say "2/6 Neuen Server vorbereiten (Firewall, Docker, Assistent) – dauert ca. 5–10 Minuten"
new "BRANCH='$BRANCH' REPO='$REPO' bash -s" <<'REMOTE'
set -euo pipefail
for port in 80 443; do
  sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT 1 -p tcp --dport "$port" -j ACCEPT
done
if ! command -v netfilter-persistent >/dev/null; then
  sudo DEBIAN_FRONTEND=noninteractive apt-get update -qq >/dev/null
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq iptables-persistent >/dev/null
fi
sudo netfilter-persistent save >/dev/null
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh >/dev/null 2>&1
fi
sudo usermod -aG docker "$USER" || true
if [ -d "$HOME/market-intel/.git" ]; then
  git -C "$HOME/market-intel" fetch -q origin "$BRANCH"
  git -C "$HOME/market-intel" checkout -q "$BRANCH"
  git -C "$HOME/market-intel" pull -q
else
  git clone -q -b "$BRANCH" "$REPO" "$HOME/market-intel"
fi
chmod +x "$HOME/market-intel/assistant/deploy/"*.sh
cd "$HOME/market-intel/assistant"
# Vorab bauen, solange der alte Server noch läuft (kurze Pause beim Umschalten)
[ -f .env ] || : > .env
sudo docker compose pull -q db-rest caddy
sudo docker compose build -q
echo "   Neuer Server vorbereitet."
REMOTE

say "3/6 Alten Server anhalten (Daten bleiben dort als Sicherung)"
old "cd $DIR && sudo systemctl disable --now assistent-update.timer assistent-rebuild.timer >/dev/null 2>&1 || true; sudo docker compose down"

say "4/6 Daten und Einstellungen übertragen"
old "cd $DIR && sudo tar czf - .env data \$(sudo test -d keys && echo keys)" | new "cd $DIR && sudo tar xzf - && sudo chown \"\$USER\" .env && chmod 600 .env"
OLD_N="$(old "sudo find $DIR/data -type f | wc -l")"
NEW_N="$(new "sudo find $DIR/data -type f | wc -l")"
echo "   Dateien alt: $OLD_N  –  neu: $NEW_N"
if [ "$OLD_N" != "$NEW_N" ]; then
  echo "   ⚠️  Anzahl stimmt nicht – alter Server wird wieder gestartet."
  old "cd $DIR && sudo docker compose up -d >/dev/null && sudo systemctl enable --now assistent-update.timer assistent-rebuild.timer >/dev/null 2>&1 || true"
  die "Übertragung unvollständig. Nichts ist verloren, der alte Server läuft wieder."
fi
DOMAIN="$(new "grep -E '^DOMAIN=' $DIR/.env | cut -d= -f2-")"

say "5/6 Assistent auf dem neuen Server starten + automatische Updates"
echo "   (Meldet es „noch nicht erreichbar“, ist das normal – DuckDNS zeigt noch auf den alten Server.)"
new -t "cd $DIR && ./deploy/einrichten.sh autoupdate" || true

say "6/6 Jetzt DuckDNS auf die neue IP umstellen"
cat <<EOF
   1. In Safari https://www.duckdns.org öffnen und anmelden.
   2. Bei deiner Adresse ($DOMAIN) im Feld „current ip“ eintragen:   $NEW
   3. Auf „update ip“ tippen.
   Dieses Fenster offen lassen – ich prüfe alle 20 Sekunden, ob es klappt (max. 30 Minuten).
EOF
KICKED=""
for _ in $(seq 1 90); do
  IP="$(getent hosts "$DOMAIN" | awk '{print $1}' | head -1 || true)"
  if [ "$IP" = "$NEW" ] && [ -z "$KICKED" ]; then
    echo "   DuckDNS zeigt auf den neuen Server – HTTPS-Zertifikat wird geholt …"
    sleep 30; new "cd $DIR && sudo docker compose restart caddy >/dev/null 2>&1" || true; KICKED=1
  fi
  if [ "$IP" = "$NEW" ] && curl -fsS -m 15 "https://$DOMAIN/health" >/dev/null 2>&1; then
    cat <<EOF

✅ UMZUG FERTIG! Der Assistent läuft jetzt auf dem großen Server:  https://$DOMAIN
   Apps, Kurzbefehle und Telegram funktionieren weiter wie bisher.
   Der alte Server ist angehalten und bleibt als Sicherung erhalten.
EOF
    exit 0
  fi
  sleep 20
done
cat <<EOF

⏳ Noch nicht erreichbar über https://$DOMAIN (DuckDNS zeigt auf: ${IP:-?}).
   Prüfe die IP bei DuckDNS und starte dann diese Prüfung erneut:
     curl https://$DOMAIN/health
   Notfall – zurück auf den alten Server:
     ssh -i $KEY ubuntu@$OLD "cd $DIR && sudo docker compose up -d"
   und bei DuckDNS wieder $OLD eintragen.
EOF
