#!/usr/bin/env bash
# Abonniert bei Meta das Webhook-Feld "messages" und verknüpft die App mit dem WhatsApp-Konto.
# Aufruf:  deploy/meta_abonnieren.sh <ID des Messaging-Kontos (WABA-ID)>
set -euo pipefail
cd "$(dirname "$0")/.."

WABA_ID="${1:-}"
if [ -z "$WABA_ID" ]; then
  echo "Bitte die 'ID des Messaging-Kontos' angeben (Meta → WhatsApp → Schritt 1: Ausprobieren)."
  echo "Beispiel: deploy/meta_abonnieren.sh 1045590637915061"
  exit 1
fi

get() { grep -E "^$1=" .env | head -1 | cut -d= -f2- || true; }
TOKEN="$(get WHATSAPP_TOKEN)"
SECRET="$(get WHATSAPP_APP_SECRET)"
VERIFY="$(get WHATSAPP_VERIFY_TOKEN)"
DOMAIN="$(get DOMAIN)"
VER="$(get WHATSAPP_API_VERSION)"; VER="${VER:-v21.0}"
API="https://graph.facebook.com/$VER"

for v in TOKEN SECRET VERIFY DOMAIN; do
  [ -n "${!v}" ] || { echo "❌ $v fehlt in .env – zuerst deploy/einrichten.sh whatsapp ausführen."; exit 1; }
done

field() { python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('$1',''))"; }
show_error() { python3 -c "import sys,json; d=json.load(sys.stdin); e=d.get('error'); print('   Meta sagt:', e.get('message') if e else d)"; }

echo "==> 1/3 App-ID ermitteln"
RESP="$(curl -sS -G "$API/app" --data-urlencode "access_token=$TOKEN")"
APP_ID="$(echo "$RESP" | field id)"
if [ -z "$APP_ID" ]; then echo "❌ Token wird nicht akzeptiert."; echo "$RESP" | show_error; exit 1; fi
echo "   App-ID: $APP_ID"

echo "==> 2/3 Webhook-Feld 'messages' abonnieren"
RESP="$(curl -sS -X POST "$API/$APP_ID/subscriptions" \
  --data-urlencode "access_token=$APP_ID|$SECRET" \
  --data-urlencode "object=whatsapp_business_account" \
  --data-urlencode "callback_url=https://$DOMAIN/webhook" \
  --data-urlencode "verify_token=$VERIFY" \
  --data-urlencode "fields=messages")"
if [ "$(echo "$RESP" | field success)" = "True" ]; then echo "   ✅ abonniert"; else echo "   ❌ fehlgeschlagen"; echo "$RESP" | show_error; exit 1; fi

echo "==> 3/3 App mit dem WhatsApp-Konto verknüpfen"
RESP="$(curl -sS -X POST "$API/$WABA_ID/subscribed_apps" --data-urlencode "access_token=$TOKEN")"
if [ "$(echo "$RESP" | field success)" = "True" ]; then echo "   ✅ verknüpft"; else echo "   ❌ fehlgeschlagen"; echo "$RESP" | show_error; exit 1; fi

echo
echo "✅ Fertig. Neue WhatsApp-Nachrichten werden jetzt an https://$DOMAIN/webhook geschickt."
