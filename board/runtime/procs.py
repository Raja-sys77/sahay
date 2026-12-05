"""board/runtime/procs.py - Six spawned process entrypoints for SAHAY (§9.1-9.5)

Processes:
1. p_capture  (run_capture)
2. p_vision   (run_vision)  -> calls PersonDetector.process, FaceRecognizer.process, SpillDetector.process
3. p_gesture  (run_gesture)
4. p_audio    (run_audio)
5. p_io       (run_io)
6. p_brain    (run_brain)

Output processes (`p_io`, `p_audio`, `p_gesture`) receive the boot HMAC secret
at spawn time, verify single-use tokens in-process, and reject non-safe-idle
commands while in `safe_idle`.
"""

from __future__ import annotations
import logging
import os
import queue
import threading
import time
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

from common.config import AllConfigs, load_all_configs
from common.schemas import (
    TOKEN_REQUIRED_COMMANDS,
    make_command,
    make_event,
    validate_command,
    validate_event,
)
from board.actuation.authz import TokenAuthority
from board.audit.log import AuditLogger, daily_log_path
from board.brain.adapter import BrainAdapter
from board.capture.frame_source import DEFAULT_SHM_NAME, FrameSource
from board.capture.service import CaptureService
from board.runtime.livestate import LiveState, brain_view, write_json_atomic
from board.runtime.selftest import BOOT_CHECKS, BootSelfTest
from board.runtime.watchdog import Watchdog

logger = logging.getLogger("sahay.runtime.procs")


def _put_event(events_q: Any, msg: Dict[str, Any]) -> None:
    try:
        events_q.put_nowait(msg)
    except queue.Full:
        try:
            events_q.get_nowait()
        except queue.Empty:
            pass
        try:
            events_q.put_nowait(msg)
        except queue.Full:
            pass


def emit_heartbeat(events_q: Any, proc_name: str, seq: int, loop_hz: float) -> int:
    msg = make_event(
        "heartbeat",
        {"proc": proc_name, "loop_hz": round(max(0.0, loop_hz), 2)},
        source=proc_name,
        seq=seq,
    )
    _put_event(events_q, msg)
    return seq + 1


def emit_fault(events_q: Any, proc_name: str, seq: int, what: str, detail: str) -> int:
    msg = make_event(
        "fault",
        {"proc": proc_name, "what": what, "detail": detail},
        source=proc_name,
        seq=seq,
    )
    _put_event(events_q, msg)
    return seq + 1


def emit_self_test(events_q: Any, proc_name: str, seq: int, check: str, ok: bool, detail: str) -> int:
    """Report one boot self-test result (§9.5 step 4) to the brain."""
    msg = make_event(
        "self_test",
        {"proc": proc_name, "check": check, "ok": bool(ok), "detail": detail},
        source=proc_name,
        seq=seq,
    )
    _put_event(events_q, msg)
    return seq + 1


class _NoEsp32(Exception):
    """p_io was started with --no-esp32."""


VISION_WORKER_STALL_S = 5.0


def forward_module_faults(events_q: Any, modules: List[Any]) -> None:
    """Forward fault events a module queued internally (its other events arrive via process())."""
    for mod in modules:
        if mod is None or not hasattr(mod, "events"):
            continue
        for ev in mod.events():
            if ev.get("type") == "fault":
                _put_event(events_q, ev)


def report_init_failure(events_q: Any, proc_name: str, seq: int, exc: BaseException, checks: List[str]) -> int:
    """A module failed to import or start: report it loudly. The caller then returns, so the
    process stops heartbeating and the watchdog declares it dead (never a heartbeat-only zombie)."""
    detail = f"{type(exc).__name__}: {exc}"
    logger.error("%s failed to initialise: %s", proc_name, detail)
    seq = emit_fault(events_q, proc_name, seq, "init_failed", detail)
    for check in checks:
        seq = emit_self_test(events_q, proc_name, seq, check, False, detail)
    return seq


def verify_output_command(
    cmd: Any,
    auth: TokenAuthority,
    in_safe_idle: bool,
    now: Optional[float] = None,
) -> Tuple[bool, str, bool]:
    """Verify IPC command envelope, safe-idle policy, and single-use HMAC token.

    Returns (allowed, reason, new_safe_idle_state).
    """
    ok, reason = validate_command(cmd)
    if not ok:
        return False, f"invalid_command:{reason}", in_safe_idle

    ctype = cmd["type"]
    data = cmd["data"]
    t_now = time.time() if now is None else float(now)

    new_safe_idle = in_safe_idle
    if ctype == "ring":
        state = data.get("state")
        if state == "safe_idle":
            new_safe_idle = True
            return True, "safe_idle_ring", new_safe_idle
        if state == "idle" and in_safe_idle:
            new_safe_idle = False
        return True, "ok", new_safe_idle

    if in_safe_idle:
        is_safe_off = (
            (ctype == "lamp" and data.get("on") is False)
            or (ctype == "gesture_enable" and data.get("on") is False)
            or (ctype == "asr_mode" and data.get("mode") == "wake")
        )
        if not is_safe_off:
            return False, "rejected_in_safe_idle", new_safe_idle

    if ctype in TOKEN_REQUIRED_COMMANDS:
        tok = cmd.get("token")
        if not isinstance(tok, dict):
            return False, "missing_token", new_safe_idle
        if ctype == "lamp":
            expected_specific = "lamp_on" if data.get("on") else "lamp_off"
            allowed_actions = (expected_specific, "lamp")
            matched_action = tok.get("action")
            if matched_action not in allowed_actions:
                return False, "token_action_mismatch", new_safe_idle
            if not auth.verify_token_dict(tok, expected_action=str(matched_action), current_time=t_now):
                return False, "invalid_or_reused_token", new_safe_idle
        else:
            if not auth.verify_token_dict(tok, expected_action=ctype, current_time=t_now):
                return False, "invalid_or_reused_token", new_safe_idle

    return True, "ok", new_safe_idle


def run_capture(
    cfg: AllConfigs,
    events_q: Any,
    audio_q: Any,
    stop_event: Any,
    frame_mode: str = "camera",
    frame_path: Optional[str] = None,
    shm_name: str = DEFAULT_SHM_NAME,
    audio_path: Optional[str] = None,
    loop_file: bool = False,
) -> None:
    """Process p_capture main loop.

    audio_path: a 16 kHz mono WAV replayed at real time instead of the microphone (lab tests).
    loop_file: replay a video file from the start when it ends (lab tests)."""
    proc_name = "p_capture"
    hb_s = cfg.policy.timings.HEARTBEAT_S
    svc = CaptureService(
        {
            "frame_mode": frame_mode,
            "frame_path": frame_path,
            "audio_mode": "file" if audio_path else "device",
            "audio_path": audio_path,
            "loop_file": loop_file,
            "shm_name": shm_name,
            "acquire_lock": False,
            "enable_audio": bool(audio_path) or frame_mode == "camera",
            "camera": cfg.io.camera,
            "audio_in": cfg.io.audio_in,
        },
        audio_q=audio_q,
    )
    seq = 0
    try:
        svc.start()
        if svc.audio_failed:
            raise RuntimeError(f"microphone input failed to open: {cfg.io.audio_in.get('device')}")
    except Exception as exc:
        for ev in svc.events():
            _put_event(events_q, ev)
        report_init_failure(events_q, proc_name, seq, exc, ["frame"])
        svc.stop()
        return

    last_hb = time.monotonic()
    ticks = 0
    frame_reported = False
    fps = float(cfg.io.camera.get("fps", 30))
    step_dt = 1.0 / max(1.0, fps)

    try:
        while not stop_event.is_set():
            loop_start = time.monotonic()
            svc.step()
            for ev in svc.events():
                _put_event(events_q, ev)
            if not frame_reported and svc.frames_written > 0:
                frame_reported = True
                seq = emit_self_test(events_q, proc_name, seq, "frame", True, "first frame in shared memory")
            ticks += 1
            now = time.monotonic()
            if (now - last_hb) >= hb_s:
                hz = ticks / max(1e-3, now - last_hb)
                seq = emit_heartbeat(events_q, proc_name, seq, hz)
                ticks = 0
                last_hb = now
            # A camera read already blocks until the next frame: wait only for what is left of
            # the frame period, so the loop is not slowed to half the camera rate.
            stop_event.wait(max(0.0, step_dt - (time.monotonic() - loop_start)))
    except Exception as exc:
        logger.exception("%s crashed: %s", proc_name, exc)
        seq = emit_fault(events_q, proc_name, seq, "capture_exception", str(exc))
        if not frame_reported:
            emit_self_test(events_q, proc_name, seq, "frame", False, f"{type(exc).__name__}: {exc}")
    finally:
        svc.stop()


def run_vision(
    cfg: AllConfigs,
    events_q: Any,
    stop_event: Any,
    shm_name: str = DEFAULT_SHM_NAME,
    log_dir: str = "logs",
) -> None:
    """Process p_vision main loop wrapping PersonDetector, FaceRecognizer, SpillDetector."""
    proc_name = "p_vision"
    hb_s = cfg.policy.timings.HEARTBEAT_S
    seq = 0

    started: List[Any] = []
    try:
        from board.vision.person import PersonDetector
        from board.vision.face import FaceRecognizer
        from board.vision.spill.detector import SpillDetector

        person_det = PersonDetector(cfg)
        face_rec = FaceRecognizer(cfg)
        spill_det = SpillDetector(cfg, zones_cfg=cfg.zones)
        for mod in (person_det, face_rec, spill_det):
            started.append(mod)
            mod.start()
        # Each backend must be the one config asked for. PersonDetector raises on failure;
        # SpillDetector only queues a fault, so check it here.
        if person_det.backend != person_det.backend_choice:
            raise RuntimeError(
                f"person backend {person_det.backend!r} != configured {person_det.backend_choice!r}"
            )
        cls = spill_det.classifier
        if cls.enabled and cls._backend != cls.backend_choice:
            raise RuntimeError(
                f"spill classifier is enabled but its {cls.backend_choice} backend did not load"
            )
    except Exception as exc:
        # No heartbeat-only fallback: report, stop, let the watchdog see a dead process.
        forward_module_faults(events_q, started)
        report_init_failure(events_q, proc_name, seq, exc, ["engines_loaded"])
        for mod in started:
            mod.stop()
        return
    forward_module_faults(events_q, started)
    seq = emit_self_test(
        events_q,
        proc_name,
        seq,
        "engines_loaded",
        True,
        "person={} face={} spill_classifier={}".format(
            person_det.backend,
            os.path.basename(str(getattr(face_rec, "detector_used", None) or "loaded")),
            spill_det.classifier._backend if spill_det.classifier.enabled else "disabled in config",
        ),
    )

    frame_src: Optional[FrameSource] = None
    last_seq = 0
    last_hb = time.monotonic()
    ticks = 0

    person_dt = 1.0 / max(1.0, cfg.vision.person.PERSON_FPS)
    spill_dt = 1.0 / max(0.5, cfg.spill.SPILL_FPS)
    face_dt = max(0.2, cfg.vision.face.FACE_RECHECK_S)
    view_path = os.path.join(log_dir, "vision_view.json")

    # Face and floor checks (tens of ms each, on the CPU) run beside the person loop, always on
    # the newest frame, so person detection is never held up by them.
    latest: List[Any] = [None]
    fresh, done = threading.Event(), threading.Event()
    slow_progress = [time.monotonic()]
    slow_failure: List[BaseException] = []

    def _face_and_floor() -> None:
        last_face_ts = last_spill_ts = 0.0
        last_count = 0
        try:
            while not (stop_event.is_set() or done.is_set()):
                slow_progress[0] = time.monotonic()
                if not fresh.wait(0.05):
                    continue
                fresh.clear()
                frame, ts, boxes, zones = latest[0]
                now_mono = time.monotonic()
                # every face_dt (empty rooms too: it ends the visit), and at once when someone joins
                if (now_mono - last_face_ts) >= face_dt or len(boxes) > last_count:
                    last_face_ts, last_count = now_mono, len(boxes)
                    for fev in face_rec.process(frame, boxes, ts, person_zones=zones or None):
                        _put_event(events_q, fev)
                if (now_mono - last_spill_ts) >= spill_dt:
                    last_spill_ts = now_mono
                    for sev in spill_det.process(frame, boxes, ts):
                        _put_event(events_q, sev)
                forward_module_faults(events_q, [face_rec, spill_det])
        except BaseException as exc:  # handed to the main loop, which reports it and exits
            slow_failure.append(exc)

    worker = threading.Thread(target=_face_and_floor, name="face-and-floor", daemon=True)
    worker.start()

    try:
        while not stop_event.is_set():
            if slow_failure:
                raise slow_failure[0]
            if frame_src is None:
                try:
                    frame_src = FrameSource(mode="shared", shm_name=shm_name)
                except FileNotFoundError:
                    stop_event.wait(0.1)
                    now = time.monotonic()
                    if (now - last_hb) >= hb_s:
                        seq = emit_heartbeat(events_q, proc_name, seq, 0.0)
                        last_hb = now
                    continue

            frame, ts, fseq = frame_src.read()
            now_mono = time.monotonic()
            pause = 0.005
            if frame is not None and fseq != last_seq:
                last_seq = fseq
                person_events, person_boxes = person_det.process(frame, ts)
                person_zones: List[Optional[str]] = []
                for ev in person_events:
                    _put_event(events_q, ev)
                    if ev.get("type") == "person_present":
                        z = ev["data"].get("zone")
                        person_zones = [z] * len(person_boxes)
                latest[0] = (frame, ts, list(person_boxes), person_zones)
                fresh.set()
                # Boxes for the live video, every frame (the person_present event is only periodic).
                labels = face_rec.labels_for(person_boxes) if hasattr(face_rec, "labels_for") else []
                write_json_atomic(view_path, {"at": time.time(), "names": labels,
                                              "boxes": [[int(v) for v in b] for b in person_boxes]})
                forward_module_faults(events_q, [person_det])
                ticks += 1
                pause = max(0.002, person_dt - (time.monotonic() - now_mono))

            if (now_mono - last_hb) >= hb_s:
                hz = ticks / max(1e-3, now_mono - last_hb)
                # A stuck face or floor check must not hide behind the person loop's heartbeat.
                if now_mono - slow_progress[0] < VISION_WORKER_STALL_S:
                    seq = emit_heartbeat(events_q, proc_name, seq, hz)
                ticks = 0
                last_hb = now_mono

            stop_event.wait(pause)
    except Exception as exc:
        logger.exception("%s crashed: %s", proc_name, exc)
        forward_module_faults(events_q, [person_det, face_rec, spill_det])
        emit_fault(events_q, proc_name, seq, "vision_exception", str(exc))
    finally:
        done.set()
        worker.join(timeout=3.0)
        if frame_src is not None:
            frame_src.close()
        person_det.stop()
        face_rec.stop()
        spill_det.stop()


def run_gesture(
    cfg: AllConfigs,
    events_q: Any,
    gesture_cmd_q: Any,
    hmac_secret: bytes,
    stop_event: Any,
    shm_name: str = DEFAULT_SHM_NAME,
) -> None:
    """Process p_gesture main loop with consumer-side TokenAuthority verification."""
    proc_name = "p_gesture"
    hb_s = cfg.policy.timings.HEARTBEAT_S
    auth = TokenAuthority(secret_key=hmac_secret, default_ttl_s=cfg.policy.timings.TOKEN_TTL_S)
    in_safe_idle = True
    enabled = False
    seq = 0

    try:
        from board.interaction.gesture_live import GestureLive
        gesture_mod = GestureLive(cfg, source_mode="none")  # frames read by this loop
        gesture_mod.start()
        if hasattr(gesture_mod, "set_safe_idle"):
            gesture_mod.set_safe_idle(in_safe_idle)
    except Exception as exc:
        report_init_failure(events_q, proc_name, seq, exc, [])
        return

    frame_src: Optional[FrameSource] = None
    last_frame_seq = None
    last_hb = time.monotonic()
    ticks = 0

    try:
        while not stop_event.is_set():
            while True:
                try:
                    cmd = gesture_cmd_q.get_nowait()
                except queue.Empty:
                    break
                prev_safe_idle = in_safe_idle
                allowed, reason, in_safe_idle = verify_output_command(cmd, auth, in_safe_idle)
                if not allowed:
                    logger.warning("%s rejected command %s: %s", proc_name, cmd.get("type"), reason)
                    continue
                if in_safe_idle != prev_safe_idle:
                    if gesture_mod is not None and hasattr(gesture_mod, "set_safe_idle"):
                        gesture_mod.set_safe_idle(in_safe_idle)
                    if in_safe_idle:
                        enabled = False
                if cmd["type"] == "gesture_enable":
                    enabled = bool(cmd["data"].get("on", False))
                    if gesture_mod is not None:
                        if hasattr(gesture_mod, "handle_command"):
                            gesture_mod.handle_command(cmd)
                            if hasattr(gesture_mod, "events"):
                                for ev in gesture_mod.events():
                                    _put_event(events_q, ev)
                        elif hasattr(gesture_mod, "set_enabled"):
                            gesture_mod.set_enabled(enabled, prompt_start_ts=cmd.get("ts"))

            if enabled and gesture_mod is not None:
                if frame_src is None:
                    try:
                        frame_src = FrameSource(mode="shared", shm_name=shm_name)
                    except FileNotFoundError:
                        frame_src = None
                if frame_src is not None:
                    frame, ts, fseq = frame_src.read()
                    # Only a new camera frame counts: re-reading the same frame would let the
                    # GESTURE_STABLE_N filter accept a thumbs-up seen in fewer real frames.
                    if frame is not None and fseq != last_frame_seq:
                        last_frame_seq = fseq
                        if hasattr(gesture_mod, "process"):
                            evs = gesture_mod.process(frame, ts)
                        else:
                            gesture_mod.step()
                            evs = gesture_mod.events()
                        for ev in evs:
                            _put_event(events_q, ev)
                        ticks += 1

            now_mono = time.monotonic()
            if (now_mono - last_hb) >= hb_s:
                hz = ticks / max(1e-3, now_mono - last_hb)
                seq = emit_heartbeat(events_q, proc_name, seq, hz)
                ticks = 0
                last_hb = now_mono
            stop_event.wait(0.05)
    finally:
        if frame_src is not None:
            frame_src.close()
        if gesture_mod is not None:
            gesture_mod.stop()


def run_audio(
    cfg: AllConfigs,
    events_q: Any,
    audio_q: Any,
    audio_cmd_q: Any,
    hmac_secret: bytes,
    stop_event: Any,
) -> None:
    """Process p_audio main loop (ASR + TTS) with consumer-side TokenAuthority."""
    proc_name = "p_audio"
    hb_s = cfg.policy.timings.HEARTBEAT_S
    auth = TokenAuthority(secret_key=hmac_secret, default_ttl_s=cfg.policy.timings.TOKEN_TTL_S)
    in_safe_idle = True
    seq = 0

    started: List[Any] = []
    try:
        from board.audio.asr import ASREngine
        from board.audio.tts import TTSEngine
        asr_mod = ASREngine(cfg, source_mode="none")  # audio arrives on audio_q
        tts_mod = TTSEngine(cfg, on_playback=asr_mod.on_tts_playing)
        for mod in (asr_mod, tts_mod):
            started.append(mod)
            mod.start()
        if hasattr(tts_mod, "set_safe_idle"):
            tts_mod.set_safe_idle(in_safe_idle)
    except Exception as exc:
        report_init_failure(events_q, proc_name, seq, exc, ["vosk_loaded", "prompts_rendered"])
        for mod in started:
            mod.stop()
        return
    seq = emit_self_test(events_q, proc_name, seq, "vosk_loaded", True, str(cfg.audio.asr.model))
    missing_prompts = tts_mod.missing_static_prompts()
    seq = emit_self_test(
        events_q,
        proc_name,
        seq,
        "prompts_rendered",
        not missing_prompts,
        f"missing WAV for: {', '.join(missing_prompts)}" if missing_prompts else "all fixed-text prompts pre-rendered",
    )

    last_hb = time.monotonic()
    ticks = 0

    try:
        while not stop_event.is_set():
            while True:
                try:
                    cmd = audio_cmd_q.get_nowait()
                except queue.Empty:
                    break
                prev_safe_idle = in_safe_idle
                allowed, reason, in_safe_idle = verify_output_command(cmd, auth, in_safe_idle)
                if not allowed:
                    logger.warning("%s rejected command %s: %s", proc_name, cmd.get("type"), reason)
                    continue
                if tts_mod is not None and in_safe_idle != prev_safe_idle and hasattr(tts_mod, "set_safe_idle"):
                    tts_mod.set_safe_idle(in_safe_idle)
                if cmd["type"] == "asr_mode" and asr_mod is not None and hasattr(asr_mod, "set_mode"):
                    asr_mod.set_mode(cmd["data"]["mode"])
                elif cmd["type"] == "say" and tts_mod is not None:
                    if hasattr(tts_mod, "enqueue") and hasattr(tts_mod, "step"):
                        tts_mod.enqueue(cmd)
                    elif hasattr(tts_mod, "process"):
                        for ev in tts_mod.process(cmd):
                            _put_event(events_q, ev)
                    elif hasattr(tts_mod, "speak"):
                        res = tts_mod.speak(cmd["data"]["text"], prompt_id=cmd["data"].get("prompt_id"))
                        if isinstance(res, dict):
                            _put_event(events_q, res)

            if tts_mod is not None:
                if hasattr(tts_mod, "step"):
                    tts_mod.step()
                for ev in tts_mod.events():
                    _put_event(events_q, ev)

            tts_busy = bool(tts_mod is not None and hasattr(tts_mod, "is_playing") and tts_mod.is_playing())
            q_timeout = 0.02 if tts_busy else 0.05

            if asr_mod is not None:
                try:
                    ts, raw = audio_q.get(timeout=q_timeout)
                except queue.Empty:
                    raw = None
                    ts = 0.0
                if raw is not None:
                    import numpy as np
                    chunk = np.frombuffer(raw, dtype=np.int16)
                    if hasattr(asr_mod, "process"):
                        evs = asr_mod.process(chunk, float(ts))
                    else:
                        asr_mod.step()
                        evs = asr_mod.events()
                    for ev in evs:
                        _put_event(events_q, ev)
                    ticks += 1
            else:
                stop_event.wait(q_timeout)

            if tts_mod is not None:
                if hasattr(tts_mod, "step"):
                    tts_mod.step()
                for ev in tts_mod.events():
                    _put_event(events_q, ev)

            now_mono = time.monotonic()
            if (now_mono - last_hb) >= hb_s:
                hz = ticks / max(1e-3, now_mono - last_hb)
                seq = emit_heartbeat(events_q, proc_name, seq, hz)
                ticks = 0
                last_hb = now_mono
    finally:
        if asr_mod is not None:
            asr_mod.stop()
        if tts_mod is not None:
            tts_mod.stop()


def run_io(
    cfg: AllConfigs,
    events_q: Any,
    io_cmd_q: Any,
    hmac_secret: bytes,
    stop_event: Any,
    enable_lidar: bool = True,
    enable_esp32: bool = True,
    log_dir: str = "logs",
) -> None:
    """Process p_io main loop (ESP32 serial link + LiDAR) with TokenAuthority.

    enable_esp32=False (--no-esp32): no ESP32 is opened. Every verified lamp / ir_send command
    is answered with io_ack ok=False, err "device not connected", so the brain never records
    it as done."""
    proc_name = "p_io"
    hb_s = cfg.policy.timings.HEARTBEAT_S
    auth = TokenAuthority(secret_key=hmac_secret, default_ttl_s=cfg.policy.timings.TOKEN_TTL_S)
    in_safe_idle = True
    seq = 0

    esp_mod = None
    lidar_mod = None
    try:
        if not enable_esp32:
            raise _NoEsp32()
        from board.io.esp32_link import ESP32Link
        esp_mod = ESP32Link(cfg)
        esp_mod.start()
        if not esp_mod.is_open:
            raise RuntimeError(f"ESP32 serial port not open: {cfg.io.esp32.get('port')}")
        esp_mod.safe_idle = in_safe_idle  # flag only; no redundant serial write at startup
    except _NoEsp32:
        logger.warning("%s running without the ESP32 (--no-esp32): lamp/IR commands are not executed", proc_name)
    except Exception as exc:
        forward_module_faults(events_q, [esp_mod])  # esp32_open_failed detail
        report_init_failure(events_q, proc_name, seq, exc, ["esp32_pong"])
        if esp_mod is not None:
            esp_mod.stop()
        return
    if enable_lidar and cfg.io.lidar.get("enabled", True):
        try:
            from board.io.lidar import LidarProcessor
            lidar_mod = LidarProcessor(cfg)
            lidar_mod.start()
            if not lidar_mod.is_open:
                raise RuntimeError(f"LiDAR port not open: {cfg.io.lidar.get('port')} (use --no-lidar to run without it)")
        except Exception as exc:
            forward_module_faults(events_q, [lidar_mod])  # lidar_open_failed detail
            report_init_failure(events_q, proc_name, seq, exc, [])
            if lidar_mod is not None:
                lidar_mod.stop()
            if esp_mod is not None:
                esp_mod.stop()
            return
    pong_reported = False
    last_view = 0.0

    last_hb = time.monotonic()
    ticks = 0

    try:
        while not stop_event.is_set():
            while True:
                try:
                    cmd = io_cmd_q.get_nowait()
                except queue.Empty:
                    break
                prev_safe_idle = in_safe_idle
                allowed, reason, in_safe_idle = verify_output_command(cmd, auth, in_safe_idle)
                if not allowed:
                    logger.warning("%s rejected command %s: %s", proc_name, cmd.get("type"), reason)
                    continue
                if esp_mod is None and cmd.get("type") in {"lamp", "ir_send"}:
                    logger.info("%s: %s not executed, device not connected", proc_name, cmd.get("type"))
                    _put_event(events_q, make_event(
                        "io_ack",
                        {"cmd": cmd["type"], "ok": False, "cmd_id": int(cmd.get("cmd_id", 0)),
                         "err": "device not connected"},
                        source=proc_name,
                        seq=seq,
                    ))
                    seq += 1
                if esp_mod is not None:
                    if in_safe_idle != prev_safe_idle and hasattr(esp_mod, "set_safe_idle"):
                        esp_mod.set_safe_idle(in_safe_idle)
                    if hasattr(esp_mod, "execute_command"):
                        esp_mod.execute_command(cmd)
                    elif hasattr(esp_mod, "handle_command"):
                        esp_mod.handle_command(cmd)

            if esp_mod is not None:
                esp_mod.step()
                for ev in esp_mod.events():
                    _put_event(events_q, ev)
                if not pong_reported and esp_mod.last_pong_ts > 0.0:
                    pong_reported = True
                    seq = emit_self_test(events_q, proc_name, seq, "esp32_pong", True, "ESP32 answered ping")
            if lidar_mod is not None:
                lidar_mod.step()
                for ev in lidar_mod.events():
                    _put_event(events_q, ev)
                if time.monotonic() - last_view >= 0.25:  # display only, for the web app
                    last_view = time.monotonic()
                    lv = lidar_mod.view()
                    if lv is not None:
                        lv["at"] = time.time()
                        write_json_atomic(os.path.join(log_dir, "lidar_view.json"), lv)
            ticks += 1

            now_mono = time.monotonic()
            if (now_mono - last_hb) >= hb_s:
                hz = ticks / max(1e-3, now_mono - last_hb)
                seq = emit_heartbeat(events_q, proc_name, seq, hz)
                ticks = 0
                last_hb = now_mono
            stop_event.wait(0.05)
    finally:
        if esp_mod is not None:
            esp_mod.stop()
        if lidar_mod is not None:
            lidar_mod.stop()


def run_brain(
    cfg: AllConfigs,
    events_q: Any,
    audio_cmd_q: Any,
    io_cmd_q: Any,
    gesture_cmd_q: Any,
    hmac_secret: bytes,
    stop_event: Any,
    expected_procs: Optional[List[str]] = None,
    log_dir: str = "logs",
    esp32_connected: bool = True,
) -> None:
    """Process p_brain main loop running BrainAdapter + Watchdog.

    esp32_connected=False (--no-esp32): the esp32_pong boot check is not required (logged as
    skipped) and no ESP32 event can clear an ESP32 fault."""
    auth = TokenAuthority(secret_key=hmac_secret, default_ttl_s=cfg.policy.timings.TOKEN_TTL_S)
    audit = AuditLogger(daily_log_path(log_dir))
    audit.rotate_old_logs(retention_days=30)

    adapter = BrainAdapter(
        policy_cfg=cfg.policy,
        zones_cfg=cfg.zones,
        prompts_cfg=cfg.prompts,
        audit_logger=audit,
        token_authority=auth,
        audio_cmd_q=audio_cmd_q,
        io_cmd_q=io_cmd_q,
        gesture_cmd_q=gesture_cmd_q,
        conflict_window_s=cfg.policy.timings.CONFLICT_WINDOW_S,
        boot_stable=False,
        esp32_connected=esp32_connected,
    )

    orig_send_ring = adapter._send_ring

    def _broadcast_ring(state: str) -> None:
        orig_send_ring(state)
        if state in {"safe_idle", "idle"}:
            for q in (audio_cmd_q, gesture_cmd_q):
                if q is None:
                    continue
                sync_cmd = make_command(
                    "ring",
                    {"state": state},
                    cmd_id=adapter._next_cmd_id(),
                    ts=adapter._wall_clock(),
                )
                try:
                    q.put_nowait(sync_cmd)
                except queue.Full:
                    logger.warning("Command queue full; dropping ring sync (%s)", state)

    adapter._send_ring = _broadcast_ring  # type: ignore[method-assign]

    # Local picture for webapp/server.py; it only observes.
    live = LiveState(log_dir, cfg.policy.profile)
    orig_enqueue = adapter._enqueue

    def _observed_enqueue(target_q: Any, cmd: Any) -> None:
        orig_enqueue(target_q, cmd)
        live.on_command(cmd)

    adapter._enqueue = _observed_enqueue  # type: ignore[method-assign]

    t_boot = time.monotonic()
    watched = expected_procs or ["p_capture", "p_vision", "p_audio", "p_io", "p_gesture"]
    wd = Watchdog(watched, dead_after_s=cfg.policy.timings.DEAD_AFTER_S, start_time=t_boot)

    # Boot in SAFE-IDLE until every self-test check passed and T_BOOT_STABLE passes with
    # all processes alive (§9.4-9.5).
    boot = BootSelfTest(required=[c for c in BOOT_CHECKS if esp32_connected or c != "esp32_pong"])
    if not esp32_connected:
        audit.log_dict({"ts": time.time(), "event": "boot_check_skipped", "check": "esp32_pong",
                        "reason": "device not connected (--no-esp32)"})
    boot_waiting_logged = False
    heartbeat_seen: set = set()
    adapter.context.enter_safe_idle("booting", now=t_boot)
    adapter._send_ring("safe_idle")
    last_wd_check = t_boot
    # Heartbeats are timestamped when the brain receives them. If the brain loop itself stalls
    # (slow disk on the audit fsync, CPU starvation), healthy processes' heartbeats wait in the
    # queue and would look stale. After a brain gap longer than half of DEAD_AFTER_S, the
    # watchdog waits that long again so the backlog is read before anyone is declared dead.
    stall_s = cfg.policy.timings.DEAD_AFTER_S / 2.0
    # Requests from the web app (board/runtime/operator_inbox.py) become ordinary events here.
    from board.runtime import operator_inbox

    operator_events: deque = deque()
    last_inbox_check = t_boot
    last_loop_mono = t_boot
    wd_grace_until = t_boot
    announced_ready = False

    try:
        while not stop_event.is_set():
            if time.monotonic() - last_inbox_check >= 0.25:
                last_inbox_check = time.monotonic()
                for _name, req in operator_inbox.drain(log_dir):
                    op_event, op_audit = operator_inbox.to_event(req, cfg.commands)
                    audit.log_dict(op_audit)
                    if op_event is not None:
                        operator_events.append(op_event)
            if operator_events:
                msg = operator_events.popleft()
            else:
                try:
                    msg = events_q.get(timeout=0.1)
                except queue.Empty:
                    msg = None

            now_mono = time.monotonic()
            loop_gap = now_mono - last_loop_mono
            last_loop_mono = now_mono
            if loop_gap > stall_s:
                wd_grace_until = now_mono + stall_s
                logger.warning("brain loop stalled %.2f s; watchdog waits for the queued heartbeats", loop_gap)
                audit.log_dict({"ts": time.time(), "event": "brain_stall", "seconds": round(loop_gap, 3)})
            if msg is not None:
                if msg.get("type") == "heartbeat" and isinstance(msg.get("data"), dict):
                    proc = msg["data"].get("proc", "")
                    hz = float(msg["data"].get("loop_hz", 0.0))
                    wd.record_heartbeat(proc, timestamp=now_mono, loop_hz=hz)
                    heartbeat_seen.add(proc)
                elif msg.get("type") == "self_test" and validate_event(msg)[0]:
                    data = msg["data"]
                    if not boot.accepts(data):
                        logger.warning("Ignoring self_test %s from %s (unknown check or wrong process)",
                                       data["check"], data["proc"])
                        audit.log_dict({"ts": time.time(), "event": "bad_self_test", "check": data["check"],
                                        "proc": data["proc"]})
                    elif boot.record(data, now=now_mono):
                        audit.log_dict({
                            "ts": time.time(),
                            "event": "boot_check",
                            "check": data["check"],
                            "ok": data["ok"],
                            "proc": data["proc"],
                            "detail": data["detail"],
                        })
                        if not data["ok"]:
                            # A failed check is final until restart (record() keeps it failed).
                            logger.error("Boot self-test failed: %s (%s)", data["check"], data["detail"])
                            adapter.enter_safe_idle(f"self_test_failed:{data['check']}", now=now_mono)
                live.on_event(msg)  # first, so what was heard is listed before SAHAY's reply to it
                adapter.handle_event(msg, now=now_mono)

            if (now_mono - last_wd_check) >= 0.5 and now_mono >= wd_grace_until:
                last_wd_check = now_mono
                # A process that has never sent a heartbeat is still loading its models (TensorRT,
                # Vosk and MediaPipe take longer than DEAD_AFTER_S, and some own no boot check, so
                # the self-test can pass first). SAFE-IDLE holds until every process has been heard;
                # only after BOOT_LOAD_MAX_S is a silent one declared dead.
                load_over = boot.passed and (now_mono - t_boot) > cfg.policy.timings.BOOT_LOAD_MAX_S
                dead = [
                    p for p in wd.dead_procs(current_time=now_mono)
                    if p in heartbeat_seen or load_over
                ]
                if dead:
                    cause = f"watchdog_dead:{','.join(dead)}"
                    if not adapter.context.safe_idle or adapter.context.safe_idle_cause != cause:
                        logger.error("Watchdog declared dead processes: %s", dead)
                        adapter.enter_safe_idle(cause, now=now_mono)
                elif adapter.context.safe_idle and adapter.context.safe_idle_cause == "booting" and not boot.passed:
                    stable_s = cfg.policy.timings.T_BOOT_STABLE
                    if not boot_waiting_logged and (now_mono - adapter.context.boot_start_s) >= stable_s:
                        boot_waiting_logged = True
                        logger.warning("Still in boot SAFE-IDLE; self-test pending: %s", boot.pending)
                        audit.log_dict({"ts": time.time(), "event": "boot_waiting", "pending": boot.pending})

            # SAFE-IDLE may only clear once the boot self-test passed and every watched process
            # has sent a real heartbeat (§9.5); the T_BOOT_STABLE window is timed in BrainContext.
            all_alive = (
                wd.all_alive(current_time=now_mono)
                and boot.passed
                and all(p in heartbeat_seen for p in watched)
            )
            was_safe_idle = adapter.context.safe_idle
            adapter.tick(now=now_mono, all_procs_alive=all_alive)
            live.write(lambda: brain_view(adapter, boot))
            if was_safe_idle and not adapter.context.safe_idle:
                if not announced_ready and cfg.policy.features.boot_announce:
                    announced_ready = True
                    adapter._send_say(
                        adapter.prompts.render("ready"),
                        prompt_id="ready",
                        plan_id="pln_boot_ready",
                        tier=3,
                        now=now_mono,
                    )
    finally:
        # Clean shutdown (§9.6): lamp off, ring idle
        now_mono = time.monotonic()
        adapter._send_lamp(False, plan_id="pln_shutdown", tier=2, now=now_mono)
        adapter._send_gesture_enable(False, plan_id="pln_shutdown", tier=2, now=now_mono)
        adapter._send_ring("idle")
        audit.log_dict({
            "ts": time.time(),
            "event": "shutdown",
            "profile": cfg.policy.profile,
        })
        live.write(lambda: brain_view(adapter, boot), running=False, force=True)
