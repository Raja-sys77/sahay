#!/usr/bin/env bash
# Run ON THE JETSON from /home/orin/sahay-stage3 (no sudo). Builds the TensorRT FP16 engines
# named in config/vision.yaml on this board, then checks each against its ONNX model with
# tools/bringup/engine_parity.py (results/engine_parity_<engine>_<UTC>.json, platform jetson).
# The trtexec build log is kept as results/trtexec_<engine>_<UTC>.txt.
#   bash tools/bringup/build_engines.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
TRTEXEC=/usr/src/tensorrt/bin/trtexec
PY=.venv/bin/python
stamp=$(date -u +%Y%m%d_%H%M)
mkdir -p results

build() {  # onnx engine
  local onnx="$1" engine="$2" name log
  name=$(basename "$engine" .engine)
  log="results/trtexec_${name}_${stamp}.txt"  # .txt because *.log is gitignored
  [ -f "$onnx" ] || { echo "missing $onnx (run its models/*/download.sh)"; exit 1; }
  echo "# platform: jetson  utc: $(date -u +%FT%TZ)  onnx sha256: $(sha256sum "$onnx" | cut -d' ' -f1)" > "$log"
  "$TRTEXEC" --onnx="$onnx" --saveEngine="$engine" --fp16 >> "$log" 2>&1 || { echo "trtexec failed, see $log"; exit 1; }
  echo "built $engine ($(stat -c %s "$engine") bytes), log $log"
  "$PY" tools/bringup/engine_parity.py --engine "$engine" --onnx "$onnx" --out-dir results
}

build models/yolox/yolox_nano.onnx models/yolox/yolox_nano_416_fp16.engine
