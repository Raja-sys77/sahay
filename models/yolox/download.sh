#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
URL="https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx"
OUT="${DIR}/yolox_nano.onnx"
EXPECTED_SHA256="c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d"

echo "Downloading YOLOX-Nano ONNX from ${URL}..."
curl -fL --retry 3 -o "${OUT}" "${URL}"

ACTUAL_SHA256="$(sha256sum "${OUT}" | awk '{print $1}')"
if [[ "${ACTUAL_SHA256}" != "${EXPECTED_SHA256}" ]]; then
  echo "ERROR: SHA-256 mismatch for yolox_nano.onnx"
  echo "  expected: ${EXPECTED_SHA256}"
  echo "  actual:   ${ACTUAL_SHA256}"
  exit 1
fi

echo "Verified yolox_nano.onnx (sha256=${ACTUAL_SHA256})"
