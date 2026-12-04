"""board/runtime/main.py - SAHAY 6-process runtime launcher (§9.5-9.6, §11.3)"""

from __future__ import annotations
import argparse
import dataclasses
import faulthandler
import logging
import multiprocessing as mp
import os
import signal
import sys
from typing import Dict, List, Optional

from common.config import AllConfigs, ConfigValidationError, load_all_configs
from board.capture.frame_source import BoardLock, BoardLockError, DEFAULT_LOCK_PATH, DEFAULT_SHM_NAME
from board.runtime.procs import (
    run_audio,
    run_brain,
    run_capture,
    run_gesture,
    run_io,
    run_vision,
)

logger = logging.getLogger("sahay.runtime.main")


def _child_entry(target, args) -> None:
    """Entry point of every child process. Ctrl+C reaches the whole process group; only the
    parent may act on it and set stop_event."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    target(*args)


def launch_runtime(
    profile: str = "prod",
    config_dir: str = "config",
    no_gesture: bool = False,
    no_lidar: bool = False,
    no_esp32: bool = False,
    source: str = "camera",
    source_path: Optional[str] = None,
    audio_path: Optional[str] = None,
    loop_file: bool = False,
    person_backend: Optional[str] = None,
    lock_path: str = DEFAULT_LOCK_PATH,
    shm_name: str = DEFAULT_SHM_NAME,
    self_test_only: bool = False,
) -> int:
    """Validate configs, acquire BOARD_LOCK, spawn 6 processes, and supervise until signal."""
    try:
        cfg: AllConfigs = load_all_configs(profile=profile, config_dir=config_dir)
    except ConfigValidationError as exc:
        print(f"[CONFIG ERROR] {exc}", file=sys.stderr)
        return 2

    if person_backend and person_backend != cfg.vision.person.backend:
        # Explicit operator choice (e.g. a lab PC without TensorRT), never a silent fallback.
        logger.warning("person detector backend overridden on the command line: %s -> %s",
                       cfg.vision.person.backend, person_backend)
        cfg = dataclasses.replace(
            cfg, vision=dataclasses.replace(cfg.vision, person=dataclasses.replace(cfg.vision.person, backend=person_backend))
        )

    if self_test_only:
        print(f"Configs validated cleanly for profile={profile}")
        return 0

    lock = BoardLock(lock_path=lock_path, owner="runtime")
    try:
        lock.acquire()
    except BoardLockError as exc:
        print(f"[LOCK ERROR] {exc}", file=sys.stderr)
        return 3

    ctx = mp.get_context("spawn")
    stop_event = ctx.Event()
    audio_q = ctx.Queue(maxsize=64)
    events_q = ctx.Queue(maxsize=256)
    audio_cmd_q = ctx.Queue(maxsize=64)
    io_cmd_q = ctx.Queue(maxsize=64)
    gesture_cmd_q = ctx.Queue(maxsize=64)
    hmac_secret = os.urandom(32)

    expected_procs: List[str] = ["p_capture", "p_vision", "p_audio", "p_io"]
    if not no_gesture:
        expected_procs.append("p_gesture")

    specs = [
        (
            "p_brain",
            run_brain,
            (cfg, events_q, audio_cmd_q, io_cmd_q, gesture_cmd_q, hmac_secret, stop_event, expected_procs,
             "logs", not no_esp32),
        ),
        (
            "p_io",
            run_io,
            (cfg, events_q, io_cmd_q, hmac_secret, stop_event, not no_lidar, not no_esp32),
        ),
        (
            "p_capture",
            run_capture,
            (cfg, events_q, audio_q, stop_event, source, source_path, shm_name, audio_path, loop_file),
        ),
        (
            "p_audio",
            run_audio,
            (cfg, events_q, audio_q, audio_cmd_q, hmac_secret, stop_event),
        ),
        (
            "p_vision",
            run_vision,
            (cfg, events_q, stop_event, shm_name),
        ),
    ]
    if not no_gesture:
        specs.append(
            (
                "p_gesture",
                run_gesture,
                (cfg, events_q, gesture_cmd_q, hmac_secret, stop_event, shm_name),
            )
        )

    procs: Dict[str, mp.Process] = {}

    # The handler only records the signal. Calling stop_event.set() from it deadlocks when it
    # interrupts the main thread inside stop_event.wait() (seen on the Jetson, 2026-12-04).
    signals_seen: List[int] = []

    def _handle_sig(signum, _frame):
        signals_seen.append(signum)

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    try:
        for name, target, args in specs:
            p = ctx.Process(target=_child_entry, args=(target, args), name=name)
            p.start()
            procs[name] = p
            logger.info("Spawned %s (pid=%s)", name, p.pid)

        reported_exit: set = set()
        while not stop_event.is_set() and not signals_seen:
            stop_event.wait(0.5)
            if signals_seen:
                logger.info("Received signal %s; shutting down runtime", signals_seen[0])
                break
            for name, p in procs.items():
                if not p.is_alive() and not stop_event.is_set() and name not in reported_exit:
                    reported_exit.add(name)
                    logger.error(
                        "Child process %s exited (code=%s); SAHAY stays in SAFE-IDLE until restarted",
                        name,
                        p.exitcode,
                    )
    finally:
        stop_event.set()
        for name, p in procs.items():
            p.join(timeout=5.0)
            if p.is_alive():
                logger.warning("Terminating %s", name)
                p.terminate()
                p.join(timeout=1.0)
            if p.is_alive():
                p.kill()
        lock.release()

    return 0


def main(argv: Optional[List[str]] = None) -> int:
    # Diagnostics: `kill -USR1 <pid>` prints every thread's Python stack to stderr (no sudo needed).
    faulthandler.register(signal.SIGUSR1, all_threads=True)
    parser = argparse.ArgumentParser(description="SAHAY 6-Process Runtime")
    parser.add_argument("--profile", choices=["demo", "prod"], default="prod")
    parser.add_argument("--config-dir", default="config")
    parser.add_argument("--no-gesture", action="store_true")
    parser.add_argument("--no-lidar", action="store_true")
    parser.add_argument("--no-esp32", action="store_true",
                        help="run without the ESP32 hub (Phase 2): lamp/IR commands are logged as not executed")
    parser.add_argument("--source", choices=["camera", "file"], default="camera")
    parser.add_argument("--path", default=None)
    parser.add_argument("--audio-path", default=None, help="16 kHz mono WAV used instead of the microphone (lab tests)")
    parser.add_argument("--loop-file", action="store_true", help="replay --path from the start when it ends (lab tests)")
    parser.add_argument("--person-backend", choices=["tensorrt", "onnxruntime"], default=None,
                        help="override config/vision.yaml person.backend (logged); onnxruntime on a PC without TensorRT")
    parser.add_argument("--self-test-only", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s [%(levelname)s] %(message)s",
    )
    return launch_runtime(
        profile=args.profile,
        config_dir=args.config_dir,
        no_gesture=args.no_gesture,
        no_lidar=args.no_lidar,
        no_esp32=args.no_esp32,
        source=args.source,
        source_path=args.path,
        audio_path=args.audio_path,
        loop_file=args.loop_file,
        person_backend=args.person_backend,
        self_test_only=args.self_test_only,
    )


if __name__ == "__main__":
    sys.exit(main())
