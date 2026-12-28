#!/usr/bin/env bash
# One-time setup: Python deps + local Kokoro voice model (~350 MB, from GitHub releases).
set -e
cd "$(dirname "$0")"
pip install -q kokoro-onnx soundfile scipy numpy pillow pocketsphinx sherpa-onnx num2words
pip install -q --only-binary=:all: spacy num2words && pip install -q --no-deps misaki && pip install -q addict regex || echo "misaki not installed: falling back to espeak pronunciation"
python3 -c "import spacy; spacy.load(\"en_core_web_sm\")" 2>/dev/null || python3 -m spacy download en_core_web_sm || true
mkdir -p models
base=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
[ -f models/kokoro-v1.0.onnx ] || curl -L -o models/kokoro-v1.0.onnx $base/kokoro-v1.0.onnx
[ -f models/voices-v1.0.bin ]  || curl -L -o models/voices-v1.0.bin  $base/voices-v1.0.bin
# speech check used by review.py and for exact word times (~480 MB)
[ -f models/parakeet/tokens.txt ] || { t=$(mktemp -d); curl -L https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8.tar.bz2 | tar -xj -C "$t"; mkdir -p models/parakeet; cp "$t"/*/*.int8.* "$t"/*/ort.config "$t"/*/tokens.txt models/parakeet/; rm -r "$t"; }
(cd scene3d && npm install --silent)   # three.js for the 3D engine
node -e "require('playwright')" 2>/dev/null || echo "!! npm i -g playwright && npx playwright install chromium"
command -v ffmpeg >/dev/null || echo "!! install ffmpeg (apt-get install -y ffmpeg)"
echo "ready: python make_short.py stories/*.json --jobs 4"
