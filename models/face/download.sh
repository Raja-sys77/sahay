#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 2022mar was removed from opencv_zoo main in f12e127 (2023-06-06); pinned to the last commit that has it.
# 2023mar does not load on JetPack OpenCV 4.5.4 (see LICENSES.md).
YUNET_URL="https://media.githubusercontent.com/media/opencv/opencv_zoo/c97242ce7f2a554e288b50eabd9f5df957e78801/models/face_detection_yunet/face_detection_yunet_2022mar.onnx"
YUNET_OUT="${DIR}/face_detection_yunet_2022mar.onnx"
YUNET_SHA256="50ef07f702a31741ca46a4c0d947773b64143b9362780237bf0d427d6c79bab7"

SFACE_URL="https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"
SFACE_OUT="${DIR}/face_recognition_sface_2021dec.onnx"
SFACE_SHA256="0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"

echo "Downloading YuNet (face_detection_yunet_2022mar.onnx)..."
curl -fL --retry 3 -o "${YUNET_OUT}" "${YUNET_URL}"
ACTUAL_YUNET="$(sha256sum "${YUNET_OUT}" | awk '{print $1}')"
if [[ "${ACTUAL_YUNET}" != "${YUNET_SHA256}" ]]; then
  echo "ERROR: SHA-256 mismatch for face_detection_yunet_2022mar.onnx"
  echo "  expected: ${YUNET_SHA256}"
  echo "  actual:   ${ACTUAL_YUNET}"
  exit 1
fi
echo "Verified face_detection_yunet_2022mar.onnx (sha256=${ACTUAL_YUNET})"

echo "Downloading SFace (face_recognition_sface_2021dec.onnx)..."
curl -fL --retry 3 -o "${SFACE_OUT}" "${SFACE_URL}"
ACTUAL_SFACE="$(sha256sum "${SFACE_OUT}" | awk '{print $1}')"
if [[ "${ACTUAL_SFACE}" != "${SFACE_SHA256}" ]]; then
  echo "ERROR: SHA-256 mismatch for face_recognition_sface_2021dec.onnx"
  echo "  expected: ${SFACE_SHA256}"
  echo "  actual:   ${ACTUAL_SFACE}"
  exit 1
fi
echo "Verified face_recognition_sface_2021dec.onnx (sha256=${ACTUAL_SFACE})"
