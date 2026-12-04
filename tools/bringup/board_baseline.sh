#!/usr/bin/env bash
# Run ON THE JETSON from /home/orin/sahay-stage3. Read-only: records what is installed, so any
# change made by venv installs can be diffed against it (Jetson rule 5).
#   bash tools/bringup/board_baseline.sh [label]      -> results/board_baseline_<UTC>[_label].txt
set -euo pipefail
cd "$(dirname "$0")/../.."
label="${1:-}"
out="results/board_baseline_$(date -u +%Y%m%d_%H%M)${label:+_$label}.txt"
mkdir -p results
{
  echo "# platform: jetson"
  echo "# utc: $(date -u +%FT%TZ)"
  echo "# uname: $(uname -a)"
  echo "# nv_tegra_release: $(head -1 /etc/nv_tegra_release 2>/dev/null || echo missing)"
  echo
  echo "## system python3 -m pip freeze (system + ~/.local site-packages)"
  /usr/bin/python3 -m pip freeze --disable-pip-version-check 2>/dev/null | LC_ALL=C sort
  echo
  echo "## venv .venv pip freeze --local (packages installed inside the venv only)"
  if [ -x .venv/bin/python ]; then
    .venv/bin/python -m pip freeze --local --disable-pip-version-check 2>/dev/null | LC_ALL=C sort
  else
    echo "(no venv yet)"
  fi
  echo
  echo "## dpkg -l | grep -Ei \"nvidia|tensorrt|cuda|opencv\""
  dpkg -l | grep -Ei "nvidia|tensorrt|cuda|opencv" | awk '{print $1, $2, $3, $4}' | LC_ALL=C sort
} > "$out"
echo "$out"
