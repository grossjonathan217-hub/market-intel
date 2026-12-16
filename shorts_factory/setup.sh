#!/usr/bin/env bash
# One-time setup: Python deps + local Kokoro voice model (~350 MB, from GitHub releases).
set -e
cd "$(dirname "$0")"
pip install -q kokoro-onnx soundfile scipy numpy pillow
mkdir -p models
base=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
[ -f models/kokoro-v1.0.onnx ] || curl -L -o models/kokoro-v1.0.onnx $base/kokoro-v1.0.onnx
[ -f models/voices-v1.0.bin ]  || curl -L -o models/voices-v1.0.bin  $base/voices-v1.0.bin
command -v ffmpeg >/dev/null || echo "!! install ffmpeg (apt-get install -y ffmpeg)"
echo "ready: python make_short.py stories/*.json --jobs 4"
