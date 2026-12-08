#!/usr/bin/env bash
# Legt den kostenlosen Ampere-Server an und probiert es automatisch immer wieder,
# bis Oracle Platz hat ("Out of capacity" ist in Frankfurt häufig).
# Läuft in der Oracle Cloud Shell, im Ordner mit ssh.key:
#   bash server_suchen.sh        -> 4 Kerne / 24 GB
#   bash server_suchen.sh 2      -> 2 Kerne / 12 GB (öfter frei, später vergrößerbar)
# Abbrechen: Strg+C. Die Cloud Shell offen lassen (bei Inaktivität schließt Oracle sie –
# dann einfach neu starten).
set -uo pipefail

OCPUS="${1:-4}"
MEM=$((OCPUS * 6))
NAME="assistent-gross"
VCN_NAME="assistent-netz"
KEY="${KEY:-ssh.key}"
WAIT="${WAIT:-60}"   # Sekunden zwischen zwei Versuchen

say() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m❌ %s\033[0m\n' "$*"; exit 1; }

case "$OCPUS" in 1|2|3|4) ;; *) die "Nur 1–4 Kerne sind kostenlos.";; esac
command -v oci >/dev/null || die "Bitte in der Oracle Cloud Shell ausführen."
[ -f "$KEY" ] || die "$KEY nicht gefunden – bitte zuerst:  cd ~"
T="${OCI_TENANCY:-}"
[ -n "$T" ] || die "Konto-ID nicht gefunden (OCI_TENANCY fehlt) – bitte in der Cloud Shell ausführen."

ssh-keygen -y -f "$KEY" > "$KEY.pub" || die "Öffentlicher Schlüssel konnte nicht erzeugt werden."

say "Vorbereiten"
EXIST="$(oci compute instance list -c "$T" --display-name "$NAME" --all \
  --query "data[?\"lifecycle-state\"!='TERMINATED' && \"lifecycle-state\"!='TERMINATING'].id | [0]" --raw-output 2>/dev/null)"
if [ -n "$EXIST" ] && [ "$EXIST" != "null" ]; then
  IP="$(oci compute instance list-vnics --instance-id "$EXIST" --query 'data[0]."public-ip"' --raw-output 2>/dev/null)"
  die "Ein Server namens $NAME gibt es schon (IP: ${IP:-?}). Weiter mit:  bash umzug.sh $IP"
fi
VCN="$(oci network vcn list -c "$T" --display-name "$VCN_NAME" --query 'data[0].id' --raw-output 2>/dev/null)"
[ -n "$VCN" ] && [ "$VCN" != "null" ] || die "Netzwerk „$VCN_NAME“ nicht gefunden."
SUBNET="$(oci network subnet list -c "$T" --vcn-id "$VCN" --query 'data[0].id' --raw-output 2>/dev/null)"
[ -n "$SUBNET" ] && [ "$SUBNET" != "null" ] || die "Kein Subnetz in „$VCN_NAME“ gefunden."
IMAGE="$(oci compute image list -c "$T" --operating-system "Canonical Ubuntu" --operating-system-version "24.04" \
  --shape VM.Standard.A1.Flex --sort-by TIMECREATED --sort-order DESC --query 'data[0].id' --raw-output 2>/dev/null)"
[ -n "$IMAGE" ] && [ "$IMAGE" != "null" ] || die "Ubuntu-24.04-Image für Ampere nicht gefunden."
mapfile -t ADS < <(oci iam availability-domain list -c "$T" --query 'data[].name' --raw-output 2>/dev/null | tr -d '[]", ' | grep -v '^$')
[ "${#ADS[@]}" -gt 0 ] || die "Verfügbarkeitsbereiche nicht gefunden."
echo "   Netzwerk, Ubuntu 24.04 und ${#ADS[@]} Bereiche gefunden. Größe: $OCPUS Kerne / $MEM GB (kostenlos)."

say "Suche freien Platz – ich probiere es automatisch weiter, bis es klappt"
TRY=0
while true; do
  for AD in "${ADS[@]}"; do
    TRY=$((TRY + 1))
    printf '%s  Versuch %d in %s … ' "$(date +%H:%M)" "$TRY" "${AD##*:}"
    OUT="$(oci compute instance launch -c "$T" --availability-domain "$AD" --display-name "$NAME" \
      --shape VM.Standard.A1.Flex --shape-config "{\"ocpus\":$OCPUS,\"memoryInGBs\":$MEM}" \
      --image-id "$IMAGE" --subnet-id "$SUBNET" --assign-public-ip true \
      --ssh-authorized-keys-file "$KEY.pub" --wait-for-state RUNNING --max-wait-seconds 900 \
      --query 'data.id' --raw-output 2>&1)"
    if [ $? -eq 0 ]; then
      ID="$(printf '%s\n' "$OUT" | grep -o 'ocid1\.instance[^"[:space:]]*' | head -1)"
      echo "GESCHAFFT!"
      sleep 10
      IP="$(oci compute instance list-vnics --instance-id "$ID" --query 'data[0]."public-ip"' --raw-output 2>/dev/null)"
      cat <<EOF

✅ Neuer Server läuft!  ($OCPUS Kerne / $MEM GB, kostenlos)
   Neue IP:  $IP

   Nächster Schritt – Umzug starten (ca. 2 Minuten warten, bis der Server ganz hochgefahren ist):
     curl -fsSL https://raw.githubusercontent.com/grossjonathan217-hub/market-intel/claude/busy-feynman-xxgifi/assistant/deploy/umzug.sh -o umzug.sh
     bash umzug.sh $IP
EOF
      exit 0
    fi
    case "$OUT" in
      *"ut of host capacity"*|*"ut of capacity"*|*OutOfCapacity*) echo "voll" ;;
      *TooManyRequests*|*"Too many requests"*|*'"status": 429'*) echo "Oracle bremst – warte länger"; sleep 120 ;;
      *InternalError*|*'"status": 500'*|*'"status": 503'*|*ServiceUnavailable*) echo "voll/Störung" ;;
      *LimitExceeded*|*QuotaExceeded*|*"ervice limit"*)
        echo; printf '%s\n' "$OUT" | tail -5
        die "Oracle meldet ein Limit – vermutlich ist das kostenlose Ampere-Kontingent schon belegt. Screenshot an Claude schicken." ;;
      *)
        echo; printf '%s\n' "$OUT" | tail -8
        die "Unerwarteter Fehler – Screenshot an Claude schicken (Schlüssel sind hier nicht enthalten)." ;;
    esac
    sleep "$WAIT"
  done
done
