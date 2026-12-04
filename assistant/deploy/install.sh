#!/usr/bin/env bash
# Richtet den Assistenten auf einem frischen Ubuntu-Server (Oracle Cloud) komplett ein.
# Aufruf:  curl -fsSL <Adresse dieses Skripts> | bash
set -euo pipefail

REPO="https://github.com/grossjonathan217-hub/market-intel.git"
BRANCH="${BRANCH:-claude/busy-feynman-xxgifi}"
DIR="$HOME/market-intel"

say() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }

say "1/5 Firewall: Ports 80 und 443 öffnen"
for port in 80 443; do
  sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT 1 -p tcp --dport "$port" -j ACCEPT
done
if command -v netfilter-persistent >/dev/null; then
  sudo netfilter-persistent save >/dev/null
else
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq iptables-persistent >/dev/null
  sudo netfilter-persistent save >/dev/null
fi

say "2/5 Auslagerungsspeicher (2 GB) anlegen – der kleine Server hat nur 1 GB RAM"
if [ ! -f /swapfile ]; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

say "3/5 Docker installieren"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh >/dev/null
fi
sudo usermod -aG docker "$USER" || true

say "4/5 Assistent herunterladen"
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" fetch -q origin "$BRANCH" && git -C "$DIR" checkout -q "$BRANCH" && git -C "$DIR" pull -q
else
  git clone -q -b "$BRANCH" "$REPO" "$DIR"
fi
chmod +x "$DIR/assistant/deploy/"*.sh

say "5/5 Grundeinstellungen"
bash "$DIR/assistant/deploy/einrichten.sh" server

cat <<EOF

✅ Fertig installiert.
   Weitere Zugangsdaten eintragen (WhatsApp, Gemini, iCloud, …) jederzeit mit:
     ~/market-intel/assistant/deploy/einrichten.sh
   Protokoll ansehen:
     cd ~/market-intel/assistant && sudo docker compose logs -f assistant
EOF
