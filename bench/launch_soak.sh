#!/bin/bash
# 60-minute detached soak with unprivileged sysfs logging (No sudo credentials)
SOAK_LOG="bench/thermal_soak.csv"
ENGINE="models/yolox_nano_fp16.engine"

echo "timestamp_s,gpu_temp_c,cpu_temp_c" > "$SOAK_LOG"

# Background sysfs logger
(
  END=$((SECONDS + 3600))
  while [ $SECONDS -lt $END ]; do
    GPU_TEMP=$(cat /sys/devices/virtual/thermal/thermal_zone1/temp 2>/dev/null || echo 0)
    CPU_TEMP=$(cat /sys/devices/virtual/thermal/thermal_zone0/temp 2>/dev/null || echo 0)
    echo "$SECONDS,$((GPU_TEMP/1000)),$((CPU_TEMP/1000))" >> "$SOAK_LOG"
    sleep 1
  done
) &
LOGGER_PID=$!

echo "Starting 60-minute loop of YOLOX inference..."
# 3600 seconds = 60 minutes. timeout 3900 wrapper.
timeout 3900 bash -c "
  END=\$((SECONDS + 3600))
  while [ \$SECONDS -lt \$END ]; do
    /usr/src/tensorrt/bin/trtexec --loadEngine=$ENGINE --iterations=500 --duration=0 > /dev/null 2>&1
    sleep 0.1
  done
"
echo "Soak loop completed. Stopping logger PID $LOGGER_PID..."
kill $LOGGER_PID 2>/dev/null || true
