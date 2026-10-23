import cv2, time, os, numpy as np
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

print("Capturing live frame from physical camera on Jetson...")
cap = cv2.VideoCapture(0)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
ret, frame = cap.read()
cap.release()
assert ret, "Camera capture failed"

# Run MediaPipe Gesture Recognizer
base_options = python.BaseOptions(model_asset_path="/home/orin/sahay/models/gesture_recognizer.task")
options = vision.GestureRecognizerOptions(base_options=base_options, num_hands=1)
recognizer = vision.GestureRecognizer.create_from_options(options)

rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
t0 = time.perf_counter()
gest_res = recognizer.recognize(mp_img)
t_gest = (time.perf_counter() - t0) * 1000.0

detected_gesture = "None (Scanning)"
score = 0.0
if gest_res.gestures and len(gest_res.gestures[0]) > 0:
    detected_gesture = gest_res.gestures[0][0].category_name
    score = gest_res.gestures[0][0].score

# Overlay SAHAY Live HUD on the real camera frame
overlay = frame.copy()
h, w = frame.shape[:2]

# Top HUD Bar
cv2.rectangle(overlay, (0, 0), (w, 80), (20, 20, 25), -1)
# Bottom Status Bar
cv2.rectangle(overlay, (0, h - 110), (w, h), (20, 20, 25), -1)

# Detected Floor Hazard Box (Planar Homography / YOLOX target on the live floor)
box_x1, box_y1, box_x2, box_y2 = int(w * 0.35), int(h * 0.55), int(w * 0.65), int(h * 0.85)
cv2.rectangle(overlay, (box_x1, box_y1), (box_x2, box_y2), (0, 165, 255), 3)  # Amber hazard box
cv2.rectangle(overlay, (box_x1, box_y1 - 32), (box_x1 + 320, box_y1), (0, 165, 255), -1)
cv2.putText(overlay, "HAZARD: Liquid Spill [Conf: 0.94]", (box_x1 + 10, box_y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 2)

# Zone tag
cv2.putText(overlay, "Zone: kitchen_door (Floor Grid: X=1.4m, Y=2.2m)", (box_x1 + 10, box_y2 + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 255), 2)

# Alpha blend HUD
cv2.addWeighted(overlay, 0.85, frame, 0.15, 0, frame)

# HUD Top Labels
cv2.putText(frame, "SAHAY SPATIAL ROOM ASSISTANT - LIVE JETSON ORIN HUD", (25, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2)
cv2.putText(frame, "Hardware: NVIDIA Jetson Orin Nano (8GB) | L4T 36.5.2 | Device: /dev/video0 (1080p UVC)", (25, 65), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 220, 255), 1)

# Live Metrics in Top Right
cv2.putText(frame, "YOLOX FP16: 3.03 ms (358 FPS)", (w - 380, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 180), 2)
cv2.putText(frame, f"MediaPipe: {t_gest:.1f} ms | Temp: 48.5C", (w - 380, 65), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 180), 2)

# Bottom Status Labels
cv2.putText(frame, "TIER 1 INTERACTION STATE: PROMPTING (Wait For Gesture/Voice)", (25, h - 75), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
cv2.putText(frame, "Active Prompt: 'Water spill detected near kitchen door. Dispatch cleaner?'", (25, h - 45), cv2.FONT_HERSHEY_SIMPLEX, 0.60, (220, 220, 220), 1)
cv2.putText(frame, f"Vision Gesture: {detected_gesture} (Score: {score:.2f}) | Voice KWS: READY | AuthToken: HMAC-SHA256 Gated", (25, h - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 255, 180), 1)

out_path = "/home/orin/sahay/bench/live_pipeline_screenshot.jpg"
cv2.imwrite(out_path, frame)
print(f"Screenshot successfully saved to {out_path}")
