#!/usr/bin/env bash
# Download and verify Piper TTS voice model (Spec §14.3)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

ONNX_FILE="en_US-lessac-medium.onnx"
JSON_FILE="en_US-lessac-medium.onnx.json"
BASE_URL="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium"

ONNX_SHA256="5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f"
JSON_SHA256="efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0"

if [ ! -f "$ONNX_FILE" ]; then
    echo "Downloading $ONNX_FILE..."
    curl -fSL -o "$ONNX_FILE" "${BASE_URL}/${ONNX_FILE}"
fi
echo "${ONNX_SHA256}  ${ONNX_FILE}" | sha256sum -c -

if [ ! -f "$JSON_FILE" ]; then
    echo "Downloading $JSON_FILE..."
    curl -fSL -o "$JSON_FILE" "${BASE_URL}/${JSON_FILE}"
fi
echo "${JSON_SHA256}  ${JSON_FILE}" | sha256sum -c -

echo "Piper voice ready under $DIR"
