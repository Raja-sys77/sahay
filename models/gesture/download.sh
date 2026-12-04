#!/usr/bin/env bash
# Download and verify MediaPipe Gesture Recognizer task bundle (Spec §14.5)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

TASK_FILE="gesture_recognizer.task"
TASK_URL="https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task"
TASK_SHA256="97952348cf6a6a4915c2ea1496b4b37ebabc50cbbf80571435643c455f2b0482"

if [ ! -f "$TASK_FILE" ]; then
    echo "Downloading $TASK_FILE..."
    curl -fSL -o "$TASK_FILE" "$TASK_URL"
fi
echo "${TASK_SHA256}  ${TASK_FILE}" | sha256sum -c -

echo "MediaPipe gesture_recognizer.task ready under $DIR"
