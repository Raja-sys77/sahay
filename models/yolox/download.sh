#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE="https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0"

fetch() {  # name sha256
  local out="${DIR}/$1" actual
  echo "Downloading $1 from ${BASE}..."
  curl -fL --retry 3 -o "${out}" "${BASE}/$1"
  actual="$(sha256sum "${out}" | awk '{print $1}')"
  if [[ "${actual}" != "$2" ]]; then
    echo "ERROR: SHA-256 mismatch for $1"
    echo "  expected: $2"
    echo "  actual:   ${actual}"
    exit 1
  fi
  echo "Verified $1 (sha256=${actual})"
}

fetch yolox_tiny.onnx 427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7   # in use
fetch yolox_nano.onnx c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d   # for comparison
