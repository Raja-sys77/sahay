# Face Detection & Recognition Model Licenses & Provenance

## 1. YuNet Face Detector (`face_detection_yunet_2022mar.onnx`)
- **Upstream Repository**: https://github.com/opencv/opencv_zoo/tree/c97242ce7f2a554e288b50eabd9f5df957e78801/models/face_detection_yunet
- **Download URL** (pinned to commit `c97242c`, the last change to the file; it was removed from `main` in `f12e127`, 2023-06-06): https://media.githubusercontent.com/media/opencv/opencv_zoo/c97242ce7f2a554e288b50eabd9f5df957e78801/models/face_detection_yunet/face_detection_yunet_2022mar.onnx
- **SHA-256**: `50ef07f702a31741ca46a4c0d947773b64143b9362780237bf0d427d6c79bab7`
- **Size**: 345,478 bytes
- **License**: MIT. The `LICENSE` file in that folder (identical at the pinned commit and on `main`, read 2026-12-04) begins: "MIT License / Copyright (c) 2020 Shiqi Yu" and grants permission "to use, copy, modify, merge, publish, distribute, sublicense, and/or sell" copies, provided the copyright and permission notice are kept.
- **Why 2022mar and not 2023mar** (spec §17 names 2023mar): on the Jetson (JetPack 6.2, system OpenCV 4.5.4, which we must not upgrade), `cv2.FaceDetectorYN.create` with `face_detection_yunet_2023mar.onnx` fails with `eltwise_layer.cpp:247: (-215:Assertion failed) inputs[vecIdx][j] == inputs[i][j]` at 640x480, and also fails at 640x640. `face_detection_yunet_2022mar.onnx` loads and runs `detect()` at 320x240, 640x480 and 1280x720 on the same board, but raises when a crop side is 62 px or less, so `vision.yaml` sets `DET_MIN_INPUT_PX: 64` and smaller crops are skipped. Raw output: `results/face_model_compat_20261204_0622.json` (platform jetson, cv2 4.5.4 from `/usr/lib/python3/dist-packages`). Detection quality on live faces is NOT MEASURED yet. `results/face_onnx_verify.json` (2023mar, OpenCV 5.0.0, server) describes the model we no longer use on the board.

## 2. SFace Face Recognition (`face_recognition_sface_2021dec.onnx`)
- **Upstream Repository**: https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface
- **Download URL**: https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx
- **SHA-256**: `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79`
- **Size**: 38,696,353 bytes (~36.9 MB; excluded from git via `*.onnx` in `.gitignore`)
- **License**: Apache License 2.0 (`Apache-2.0`)
- **Attribution**: OpenCV Zoo / Zhong et al. (SFace: Sigmoid-Constrained Hypersphere Loss for Robust Face Recognition)
- **Terms Summary**: Permissive commercial and competition use permitted under Apache-2.0 with attribution and license notice retention.
