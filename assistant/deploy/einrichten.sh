#!/usr/bin/env bash
# Fragt Zugangsdaten nacheinander ab, schreibt sie in .env und startet den Assistenten neu.
#   einrichten.sh            -> Auswahlmenü
#   einrichten.sh telegram   -> nur einen Bereich (server|telegram|whatsapp|gemini|icloud|gmail|govee|untis|bus)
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
  ask DOMAIN "Deine Domain" "z. B. meine-app.de oder meinassistent.duckdns.org (ohne https://)"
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

SHOW_TG_LINK=""
section_telegram() {
  echo; echo "━━ Telegram ━━"
  echo "  In Telegram den Chat mit @BotFather öffnen → /newbot → Namen vergeben."
  echo "  BotFather schickt dir danach einen Token (Zahlen:Buchstaben)."
  ask TELEGRAM_BOT_TOKEN "Telegram-Bot-Token"
  random_if_empty TELEGRAM_WEBHOOK_SECRET
  random_if_empty TELEGRAM_PAIR_CODE
  SHOW_TG_LINK=1
}

telegram_link() {
  local token code user
  token="$(get TELEGRAM_BOT_TOKEN)"; code="$(get TELEGRAM_PAIR_CODE)"
  [ -n "$token" ] || return 0
  user="$(curl -fsS -m 15 "https://api.telegram.org/bot$token/getMe" 2>/dev/null \
    | python3 -c "import sys,json; print(json.load(sys.stdin)['result']['username'])" 2>/dev/null || true)"
  echo
  if [ -z "$user" ]; then
    echo "❌ Telegram kennt diesen Token nicht. Bitte noch einmal prüfen: einrichten.sh telegram"
    return 0
  fi
  echo "📱 Öffne auf deinem Handy diesen Link und tippe in Telegram auf „Starten“:"
  echo
  echo "     https://t.me/$user?start=$code"
  echo
  echo "   Damit koppelst du den Bot mit dir. Danach antwortet er nur noch dir."
}

section_gemini() {
  echo; echo "━━ Gemini ━━"
  ask GEMINI_API_KEY "Gemini-API-Schlüssel" "aistudio.google.com/apikey → API-Schlüssel erstellen"
  local key code
  key="$(get GEMINI_API_KEY)"
  [ -n "$key" ] || return 0
  echo "  Schlüssel: ${#key} Zeichen, beginnt mit „${key:0:4}…“"
  code="$(curl -s -o /dev/null -w '%{http_code}' -m 20 -H "x-goog-api-key: $key" \
    https://generativelanguage.googleapis.com/v1beta/models || true)"
  if [ "$code" = "200" ]; then echo "  ✅ Google akzeptiert den Schlüssel"
  else echo "  ❌ Google lehnt den Schlüssel ab (Code $code) – bitte neu kopieren und einrichten.sh gemini wiederholen"; fi
}

section_claude() {
  echo; echo "━━ Claude (optional, kostet Guthaben) ━━"
  echo "  Für die stärkste KI im Chat. Ohne Schlüssel nutzt der Bot einfach weiter Gemini."
  ask ANTHROPIC_API_KEY "Claude-API-Schlüssel" "platform.claude.com → API Keys → Create Key (vorher unter Billing Guthaben aufladen)"
  local key code
  key="$(get ANTHROPIC_API_KEY)"
  [ -n "$key" ] || return 0
  code="$(curl -s -o /dev/null -w '%{http_code}' -m 20 -H "x-api-key: $key" -H "anthropic-version: 2023-06-01" \
    https://api.anthropic.com/v1/models || true)"
  if [ "$code" = "200" ]; then echo "  ✅ Anthropic akzeptiert den Schlüssel – im Chat: „Nutze Claude“"
  else echo "  ❌ Schlüssel abgelehnt (Code $code) – bitte neu kopieren und einrichten.sh claude wiederholen"; fi
}

section_github() {
  echo; echo "━━ Fehler automatisch an den Entwickler melden (GitHub) ━━"
  echo "  Der Bot legt jeden neuen Fehler als Issue im Projekt an; Claude behebt ihn, das Auto-Update spielt es ein."
  echo "  Token anlegen: github.com → Profilbild → Settings → Developer settings → Personal access tokens →"
  echo "  Fine-grained tokens → Generate new token · Repository access: Only select → market-intel ·"
  echo "  Permissions → Issues: Read and write (sonst nichts) · Generate → Token kopieren."
  ask GITHUB_TOKEN "GitHub-Token (nur Issues)" "beginnt mit github_pat_"
  local tok repo code
  tok="$(get GITHUB_TOKEN)"; repo="$(get GITHUB_REPO)"; repo="${repo:-grossjonathan217-hub/market-intel}"
  [ -n "$tok" ] || return 0
  code="$(curl -s -o /dev/null -w '%{http_code}' -m 20 -H "Authorization: Bearer $tok" \
    "https://api.github.com/repos/$repo/issues?per_page=1" || true)"
  if [ "$code" = "200" ]; then echo "  ✅ GitHub akzeptiert den Token – Fehler werden ab jetzt automatisch gemeldet"
  else echo "  ❌ Token abgelehnt (Code $code) – Rechte prüfen (Issues: Read and write für market-intel)"; fi
}

section_icloud() {
  echo; echo "━━ iCloud-Kalender ━━"
  ask ICLOUD_USER "Apple-ID (E-Mail)"
  ask ICLOUD_APP_PASSWORD "App-spezifisches Passwort" "account.apple.com → Anmeldung und Sicherheit → App-spezifische Passwörter"
  ask ICLOUD_CALENDAR "Kalendername für neue Termine" "z. B. Privat oder Kalender (leer = erster Kalender)"
  local user pw code
  user="$(get ICLOUD_USER)"; pw="$(get ICLOUD_APP_PASSWORD)"
  [ -n "$user" ] && [ -n "$pw" ] || return 0
  echo "  Passwort: ${#pw} Zeichen (normal: 19, Format xxxx-xxxx-xxxx-xxxx)"
  code="$(curl -s -o /dev/null -w '%{http_code}' -m 20 -X PROPFIND -H 'Depth: 0' \
    -u "$user:$pw" https://caldav.icloud.com/ || true)"
  case "$code" in
    207|200) echo "  ✅ iCloud akzeptiert die Anmeldung" ;;
    401) echo "  ❌ iCloud lehnt die Anmeldung ab – Apple-ID oder app-spezifisches Passwort falsch. Nochmal: einrichten.sh icloud" ;;
    *) echo "  ⚠️  iCloud-Prüfung nicht eindeutig (Code $code)" ;;
  esac
}

section_gmail() {
  echo; echo "━━ Gmail ━━"
  ask GMAIL_USER "Gmail-Adresse"
  ask GMAIL_APP_PASSWORD "Google-App-Passwort (16 Zeichen – Leerzeichen sind egal)" "myaccount.google.com/apppasswords"
  local user pw rc
  user="$(get GMAIL_USER)"; pw="$(get GMAIL_APP_PASSWORD)"
  [ -n "$user" ] && [ -n "$pw" ] || return 0
  if [ "$pw" != "${pw// /}" ]; then pw="${pw// /}"; set_kv GMAIL_APP_PASSWORD "$pw"; fi
  echo "  App-Passwort: ${#pw} Zeichen (richtig sind 16)"
  rc=0
  curl -s -m 20 --url "imaps://imap.gmail.com/INBOX" --user "$user:$pw" -X "EXAMINE INBOX" >/dev/null 2>&1 || rc=$?
  case "$rc" in
    0)  echo "  ✅ Gmail akzeptiert die Anmeldung (Lesen + Senden mit Bestätigung)" ;;
    67) echo "  ❌ Gmail lehnt ab – Adresse oder App-Passwort falsch (normales Passwort geht NICHT). Nochmal: einrichten.sh gmail" ;;
    *)  echo "  ⚠️ Konnte Gmail gerade nicht testen (Code $rc) – der Bot prüft es mit /status" ;;
  esac
}

section_govee() {
  echo; echo "━━ Govee ━━"
  ask GOVEE_API_KEY "Govee-API-Schlüssel" "Govee-App → Profil → Einstellungen (Zahnrad) → API-Schlüssel beantragen (kommt per E-Mail)"
  local key out
  key="$(get GOVEE_API_KEY)"
  [ -n "$key" ] || return 0
  if [ "$key" != "${key// /}" ]; then key="${key// /}"; set_kv GOVEE_API_KEY "$key"; fi
  out="$(curl -s -m 20 -H "Govee-API-Key: $key" https://openapi.api.govee.com/router/api/v1/user/devices || true)"
  printf '%s' "$out" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print("  ⚠️ Konnte Govee gerade nicht erreichen – der Bot prüft es mit /status"); sys.exit()
if d.get("code") != 200:
    print("  ❌ Govee lehnt den Schlüssel ab:", d.get("message") or d.get("msg") or d, "– nochmal: einrichten.sh govee"); sys.exit()
devs = d.get("data") or []
if not devs:
    print("  ⚠️ Schlüssel ok, aber keine Lampen gefunden. Sind sie in der Govee-App mit DEINEM Konto verbunden?")
for x in devs:
    print("  ✅", x.get("deviceName") or x.get("sku"), "(" + str(x.get("sku")) + ")")
'
}

section_untis() {
  echo; echo "━━ Untis ━━"
  echo "  Gib einfach den Namen deiner Schule ein (so wie er in der Untis-App steht) oder den Ort."
  echo "  Alternativ kannst du auch die komplette WebUntis-Adresse aus dem Browser einfügen."
  local q server school pick
  while true; do
    read -r -p "  Schule/Ort oder Adresse (Enter = aktuelle Einstellung behalten) > " q </dev/tty || true
    [ -z "$q" ] && break
    if printf '%s' "$q" | grep -q "school="; then
      server="$(printf '%s' "$q" | sed -E 's#^[a-z]+://##; s#/.*##')"
      school="$(printf '%s' "$q" | sed -nE 's#.*[?&]school=([^&\#]+).*#\1#p')"
      school="$(python3 -c 'import sys, urllib.parse; print(urllib.parse.unquote_plus(sys.argv[1]))' "$school")"
      set_kv UNTIS_SERVER "$server"; set_kv UNTIS_SCHOOL "$school"
      echo "  ✅ Erkannt: Server $server, Schule $school"; break
    fi
    python3 - "$q" > /tmp/untis_schools.txt <<'PY'
import json, sys, urllib.request
body = json.dumps({"id": "1", "method": "searchSchool", "jsonrpc": "2.0", "params": [{"search": sys.argv[1]}]}).encode()
try:
    r = urllib.request.urlopen(urllib.request.Request("https://mobile.webuntis.com/ms/schoolquery2", body,
                                                      {"Content-Type": "application/json"}), timeout=20)
    data = json.loads(r.read())
except Exception as e:
    print(f"ERR\t{e}"); sys.exit()
if "error" in data:
    msg = str(data["error"].get("message", data["error"]))
    print("ERR\t" + ("zu viele Treffer – bitte genauer" if "too many" in msg.lower() else msg)); sys.exit()
for s in (data.get("result") or {}).get("schools", [])[:15]:
    host = s.get("server") or s.get("serverUrl", "").split("/")[2]
    print(f"{host}\t{s.get('loginName')}\t{s.get('displayName')}, {s.get('address', '')}")
PY
    if grep -q "^ERR" /tmp/untis_schools.txt; then
      echo "  ⚠️ $(cut -f2 /tmp/untis_schools.txt)"; continue
    fi
    if [ ! -s /tmp/untis_schools.txt ]; then
      echo "  Nichts gefunden – probier den Ort oder ein anderes Wort aus dem Schulnamen."; continue
    fi
    echo "  Gefunden:"
    awk -F'\t' '{printf "   %d) %s\n", NR, $3}' /tmp/untis_schools.txt
    read -r -p "  Nummer deiner Schule (Enter = neu suchen) > " pick </dev/tty || true
    if [ -n "$pick" ] && sed -n "${pick}p" /tmp/untis_schools.txt | grep -q .; then
      server="$(sed -n "${pick}p" /tmp/untis_schools.txt | cut -f1)"
      school="$(sed -n "${pick}p" /tmp/untis_schools.txt | cut -f2)"
      set_kv UNTIS_SERVER "$server"; set_kv UNTIS_SCHOOL "$school"
      echo "  ✅ Gewählt: $(sed -n "${pick}p" /tmp/untis_schools.txt | cut -f3)"; break
    fi
  done
  if [ -z "$(get UNTIS_SERVER)" ] || [ -z "$(get UNTIS_SCHOOL)" ]; then
    ask UNTIS_SERVER "Untis-Server" "z. B. nessa.webuntis.com"
    ask UNTIS_SCHOOL "Schulname aus der Adresse (nach school=)"
  fi
  ask UNTIS_USER "Untis-Benutzername" "derselbe wie in der Untis-App"
  ask UNTIS_PASSWORD "Untis-Passwort"
  local user pw res
  rm -f /tmp/untis_schools.txt
  user="$(get UNTIS_USER)"; pw="$(get UNTIS_PASSWORD)"; server="$(get UNTIS_SERVER)"; school="$(get UNTIS_SCHOOL)"
  [ -n "$user" ] && [ -n "$pw" ] || return 0
  res="$(python3 - "$server" "$school" "$user" "$pw" <<'PY'
import json, sys, urllib.request, urllib.parse
server, school, user, pw = sys.argv[1:5]
url = f"https://{server}/WebUntis/jsonrpc.do?school={urllib.parse.quote(school)}"
body = json.dumps({"id": "1", "method": "authenticate", "jsonrpc": "2.0",
                   "params": {"user": user, "password": pw, "client": "assistent"}}).encode()
try:
    r = urllib.request.urlopen(urllib.request.Request(url, body, {"Content-Type": "application/json"}), timeout=20)
    data = json.loads(r.read())
    if "result" in data:
        sid = data["result"]["sessionId"]
        try:
            urllib.request.urlopen(urllib.request.Request(url, json.dumps({"id": "2", "method": "logout", "jsonrpc": "2.0", "params": {}}).encode(), {"Content-Type": "application/json", "Cookie": f"JSESSIONID={sid}"}), timeout=10)
        except Exception:
            pass
        print("OK")
    else:
        print("ERR " + str(data.get("error", {}).get("message", data.get("error"))))
except Exception as e:
    print("NET " + str(e))
PY
)"
  case "$res" in
    OK)    echo "  ✅ Untis akzeptiert die Anmeldung – der Bot kennt jetzt deinen Stundenplan" ;;
    ERR*)  echo "  ❌ Untis lehnt ab: ${res#ERR }"
           echo "     Benutzername/Passwort prüfen. Meldest du dich in der Untis-App nur über die Schule an"
           echo "     (z. B. „Mit Microsoft/IServ anmelden“), geht das leider nicht – dann brauchst du ein eigenes Untis-Passwort." ;;
    *)     echo "  ⚠️ Untis nicht erreichbar (${res#NET }) – Server/Schule prüfen und einrichten.sh untis wiederholen" ;;
  esac
}

section_bus() {
  echo; echo "━━ Bus/Bahn ━━"
  ask HOME_STOP "Deine Haltestelle zu Hause" "z. B. Musterstadt Rathaus"
  ask SCHOOL_STOP "Haltestelle an deiner Schule (für den Bus-Alarm morgens)" "z. B. Musterstadt Gymnasium"
}

section_autoupdate() {
  echo; echo "━━ Automatische Updates ━━"
  local script user
  script="$(pwd)/deploy/auto_update.sh"
  user="$(id -un)"
  # Zeitplan über systemd (auf jedem Ubuntu-Server vorhanden, anders als cron)
  sudo tee /etc/systemd/system/assistent-update.service >/dev/null <<UNIT
[Unit]
Description=Assistent: neue Version holen und neu starten
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=$user
WorkingDirectory=$(pwd)
ExecStart=$script
UNIT
  sudo tee /etc/systemd/system/assistent-update.timer >/dev/null <<UNIT
[Unit]
Description=Assistent: jede Minute auf „Update installieren“ aus der App reagieren (GitHub nur alle 10 Min.)

[Timer]
OnCalendar=minutely
AccuracySec=10s

[Install]
WantedBy=timers.target
UNIT
  sudo tee /etc/systemd/system/assistent-rebuild.service >/dev/null <<UNIT
[Unit]
Description=Assistent: Sicherheits-Updates im Container einspielen
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=$user
WorkingDirectory=$(pwd)
ExecStart=$script --rebuild
UNIT
  sudo tee /etc/systemd/system/assistent-rebuild.timer >/dev/null <<UNIT
[Unit]
Description=Assistent: sonntags Sicherheits-Updates

[Timer]
OnCalendar=Sun *-*-* 04:50:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT
  sudo systemctl daemon-reload
  sudo systemctl enable --now assistent-update.timer assistent-rebuild.timer >/dev/null 2>&1
  if systemctl is-active --quiet assistent-update.timer; then
    echo "✅ Eingerichtet: Updates findest du jetzt in der App unter Einstellungen → Administrator → Updates."
    echo "   Dort: „Jetzt installieren“ oder „Automatisch installieren“ einschalten."
    echo "   Nächster Lauf: $(systemctl show assistent-update.timer -p NextElapseUSecRealtime --value 2>/dev/null)"
  else
    echo "❌ Zeitplan konnte nicht gestartet werden:"; systemctl status assistent-update.timer --no-pager | tail -5
  fi
}

section_wetter() {
  echo; echo "━━ Wetter ━━"
  ask HOME_CITY "Dein Wohnort (für Wetter & Tipps im Morgenbrief)" "z. B. Augsburg"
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

ALL="server telegram gemini icloud gmail govee untis bus wetter"
if [ $# -gt 0 ]; then
  for s in "$@"; do
    if declare -F "section_$s" >/dev/null; then "section_$s"
    else echo "⚠️  Unbekannter Bereich übersprungen (nur server|telegram|whatsapp|gemini|icloud|gmail|govee|untis|bus|wetter|autoupdate|claude|github)"; fi
  done
else
  echo "Was möchtest du einrichten?"
  echo "  1) alles nacheinander   2) Telegram   3) Gemini   4) iCloud   5) Gmail"
  echo "  6) Govee   7) Untis   8) Bus/Bahn   9) Server/Adresse   10) WhatsApp   11) Wetter   12) Auto-Updates   13) Claude-KI   14) Fehler-Meldung"
  read -r -p "> " choice </dev/tty
  case "$choice" in
    1) for s in $ALL; do "section_$s"; done ;;
    2) section_telegram ;; 3) section_gemini ;; 4) section_icloud ;; 5) section_gmail ;;
    6) section_govee ;; 7) section_untis ;; 8) section_bus ;; 9) section_server ;; 10) section_whatsapp ;; 11) section_wetter ;; 12) section_autoupdate ;; 13) section_claude ;; 14) section_github ;;
    *) echo "Unbekannte Auswahl"; exit 1 ;;
  esac
fi
restart
[ -n "$SHOW_TG_LINK" ] && telegram_link
exit 0
