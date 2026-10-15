"""tools/bringup/check_mic.py - Hardware Bringup Check: Microphone
"""
import sys
import subprocess

def check_mic():
    print("[BRINGUP] Testing Audio Capture...")
    res = subprocess.run(["arecord", "-l"], capture_output=True, text=True)
    if "card" in res.stdout:
        print("[RESULT] Microphone/Capture Hardware: DETECTED")
        print(res.stdout.strip())
        return True
    else:
        print("[RESULT] Microphone: NOT DETECTED")
        return False

if __name__ == "__main__":
    check_mic()
