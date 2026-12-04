#!/usr/bin/env bash
# Run ON THE LAB PC. Copies the committed tree of a git ref to the Jetson's Stage 3 folder.
# Only tracked files are sent (git archive): no models, datasets, logs or secrets. Board-only
# folders (.venv, models/*, data/, results written on the board, logs/) are left untouched.
# The old /home/orin/sahay copy is never touched.
#   tools/bringup/sync_to_board.sh [ref]          (default ref: HEAD)
set -euo pipefail
ref="${1:-HEAD}"
board="${SAHAY_BOARD:-orin@10.11.41.38}"
dest=/home/orin/sahay-stage3
cd "$(git rev-parse --show-toplevel)"
sha=$(git rev-parse --short "$ref")
git archive --format=tar "$ref" | ssh "$board" "mkdir -p $dest && tar -x -m -C $dest && echo $sha > $dest/.synced_commit"
echo "synced $ref ($sha) to $board:$dest"
