#!/usr/bin/env bash
# Macht eine neue Sitzung startklar für die Film-Werkzeuge (mehrfach ausführbar, ca. 1–2 Minuten).
#   bash video/tools/einrichten.sh [ordner] [app|stimme]      ordner: wohin (Standard ~/ypa-film)
#     app: zusätzlich die echte App auschecken und starten     stimme: zusätzlich den Sprecher holen (12 GB, braucht 12 GB Arbeitsspeicher)
# Danach:  <ordner>/venv/bin/python video/tools/film/mach.py <projekt> holen    und z. B.  … bilder 7 9 && … schnitt
set -euo pipefail
Z="$(mkdir -p "${1:-$HOME/ypa-film}" && cd "${1:-$HOME/ypa-film}" && pwd)"; REPO="$(cd "$(dirname "$0")/../.." && pwd)"
ldconfig -p | grep -q libEGL_mesa || { apt-get update -qq && apt-get install -y -qq libegl1 libegl-mesa0 >/dev/null; }
command -v ffmpeg >/dev/null || apt-get install -y -qq ffmpeg >/dev/null
fc-list | grep -q "Inter Display" || apt-get install -y -qq fonts-inter >/dev/null      # Schrift der Endkarte
umgebung() { local v="$1"; shift; if command -v uv >/dev/null; then [ -x "$v/bin/python" ] || uv venv -q "$v"; VIRTUAL_ENV="$v" uv pip install -q "$@"; else [ -x "$v/bin/python" ] || python3 -m venv "$v"; "$v/bin/pip" install -q "$@"; fi; }   # uv ist hier viel schneller als pip
umgebung "$Z/venv" numpy scipy soundfile opencv-python-headless OpenEXR moderngl
echo "Film: $Z/venv/bin/python"
if [ "${2:-}" = "app" ]; then      # App-Stand, mit dem test5 gefilmt wurde; für den neuesten Stand APP_STAND=origin/<branch> davor setzen
  STAND="${APP_STAND:-e187d86}"; git -C "$REPO" cat-file -e "$STAND" 2>/dev/null || git -C "$REPO" fetch -q origin claude/busy-feynman-xxgifi
  [ -d "$Z/app" ] || git -C "$REPO" worktree add -q --detach "$Z/app" "$STAND"
  umgebung "$Z/appvenv" -r "$Z/app/assistant/requirements.txt" time-machine pytest pytest-asyncio      # pytest: die Testdaten der App liegen in tests/conftest.py
  nohup "$Z/appvenv/bin/python" "$REPO/video/tools/app_server.py" "$Z/app/assistant" "${START:-2027-01-12T07:12}" "${PORT:-8766}" > "$Z/app.log" 2>&1 &
  da=; for _ in $(seq 40); do curl -s -o /dev/null "http://127.0.0.1:${PORT:-8766}/app/" && { da=1; break; }; sleep 1; done
  [ -n "$da" ] || { echo "App ist nicht gestartet, Protokoll $Z/app.log:"; tail -5 "$Z/app.log"; exit 1; }
  echo "App: http://127.0.0.1:${PORT:-8766} – Aufnahme mit: YPA_APP=$Z/app node video/tools/app_film.mjs <projekt> [szene …] --sicher"
fi
if [ "${2:-}" = "stimme" ]; then   # Higgs TTS 2: fester Stand, nur Modelldaten (kein Programmcode aus dem Netz); Lizenz siehe video/stimme/README.md
  umgebung "$Z/stimmvenv" torch "transformers>=5.3" soundfile scipy opencv-python-headless faster-whisper praat-parselmouth
  hol() { local d="$Z/higgs/$1" r="$2"; shift 2; mkdir -p "$d"; for f in "$@"; do [ -s "$d/$f" ] || { curl -sSL --fail --retry 5 -C - "https://huggingface.co/$r/$f" -o "$d/$f.teil" && mv "$d/$f.teil" "$d/$f"; }; done; }
  hol modell bosonai/higgs-tts-2-3b-base/resolve/d80c511612b3040ff2877ce3d408747df1739f11 LICENSE config.json generation_config.json processor_config.json tokenizer.json tokenizer_config.json special_tokens_map.json chat_template.jinja model.safetensors
  hol tok bosonai/higgs-audio-v2-tokenizer/resolve/815a03f1b57dcb5ae918db415f22cd0c8a6f0f54 LICENSE config.json preprocessor_config.json model.safetensors
  echo "Stimme: STIMMMODELL=$Z/higgs $Z/stimmvenv/bin/python video/tools/stimme.py <projekt>"
fi
