#!/usr/bin/env bash
# Macht eine neue Sitzung startklar für die Film-Werkzeuge (mehrfach ausführbar, ca. 1–2 Minuten).
#   bash video/tools/einrichten.sh [ordner] [app|stimme [higgs]]      ordner: wohin (Standard ~/ypa-film)
#     app: zusätzlich die echte App auschecken und starten     stimme: zusätzlich den Sprecher holen (7 GB, braucht 7 GB Arbeitsspeicher; mit higgs weitere 12 GB / 12 GB)
# Danach:  <ordner>/venv/bin/python video/tools/film/mach.py <projekt> holen    und z. B.  … bilder 7 9 && … schnitt
set -euo pipefail
Z="$(mkdir -p "${1:-$HOME/ypa-film}" && cd "${1:-$HOME/ypa-film}" && pwd)"; REPO="$(cd "$(dirname "$0")/../.." && pwd)"
ldconfig -p | grep -q libEGL_mesa || { apt-get update -qq && apt-get install -y -qq libegl1 libegl-mesa0 >/dev/null; }
command -v ffmpeg >/dev/null || apt-get install -y -qq ffmpeg >/dev/null
fc-list | grep -q "Inter Display" || apt-get install -y -qq fonts-inter >/dev/null      # Schrift der Endkarte
umgebung() { local v="$1"; shift; if command -v uv >/dev/null; then [ -x "$v/bin/python" ] || uv venv -q "$v"; VIRTUAL_ENV="$v" uv pip install -q "$@"; else [ -x "$v/bin/python" ] || python3 -m venv "$v"; "$v/bin/pip" install -q "$@"; fi; }   # uv ist hier viel schneller als pip
umgebung "$Z/venv" numpy scipy soundfile opencv-python-headless OpenEXR moderngl
echo "Film: $Z/venv/bin/python"
if [ "${2:-}" = "app" ]; then      # App-Stand, mit dem test6 gefilmt wurde (v2.44; test5: e187d86); für den neuesten Stand APP_STAND=origin/<branch> davor setzen
  STAND="${APP_STAND:-4d1ccb1}"; git -C "$REPO" cat-file -e "$STAND" 2>/dev/null || git -C "$REPO" fetch -q origin claude/busy-feynman-xxgifi
  [ -d "$Z/app" ] || git -C "$REPO" worktree add -q --detach "$Z/app" "$STAND"
  umgebung "$Z/appvenv" -r "$Z/app/assistant/requirements.txt" time-machine pytest pytest-asyncio      # pytest: die Testdaten der App liegen in tests/conftest.py
  nohup "$Z/appvenv/bin/python" "$REPO/video/tools/app_server.py" "$Z/app/assistant" "${START:-2027-01-12T07:12}" "${PORT:-8766}" > "$Z/app.log" 2>&1 &
  da=; for _ in $(seq 40); do curl -s -o /dev/null "http://127.0.0.1:${PORT:-8766}/app/" && { da=1; break; }; sleep 1; done
  [ -n "$da" ] || { echo "App ist nicht gestartet, Protokoll $Z/app.log:"; tail -5 "$Z/app.log"; exit 1; }
  echo "App: http://127.0.0.1:${PORT:-8766} – Aufnahme mit: YPA_APP=$Z/app node video/tools/app_film.mjs <projekt> [szene …] --sicher"
fi
if [ "${2:-}" = "stimme" ]; then   # Sprecher: feste Stände, nur Modelldaten (kein Programmcode aus den Modellordnern); Lizenzen siehe video/stimme/README.md
  umgebung "$Z/stimmvenv" torch "transformers>=5.3" voxcpm==2.0.3 soundfile scipy opencv-python-headless faster-whisper praat-parselmouth librosa onnxruntime
  hol() { local d="$Z/stimmmodell/$1" r="$2"; shift 2; mkdir -p "$d"; for f in "$@"; do [ -s "$d/$f" ] || { curl -sSL --fail --retry 5 -C - "https://huggingface.co/$r/$f" -o "$d/$f.teil" && mv "$d/$f.teil" "$d/$f"; }; done; }
  hol vox openbmb/VoxCPM2/resolve/7936080b41163874f38610f46f438e2c0757f9fd config.json tokenizer.json tokenizer_config.json special_tokens_map.json audiovae.pth model.safetensors
  hol hoer dropbox-dash/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf config.json preprocessor_config.json tokenizer.json vocabulary.json model.bin      # hört jede Aufnahme ab (Text und Wortzeiten)
  hol klang microsoft/wavlm-base-plus-sv/resolve/feb593a6c23c1cc3d9510425c29b0a14d2b07b1e config.json preprocessor_config.json pytorch_model.bin      # vergleicht nur, ob die Stimme gleich geblieben ist
  G="$Z/stimmmodell/guete"; [ -s "$G/p808.onnx" ] || { mkdir -p "$G"; curl -sSL --fail --retry 5 -o "$G/speechmos.whl" https://files.pythonhosted.org/packages/30/0e/08369f3574447acfe78a7678f9a5e2b9c6629888be25a5e2407d616a6c02/speechmos-0.0.1.1-py3-none-any.whl      # bewertet die Hörqualität (Microsoft DNSMOS, MIT), nur die zwei Modelldateien
    echo "31c4c9d3234f6ee10102edff74333014c50006a3f389daf7ecacae34e68ebbf7  $G/speechmos.whl" | sha256sum -c --quiet && python3 -I -c 'import sys, zipfile; z = zipfile.ZipFile(sys.argv[1] + "/speechmos.whl"); [open(f"{sys.argv[1]}/{b}", "wb").write(z.read("speechmos/dnsmos_models/" + a)) for a, b in (("sig_bak_ovr.onnx", "p835.onnx"), ("model_v8.onnx", "p808.onnx"))]' "$G" && rm "$G/speechmos.whl"; }
  if [ "${3:-}" = "higgs" ]; then  # für die Stimmen mann, frau, lebhaft
    hol modell bosonai/higgs-tts-2-3b-base/resolve/d80c511612b3040ff2877ce3d408747df1739f11 LICENSE config.json generation_config.json processor_config.json tokenizer.json tokenizer_config.json special_tokens_map.json chat_template.jinja model.safetensors
    hol tok bosonai/higgs-audio-v2-tokenizer/resolve/815a03f1b57dcb5ae918db415f22cd0c8a6f0f54 LICENSE config.json preprocessor_config.json model.safetensors
  fi
  echo "Stimme: STIMMMODELL=$Z/stimmmodell $Z/stimmvenv/bin/python video/tools/stimme.py <projekt>"
fi
