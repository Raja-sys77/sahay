"""tools/bringup/check_speaker.py - Hardware Bringup Check: Audio Speaker
"""
import sys
import subprocess

def check_speaker():
    print("[BRINGUP] Testing Audio Playback...")
    res = subprocess.run(["aplay", "-l"], capture_output=True, text=True)
    if "card" in res.stdout:
        print("[RESULT] Speaker/Playback Hardware: DETECTED")
        print(res.stdout.strip())
        return True
    else:
        print("[RESULT] Speaker: NOT DETECTED")
        return False

if __name__ == "__main__":
    check_speaker()
