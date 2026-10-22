# Architecture & Parallel Run Decisions (`coordination/DECISIONS.md`)

This log records autonomous decisions made by the team under the Standing Autonomy Grant.

| Decision ID | What was decided | Why (Rationale) | Alternatives considered |
|---|---|---|---|
| **DEC-001** | Use stdlib `multiprocessing` for Worker A runtime core | ZeroMQ (`pyzmq`) is not installed on the board (`ImportError`), while stdlib `multiprocessing` (Queues, Events, Pipes) is robust, deterministic, zero-dependency, and works across host and Jetson Linux. | Install pyzmq via pip (blocked by no-pip-without-clearing rule); IPC over raw domain sockets (more complex boilerplate). |
| **DEC-002** | Select YOLOX-Nano (Apache-2.0) as permanent detector | Pretrained YOLOv8n is AGPL-3.0 which violates Standing Rule §10. YOLOX-Nano is permissively licensed under Apache-2.0 for code and weights, achieving 3.05 ms P95 latency on TensorRT FP16 on the board. | YOLOv8n (AGPL-3.0); MobileNet-SSD (lower accuracy); YOLOv7 (GPL). |
| **DEC-003** | Use unprivileged sysfs thermal and clock reading for B4/B5 | Board Operator and bench harness must never write sudo passwords into scripts or logs. `/sys/devices/virtual/thermal/` and `/sys/devices/system/cpu/` are readable without root privileges. | Running `sudo tegrastats` with plaintext password (violates credential security rules). |
| **DEC-004** | Use synthetic/recorded audio inputs for Worker B KWS and TTS | Physical USB microphone and speaker are not connected (`NOT DETECTED`). Adapters test audio buffer pipelines and latency on synthetic 16 kHz WAV fixtures. | Waiting for physical audio hardware (would block Phase 5/7 software completion). |
