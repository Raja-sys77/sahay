#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

YUNET_URL="https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
YUNET_OUT="${DIR}/face_detection_yunet_2023mar.onnx"
YUNET_SHA256="8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"

SFACE_URL="https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"
SFACE_OUT="${DIR}/face_recognition_sface_2021dec.onnx"
SFACE_SHA256="0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"

echo "Downloading YuNet (face_detection_yunet_2023mar.onnx)..."
curl -fL --retry 3 -o "${YUNET_OUT}" "${YUNET_URL}"
ACTUAL_YUNET="$(sha256sum "${YUNET_OUT}" | awk '{print $1}')"
if [[ "${ACTUAL_YUNET}" != "${YUNET_SHA256}" ]]; then
  echo "ERROR: SHA-256 mismatch for face_detection_yunet_2023mar.onnx"
  echo "  expected: ${YUNET_SHA256}"
  echo "  actual:   ${ACTUAL_YUNET}"
  exit 1
fi
echo "Verified face_detection_yunet_2023mar.onnx (sha256=${ACTUAL_YUNET})"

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
