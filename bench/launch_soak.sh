#!/bin/bash
# 60-minute detached soak with tegrastats logging
SOAK_LOG="/home/orin/sahay/bench/tegrastats_soak.log"
ENGINE="/home/orin/sahay/models/yolox_nano_fp16.engine"

echo "Launching tegrastats logging to $SOAK_LOG..."
echo "orin" | sudo -S tegrastats --interval 1000 > "$SOAK_LOG" 2>&1 &
TEGRA_PID=$!

echo "Starting 60-minute loop of YOLOX inference..."
# 3600 seconds = 60 minutes. timeout 3900 wrapper.
timeout 3900 bash -c "
  END=\$((SECONDS + 3600))
  while [ \$SECONDS -lt \$END ]; do
    /usr/src/tensorrt/bin/trtexec --loadEngine=$ENGINE --iterations=500 --duration=0 > /dev/null 2>&1
    sleep 0.1
  done
"
echo "Soak loop completed. Stopping tegrastats PID $TEGRA_PID..."
echo "orin" | sudo -S kill $TEGRA_PID
