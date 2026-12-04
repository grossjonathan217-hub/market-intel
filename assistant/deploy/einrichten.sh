#!/usr/bin/env bash
# Fragt Zugangsdaten nacheinander ab, schreibt sie in .env und startet den Assistenten neu.
#   einrichten.sh            -> Auswahlmenü
#   einrichten.sh whatsapp   -> nur einen Bereich (server|whatsapp|gemini|icloud|gmail|govee|untis|bus)
set -euo pipefail

cd "$(dirname "$0")/.."
[ -f .env ] || cp .env.example .env
chmod 600 .env

get() { grep -E "^$1=" .env | head -1 | cut -d= -f2- || true; }

set_kv() {
  python3 - "$1" "$2" <<'PY'
import sys, re
key, val = sys.argv[1], sys.argv[2]
lines = open(".env").read().splitlines()
for i, l in enumerate(lines):
    if l.startswith(key + "="):
        lines[i] = f"{key}={val}"
        break
else:
    lines.append(f"{key}={val}")
open(".env", "w").write("\n".join(lines) + "\n")
PY
}

# ask KEY "Frage" ["Hinweis"]
ask() {
  local key="$1" question="$2" hint="${3:-}" cur new shown
  cur="$(get "$key")"
  shown="$cur"
  case "$key" in *TOKEN*|*PASSWORD*|*SECRET*|*KEY*) [ -n "$cur" ] && shown="(gespeichert, ${#cur} Zeichen)";; esac
  echo
  echo "▶ $question"
  [ -n "$hint" ] && echo "  $hint"
  [ -n "$cur" ] && echo "  Aktuell: $shown   (Enter = behalten)"
  case "$key" in
    *TOKEN*|*PASSWORD*|*SECRET*|*KEY*)
      echo "  (Eingabe wird aus Sicherheitsgründen nicht angezeigt – einfach einfügen und Enter)"
      read -r -s -p "  > " new </dev/tty || true
      echo; [ -n "$new" ] && echo "  ✓ gespeichert (${#new} Zeichen)" ;;
    *) read -r -p "  > " new </dev/tty || true ;;
  esac
  new="$(echo "$new" | tr -d '\r' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
  if [ -n "$new" ]; then set_kv "$key" "$new"; fi
}

random_if_empty() {
  [ -n "$(get "$1")" ] || set_kv "$1" "$(openssl rand -hex 16)"
}

section_server() {
  echo; echo "━━ Server ━━"
  ask DOMAIN "Deine DuckDNS-Adresse" "z. B. meinassistent.duckdns.org (ohne https://)"
  random_if_empty WHATSAPP_VERIFY_TOKEN
  random_if_empty FOCUS_TOKEN
}

section_whatsapp() {
  echo; echo "━━ WhatsApp ━━"
  ask OWNER_WHATSAPP_NUMBER "Deine Handynummer" "mit Ländervorwahl, ohne + und Leerzeichen, z. B. 4917612345678"
  ask WHATSAPP_PHONE_NUMBER_ID "Phone number ID" "Meta for Developers → WhatsApp → API-Setup"
  ask WHATSAPP_TOKEN "Dauerhafter Zugangsschlüssel (Systembenutzer-Token)" "beginnt meist mit EAA…"
  ask WHATSAPP_APP_SECRET "App-Geheimcode" "App-Einstellungen → Allgemein → App-Geheimcode → Anzeigen"
  echo
  echo "  ℹ️  Für den Webhook bei Meta brauchst du:"
  echo "     Callback-URL:        https://$(get DOMAIN)/webhook"
  echo "     Verifizierungstoken: $(get WHATSAPP_VERIFY_TOKEN)"
}

section_gemini() {
  echo; echo "━━ Gemini ━━"
  ask GEMINI_API_KEY "Gemini-API-Schlüssel" "aistudio.google.com/apikey → API-Schlüssel erstellen"
}

section_icloud() {
  echo; echo "━━ iCloud-Kalender ━━"
  ask ICLOUD_USER "Apple-ID (E-Mail)"
  ask ICLOUD_APP_PASSWORD "App-spezifisches Passwort" "account.apple.com → Anmeldung und Sicherheit → App-spezifische Passwörter"
  ask ICLOUD_CALENDAR "Kalendername für neue Termine" "z. B. Privat oder Kalender (leer = erster Kalender)"
}

section_gmail() {
  echo; echo "━━ Gmail ━━"
  ask GMAIL_USER "Gmail-Adresse"
  ask GMAIL_APP_PASSWORD "Google-App-Passwort (16 Zeichen, ohne Leerzeichen)" "myaccount.google.com/apppasswords"
}

section_govee() {
  echo; echo "━━ Govee ━━"
  ask GOVEE_API_KEY "Govee-API-Schlüssel" "Govee-App → Profil → Einstellungen → Apply for API Key (kommt per E-Mail)"
}

section_untis() {
  echo; echo "━━ Untis ━━"
  echo "  Tipp: WebUntis im Browser öffnen. Die Adresse sieht so aus:"
  echo "  https://SERVER/WebUntis/?school=SCHULE"
  ask UNTIS_SERVER "Untis-Server" "z. B. nessa.webuntis.com"
  ask UNTIS_SCHOOL "Schulname aus der Adresse (nach school=)"
  ask UNTIS_USER "Untis-Benutzername"
  ask UNTIS_PASSWORD "Untis-Passwort"
}

section_bus() {
  echo; echo "━━ Bus/Bahn ━━"
  ask HOME_STOP "Deine Haltestelle zu Hause" "z. B. Musterstadt Rathaus"
}

restart() {
  if [ -z "$(get DOMAIN)" ]; then
    echo; echo "⚠️  Ohne DuckDNS-Adresse (DOMAIN) kann der Assistent nicht starten."; return
  fi
  echo; echo "==> Assistent wird (neu) gestartet …"
  sudo docker compose up -d --build 2>&1 | tail -3
  sleep 8
  if curl -fsS -m 20 "https://$(get DOMAIN)/health" >/dev/null 2>&1; then
    echo "✅ Läuft und ist erreichbar: https://$(get DOMAIN)"
  else
    echo "⏳ Noch nicht erreichbar über https://$(get DOMAIN) – beim ersten Start dauert das"
    echo "   Zertifikat 1–2 Minuten. Prüfen: curl https://$(get DOMAIN)/health"
  fi
}

ALL="server whatsapp gemini icloud gmail govee untis bus"
if [ $# -gt 0 ]; then
  for s in "$@"; do "section_$s"; done
else
  echo "Was möchtest du einrichten?"
  echo "  1) alles nacheinander   2) WhatsApp   3) Gemini   4) iCloud   5) Gmail"
  echo "  6) Govee   7) Untis   8) Bus/Bahn   9) Server/Adresse"
  read -r -p "> " choice </dev/tty
  case "$choice" in
    1) for s in $ALL; do "section_$s"; done ;;
    2) section_whatsapp ;; 3) section_gemini ;; 4) section_icloud ;; 5) section_gmail ;;
    6) section_govee ;; 7) section_untis ;; 8) section_bus ;; 9) section_server ;;
    *) echo "Unbekannte Auswahl"; exit 1 ;;
  esac
fi
restart
