"""tools/bringup/check_lidar.py - Hardware Bringup Check: Scanning LiDAR
"""
import glob

def check_lidar():
    print("[BRINGUP] Testing LiDAR serial ports...")
    ports = glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")
    if ports:
        print(f"[RESULT] LiDAR serial candidates found: {ports}")
        return True
    else:
        print("[RESULT] LiDAR: NOT DETECTED (No USB serial /dev/ttyUSB* or /dev/ttyACM* found)")
        return False

if __name__ == "__main__":
    check_lidar()
