#!/bin/bash
set -e
echo "=== UNAME ==="
uname -a
echo "=== TEGRA RELEASE ==="
cat /etc/nv_tegra_release
echo "=== DEVICE TREE MODEL ==="
cat /proc/device-tree/model; echo ""
echo "=== MEMORY & STORAGE ==="
free -h
df -h /
echo "=== THERMAL SENSORS ==="
paste <(cat /sys/devices/virtual/thermal/thermal_zone*/type) <(cat /sys/devices/virtual/thermal/thermal_zone*/temp)
echo "=== USB PERIPHERALS ==="
lsusb
echo "=== VIDEO DEVICES ==="
ls -la /dev/video* 2>/dev/null || echo "None"
echo "=== AUDIO PLAYBACK ==="
aplay -l 2>/dev/null || echo "None"
echo "=== AUDIO CAPTURE ==="
arecord -l 2>/dev/null || echo "None"
echo "=== TTY PORTS ==="
ls -la /dev/ttyUSB* /dev/ttyACM* 2>/dev/null || echo "None"
echo "=== AI PACKAGES ==="
python3 -c "
for mod in ['torch', 'torchvision', 'tensorrt', 'onnx', 'onnxruntime', 'ultralytics', 'cv2', 'jtop']:
    try:
        m = __import__(mod)
        print(f'{mod}: {getattr(m, \"__version__\", \"installed\")}')
    except ImportError:
        print(f'{mod}: NOT INSTALLED')
"
