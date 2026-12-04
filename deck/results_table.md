# SAHAY Stage 3 Quantified Results

Generated programmatically by `tools/make_results_table.py` strictly from `results/*.json`.

## Live Board Trials (Stage 3 §21.9)

| Parameter | Target | Measured | Variance | Status |
|---|---|---|---|---|
| Enrolled face recognised | >= 90% | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| Stranger flagged | >= 90% | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| Spill detected <= 5 s | >= 90% | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| False spill alerts on confounders | report | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| False spill alerts per hour, empty room | report | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| Detection -> prompt spoken (p95) | <= 2.0 s | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| Voice yes/no and commands, 1 m, fan | >= 90% | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| Gesture at 2.5 m | >= 90% | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| Actions on silence or 'no' | 0 | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| Lamp on after entry | <= 2 s | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| Override cuts outputs | <= 1 s | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| IR command accepted by AC | >= 95% | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| LiDAR presence, dark | >= 90% | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |
| End-to-end scenarios correct | 50/50 | NOT MEASURED (Jetson 10.11.58.25 offline) | - | NOT MEASURED |

## Offline Server & Model Verification Artifacts (`results/*.json`)

- **Spill Classifier Held-Out Test (`spill_cls_eval.json`, NVIDIA GeForce RTX 4090)**: accuracy = `91.08% (0.9108)`, macro F1 = `0.8833`, test samples = `370`
  - `liquid`: P=`0.9898`, R=`0.7698`, F1=`0.8661`, n=`126`
  - `object`: P=`0.6739`, R=`0.9688`, F1=`0.7949`, n=`64`
  - `shadow_light`: P=`0.9889`, R=`0.9889`, F1=`0.9889`, n=`180`
- **Spill Classifier Evening-Light Domain Shift (`spill_cls_eval.json`)**: accuracy = `88.11% (0.8811)`, macro F1 = `0.8580`, test samples = `370`
- **Spill ONNX Parity (`spill_onnx_verify.json`)**: status = `PASS` (`parity_passed=True`, `max_abs_diff=0.00015878677368164062`, `max_prob_abs_diff=6.5267086029052734e-06`, `argmax_agreement=1.0`, `test_samples_checked=370`, `ort_cpu_latency_ms` mean=`2.721 ms` / p95=`5.455 ms`)
- **YOLOX-Nano ONNX Verify (`person_onnx_verify.json`)**: status = `PASS` (`decode_mode=raw_grid_3549_strides_8_16_32`, `infer_mean=1.34 ms`, `infer_p95=1.368 ms`, cases=2/5 detected [sample_camera_frame=0, sample_person_messi=5, sample_face_lena=1, blank_black_frame=0, dark_low_light_frame=0])
- **YuNet + SFace ONNX Verify (`face_onnx_verify.json`)**: status = `PASS` (`self_cos=1.0`, `dim_85pct_cos=0.989466`, `cross_person_cos=0.126958`, `messi_filtered_by_face_min_px_60=True`, `negative_frames_all_zero=True`, `pipeline_smoke_ok=True`)
- **Vosk / Piper / Gesture Assets (`audio_gesture_assets_verify.json`)**: status = `PASS` (`assets_verified=5/5`, `vosk_vocab=[vosk-model-small-en-us-0.15.zip=33/36, vosk-model-small-en-in-0.4.zip=33/36]`)

## Baseline Engine Measurement Reference

- **YOLOX-Nano FP16 TensorRT Engine Only** (`bench/results_20261016_095308.json`, Jetson Orin Nano 25 W, Oct 2026): mean `3.048 ms`, p50 `3.048 ms`, p95 `3.063 ms`, throughput `357.81 QPS` (excludes camera capture and full pipeline).
