#!/usr/bin/env python3
"""tools/lab_check.py - run SAHAY's real perception modules on recorded files, without a board.

    .venv/bin/python tools/lab_check.py person  IMAGE_OR_VIDEO [...]
    .venv/bin/python tools/lab_check.py face    IMAGE [...]
    .venv/bin/python tools/lab_check.py gesture IMAGE [...]
    .venv/bin/python tools/lab_check.py voice   --say "sa hay lights on" --say yes ...   (Piper speaks, Vosk listens)
    .venv/bin/python tools/lab_check.py voice   WAV [...] --mode command|confirm

Each run writes results/lab_check_<stack>_<UTC>.json with "platform" ("lab-pc" off the board,
"jetson" on it), the input files and what the module returned. These check that the code paths
work on real data; they are not the spec §21 trials, which run on the board in the demo room.
Person detection uses the backend from config/vision.yaml unless --person-backend is given
(onnxruntime on a PC without TensorRT; recorded in the results file).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import platform as pyplatform
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from common.config import load_all_configs  # noqa: E402


def _platform() -> str:
    return "jetson" if os.path.exists("/etc/nv_tegra_release") else "lab-pc"


def _git() -> str:
    try:
        return subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def _write(stack: str, body: Dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"lab_check_{stack}_{time.strftime('%Y%m%d_%H%M%S', time.gmtime())}.json"
    doc = {"check": f"lab_check_{stack}", "platform": _platform(), "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "host": pyplatform.node(), "machine": pyplatform.machine(), "git_commit": _git(), **body}
    path.write_text(json.dumps(doc, indent=2, default=str))
    return path


def _cfg(person_backend: Optional[str]):
    cfg = load_all_configs("demo", str(ROOT / "config"))
    if person_backend:
        cfg = dataclasses.replace(cfg, vision=dataclasses.replace(
            cfg.vision, person=dataclasses.replace(cfg.vision.person, backend=person_backend)))
    return cfg


def _frames(path: str, max_frames: int):
    p = Path(path)
    if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp"):
        img = cv2.imread(str(p))
        if img is None:
            raise FileNotFoundError(path)
        h, w = img.shape[:2]
        if max(h, w) > 960:  # photos are scaled to roughly the runtime's camera size
            k = 960.0 / max(h, w)
            img = cv2.resize(img, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
        yield img
        return
    cap = cv2.VideoCapture(str(p))
    n = 0
    while n < max_frames:
        ok, frame = cap.read()
        if not ok:
            break
        n += 1
        yield frame
    cap.release()


# --------------------------------------------------------------------------- person / face
def check_person(files: List[str], person_backend: Optional[str], max_frames: int) -> Dict[str, Any]:
    from board.vision.person import PersonDetector

    cfg = _cfg(person_backend)
    det = PersonDetector(cfg)
    det.start()
    out = []
    for f in files:
        counts, ms = [], []
        for frame in _frames(f, max_frames):
            t0 = time.perf_counter()
            _events, boxes = det.process(frame, time.time())
            ms.append((time.perf_counter() - t0) * 1000.0)
            counts.append(len(boxes))
        out.append({"file": f, "frames": len(counts), "people_per_frame": counts if len(counts) <= 20 else None,
                    "frames_with_people": sum(1 for c in counts if c), "max_people": max(counts or [0]),
                    "ms_per_frame_p50": round(float(np.median(ms)), 2) if ms else None})
    backend = det.backend
    det.stop()
    return {"backend": backend, "conf_threshold": cfg.vision.person.PERSON_CONF, "inputs": out}


def check_face(files: List[str], person_backend: Optional[str], enroll: List[str]) -> Dict[str, Any]:
    """Recognise faces in `files`. With --enroll, first build an in-memory gallery entry from
    those photos with tools/enroll_face.py's own embedding code (nothing is written to disk)."""
    from board.vision.face import FaceRecognizer, average_enroll_embeddings
    from board.vision.person import PersonDetector
    from tools.enroll_face import _extract_high_conf_embedding

    cfg = _cfg(person_backend)
    det, rec = PersonDetector(cfg), FaceRecognizer(cfg)
    det.start()
    rec.start()
    enrolled_from = []
    if enroll:
        vecs = []
        for f in enroll:
            vec, _box, score = _extract_high_conf_embedding(next(_frames(f, 1)), rec._detector, rec._recognizer)
            enrolled_from.append({"file": f, "used": vec is not None, "det_score": round(score, 3)})
            if vec is not None:
                vecs.append(vec)
        if not vecs:
            raise SystemExit("no usable face in the --enroll photos")
        # Real enrolment uses 10 camera frames and drops the 2 least typical; from a few photos
        # every one is kept (recorded as enroll_drop_farthest in the results file).
        drop = 2 if len(vecs) > 4 else 0
        rec.gallery = [{"id": "lab_person", "name": "lab person", "role": "resident",
                        "embedding": average_enroll_embeddings(vecs, drop_farthest=drop)}]
        enrolled_from.append({"enroll_drop_farthest": drop})
    out = []
    for f in files:
        rec.reset_state()  # each photo is a separate visit
        frame = next(_frames(f, 1))
        _ev, boxes = det.process(frame, time.time())
        results = []
        for i in range(max(1, cfg.vision.face.FACE_MAX_CHECKS if hasattr(cfg.vision.face, "FACE_MAX_CHECKS") else 3)):
            evs = rec.process(frame, boxes, time.time() + i)
            results += [e["data"] for e in evs if e["type"] == "face_result"]
            if results:
                break
        out.append({"file": f, "person_boxes": [list(map(int, b)) for b in boxes], "face_results": results,
                    "faults": [e["data"] for e in rec.events() if e.get("type") == "fault"]})
    used = rec.detector_used
    det.stop()
    rec.stop()
    return {"face_detector_used": used, "enrolled_from": enrolled_from, "gallery_size": len(rec.gallery), "face_thresh": cfg.vision.face.FACE_THRESH, "inputs": out}


# --------------------------------------------------------------------------- gesture
def check_gesture(files: List[str]) -> Dict[str, Any]:
    from board.interaction.gesture_live import GestureLive

    cfg = _cfg(None)
    out = []
    for f in files:
        g = GestureLive(cfg, source_mode="none")
        g.start()
        g.set_safe_idle(False)
        g.set_enabled(True, prompt_start_ts=0.0)
        frame = next(_frames(f, 1))
        t0 = time.time()
        events = []
        # The same photo shown for STABLE_N + 2 frames, 100 ms apart, as a still hand would be.
        for i in range(g.stable_n + 2):
            events += g.process(frame, t0 + 0.1 * i)
        rgb = g._resize_bgr_to_rgb(frame)
        raw = g._recognizer.recognize_for_video(g._mp.Image(image_format=g._mp.ImageFormat.SRGB, data=rgb),
                                                int((t0 + 10) * 1000))
        top = raw.gestures[0][0] if raw.gestures and raw.gestures[0] else None
        out.append({"file": f, "mediapipe_label": getattr(top, "category_name", None),
                    "mediapipe_score": round(float(getattr(top, "score", 0.0)), 3) if top else None,
                    "confirm_inputs": [e["data"] for e in events]})
        g.stop()
    return {"stable_n": cfg.audio.gesture.GESTURE_STABLE_N if hasattr(cfg.audio, "gesture") else None, "inputs": out}


# --------------------------------------------------------------------------- voice
def _piper_wav(text: str, folder: Path) -> Path:
    """Speak text with the project's Piper voice and convert to 16 kHz mono 16-bit."""
    from board.audio.tts import TTSEngine

    tts = TTSEngine(load_all_configs("demo", str(ROOT / "config")))
    raw = folder / f"raw_{abs(hash(text))}.wav"
    tts._synthesize_to_wav(text, raw)
    with wave.open(str(raw), "rb") as wf:
        rate, data = wf.getframerate(), np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    n_out = int(len(data) * 16000 / rate)
    resampled = np.interp(np.linspace(0, len(data) - 1, n_out), np.arange(len(data)), data.astype(np.float32))
    pad = np.zeros(8000, dtype=np.int16)  # 0.5 s silence each side, like a pause in speech
    pcm = np.concatenate([pad, resampled.astype(np.int16), pad])
    out = folder / f"utt_{abs(hash(text))}.wav"
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(pcm.tobytes())
    return out


def check_voice(wavs: List[str], says: List[str], mode: str) -> Dict[str, Any]:
    from board.audio.asr import ASREngine, _run_wav_file

    cfg = _cfg(None)
    tmp = Path(tempfile.mkdtemp(prefix="sahay_voice_"))
    items = [(w, None) for w in wavs] + [(str(_piper_wav(t, tmp)), t) for t in says]
    out = []
    for wav, spoken in items:
        asr = ASREngine(cfg, source_mode="none")
        if mode == "confirm":
            asr.mode = "confirm"
        evs = _run_wav_file(asr, wav)
        heard = [e["data"] for e in evs if e["type"] in ("voice_command", "confirm_input")]
        out.append({"input": spoken and f"Piper TTS: {spoken!r}" or wav, "mode": mode, "events": heard,
                    "ignored": asr.ignored_count})
    return {"asr_min_conf": cfg.audio.asr.ASR_MIN_CONF if hasattr(cfg.audio.asr, "ASR_MIN_CONF") else None,
            "note": "Piper inputs are machine speech: they check the code path, not accuracy on human voices.",
            "inputs": out}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stack", choices=["person", "face", "gesture", "voice"])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--person-backend", choices=["tensorrt", "onnxruntime"])
    ap.add_argument("--max-frames", type=int, default=300)
    ap.add_argument("--enroll", action="append", default=[], help="face: photo to enrol in memory first")
    ap.add_argument("--say", action="append", default=[], help="voice: text for Piper to speak into Vosk")
    ap.add_argument("--mode", choices=["wake", "confirm"], default="wake", help="voice: listening mode")
    ap.add_argument("--out-dir", default=str(ROOT / "results"))
    a = ap.parse_intermixed_args(argv)
    if a.stack == "person":
        body = check_person(a.files, a.person_backend, a.max_frames)
    elif a.stack == "face":
        body = check_face(a.files, a.person_backend, a.enroll)
    elif a.stack == "gesture":
        body = check_gesture(a.files)
    else:
        body = check_voice(a.files, a.say, a.mode)
    path = _write(a.stack, body, Path(a.out_dir))
    print(json.dumps(body, indent=1, default=str)[:4000])
    print("wrote", path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
