"""tools/bringup/check_camera.py - Hardware Bringup Check: Camera Sensor
"""
import sys
import time

def check_camera():
    print("[BRINGUP] Testing Camera Sensor...")
    try:
        import cv2
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            print("[RESULT] Camera: NOT DETECTED (No video device at /dev/video0)")
            return False
        ret, frame = cap.read()
        cap.release()
        if ret and frame is not None:
            print(f"[RESULT] Camera: PASS (Resolution: {frame.shape[1]}x{frame.shape[0]})")
            return True
        else:
            print("[RESULT] Camera: FAIL (Failed to grab frame)")
            return False
    except Exception as e:
        print(f"[RESULT] Camera: ERROR ({e})")
        return False

if __name__ == "__main__":
    check_camera()
