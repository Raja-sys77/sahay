"""board/interaction/gesture_live.py - Live MediaPipe gesture confirmation (Spec §14.5).

Uses MediaPipe GestureRecognizer (VIDEO mode, input_width=320, gesture_recognizer.task).
Active only between gesture_enable(on=True) and gesture_enable(on=False); sleeps cleanly
when disabled while the runtime loop continues heartbeats.

Maps:
- Thumb_Up -> "yes"
- Open_Palm -> "no"

Requires GESTURE_STABLE_N (5) consecutive frames agreeing with score >= GESTURE_MIN_SCORE (0.6)
and hand bounding-box >= HAND_MIN_PX (40 px), dropping stale frames older than prompt start.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import yaml

logger = logging.getLogger("board.interaction.gesture_live")

_GESTURE_MAP: Dict[str, str] = {
    "Thumb_Up": "yes",
    "Open_Palm": "no",
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _load_yaml_file(path: Union[str, Path]) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return data


def _extract_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def compute_hand_bbox_px(landmarks: Any, frame_w: int, frame_h: int) -> Optional[Tuple[float, float, float, float]]:
    """Compute (x, y, w, h) hand bounding box in pixel coordinates from normalized landmarks."""
    if not landmarks:
        return None
    xs = [float(lm.x) * frame_w for lm in landmarks]
    ys = [float(lm.y) * frame_h for lm in landmarks]
    if not xs or not ys:
        return None
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    return (x0, y0, max(0.0, x1 - x0), max(0.0, y1 - y0))


def _obj_to_gesture_dict(obj: Any) -> Optional[Dict[str, Any]]:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return dict(obj)
    if hasattr(obj, "GESTURE_STABLE_N") and hasattr(obj, "model"):
        return {
            "model": getattr(obj, "model"),
            "input_width": getattr(obj, "input_width"),
            "GESTURE_STABLE_N": getattr(obj, "GESTURE_STABLE_N"),
            "GESTURE_MIN_SCORE": getattr(obj, "GESTURE_MIN_SCORE"),
            "HAND_MIN_PX": getattr(obj, "HAND_MIN_PX"),
        }
    return None


class GestureLive:
    """MediaPipe GestureRecognizer live confirmation engine."""

    def __init__(
        self,
        cfg: Optional[Any] = None,
        authz: Optional[Any] = None,
        source_mode: Optional[str] = None,
    ):
        root = _repo_root()

        audio_section = _extract_attr_or_key(cfg, "audio", cfg)
        gest_raw = _extract_attr_or_key(audio_section, "gesture", audio_section)
        gest_cfg = _obj_to_gesture_dict(gest_raw)
        if gest_cfg is None or "GESTURE_STABLE_N" not in gest_cfg:
            audio_cfg_default = _load_yaml_file(root / "config" / "audio.yaml")
            gest_cfg = {**audio_cfg_default.get("gesture", {}), **(gest_cfg or {})}

        self.cfg: Dict[str, Any] = dict(gest_cfg)
        self.model_path: str = str(self.cfg["model"])
        self.input_width: int = int(self.cfg["input_width"])
        self.stable_n: int = int(self.cfg["GESTURE_STABLE_N"])
        self.min_score: float = float(self.cfg["GESTURE_MIN_SCORE"])
        self.hand_min_px: float = float(self.cfg["HAND_MIN_PX"])

        # "none": the caller passes frames to process() itself (the p_gesture runtime loop does this)
        self.source_mode: str = str(source_mode or _extract_attr_or_key(cfg, "source_mode", "shared") or "shared")
        self.source_path: Optional[str] = _extract_attr_or_key(cfg, "source_path", None)

        self._authz = authz
        self._safe_idle: bool = False
        self._enabled: bool = False
        self._prompt_start_ts: float = 0.0

        self._streak_value: Optional[str] = None
        self._streak_scores: List[float] = []
        self._last_ts_ms: int = -1
        self._seq: int = 0
        self._events: List[Dict[str, Any]] = []

        self._mp: Any = None
        self._recognizer: Any = None
        self._frame_src: Any = None
        self._running: bool = False

    def _emit_event(self, event_type: str, ts: float, data: Dict[str, Any]) -> Dict[str, Any]:
        env = {
            "type": event_type,
            "ts": float(ts),
            "source": "interaction.gesture",
            "seq": self._seq,
            "data": data,
        }
        self._seq += 1
        self._events.append(env)
        return env

    def _emit_fault(self, what: str, detail: str, ts: Optional[float] = None) -> Dict[str, Any]:
        return self._emit_event(
            "fault",
            time.time() if ts is None else ts,
            {"proc": "p_gesture", "what": what, "detail": detail},
        )

    def _reset_streak(self) -> None:
        self._streak_value = None
        self._streak_scores.clear()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, on: bool, prompt_start_ts: Optional[float] = None) -> None:
        """Enable or disable gesture confirmation, resetting temporal streak."""
        self._reset_streak()
        self._enabled = bool(on)
        if self._enabled:
            self._prompt_start_ts = time.time() if prompt_start_ts is None else float(prompt_start_ts)

    def set_safe_idle(self, active: bool) -> None:
        self._safe_idle = bool(active)
        if self._safe_idle:
            self.set_enabled(False)

    def handle_command(self, cmd: Dict[str, Any]) -> None:
        """Process a gesture_enable command from brain (verifies AuthToken when configured)."""
        if not isinstance(cmd, dict) or cmd.get("type") != "gesture_enable":
            return
        if self._safe_idle:
            self._emit_fault("safe_idle_reject", "Rejected gesture_enable while in safe_idle")
            return
        if self._authz is not None:
            token = cmd.get("token")
            if not token or not self._authz.verify_token_dict(token, expected_action="gesture_enable"):
                self._emit_fault("token_rejected", "Invalid or replayed token for gesture_enable")
                return
        data = cmd.get("data", {}) or {}
        on = bool(data.get("on", False))
        ts_ref = cmd.get("ts")
        self.set_enabled(on, prompt_start_ts=float(ts_ref) if ts_ref is not None else None)

    def start(self) -> None:
        """Initialize MediaPipe GestureRecognizer (VIDEO mode) and FrameSource."""
        if self._running:
            return
        try:
            import mediapipe as mp  # type: ignore
            from mediapipe.tasks import python as mp_python  # type: ignore
            from mediapipe.tasks.python import vision as mp_vision  # type: ignore
        except ImportError as exc:
            raise RuntimeError("mediapipe package is required for live gesture recognition") from exc

        model_file = Path(self.model_path)
        if not model_file.is_absolute():
            model_file = _repo_root() / model_file
        if not model_file.exists():
            raise FileNotFoundError(f"MediaPipe gesture model not found: {model_file}")

        base_options = mp_python.BaseOptions(model_asset_path=str(model_file))
        options = mp_vision.GestureRecognizerOptions(
            base_options=base_options,
            running_mode=mp_vision.RunningMode.VIDEO,
            num_hands=1,
        )
        self._mp = mp
        self._recognizer = mp_vision.GestureRecognizer.create_from_options(options)

        if self.source_mode in {"shared", "camera", "file"}:
            from board.capture import FrameSource  # lazy import

            kwargs: Dict[str, Any] = {"mode": self.source_mode}
            if self.source_path is not None:
                kwargs["path"] = self.source_path
            self._frame_src = FrameSource(**kwargs)
        self._running = True

    def stop(self) -> None:
        if self._recognizer is not None and hasattr(self._recognizer, "close"):
            try:
                self._recognizer.close()
            except Exception:
                pass
        self._recognizer = None
        if self._frame_src is not None and hasattr(self._frame_src, "close"):
            try:
                self._frame_src.close()
            except Exception:
                pass
        self._frame_src = None
        self._running = False

    def _resize_bgr_to_rgb(self, frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        if w > self.input_width and w > 0:
            new_w = self.input_width
            new_h = max(1, int(round(h * (new_w / float(w)))))
            try:
                import cv2  # type: ignore

                resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)
                return cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            except ImportError:
                ys = np.linspace(0, h - 1, new_h).astype(int)
                xs = np.linspace(0, w - 1, new_w).astype(int)
                resized = frame[np.ix_(ys, xs)]
                return np.ascontiguousarray(resized[:, :, ::-1])
        try:
            import cv2  # type: ignore

            return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        except ImportError:
            return np.ascontiguousarray(frame[:, :, ::-1])

    def process_recognition(
        self,
        category_name: Optional[str],
        score: float,
        hand_bbox_px: Optional[Tuple[float, float, float, float]],
        ts: float,
    ) -> Optional[Dict[str, Any]]:
        """Evaluate one frame's gesture detection through stale-frame, size, score, and stability gates."""
        if not self._enabled or self._safe_idle:
            return None

        # Drop stale frames older than prompt start timestamp
        if float(ts) < self._prompt_start_ts:
            return None

        if category_name is None or category_name not in _GESTURE_MAP:
            self._reset_streak()
            return None

        if float(score) < self.min_score:
            self._reset_streak()
            return None

        if hand_bbox_px is None or len(hand_bbox_px) != 4:
            self._reset_streak()
            return None

        _, _, bw, bh = hand_bbox_px
        hand_size = max(float(bw), float(bh))
        if float(bw) <= 0.0 or float(bh) <= 0.0 or hand_size < self.hand_min_px:
            self._reset_streak()
            return None

        mapped = _GESTURE_MAP[category_name]
        if self._streak_value == mapped:
            self._streak_scores.append(float(score))
        else:
            self._streak_value = mapped
            self._streak_scores = [float(score)]

        if len(self._streak_scores) >= self.stable_n:
            conf = round(sum(self._streak_scores) / len(self._streak_scores), 4)
            self._reset_streak()
            return self._emit_event(
                "confirm_input",
                float(ts),
                {"channel": "gesture", "value": mapped, "conf": conf},
            )
        return None

    def process(self, frame: np.ndarray, ts: Optional[float] = None) -> List[Dict[str, Any]]:
        """Run MediaPipe GestureRecognizer on one BGR frame and apply temporal gating."""
        now = time.time() if ts is None else float(ts)
        if not self._enabled or self._safe_idle:
            return []
        if now < self._prompt_start_ts:
            return []
        if self._recognizer is None or self._mp is None:
            raise RuntimeError("GestureLive recognizer is not initialized; call start() first")

        rgb = self._resize_bgr_to_rgb(frame)
        proc_h, proc_w = rgb.shape[:2]
        mp_img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)

        ts_ms = int(round(now * 1000.0))
        if ts_ms <= self._last_ts_ms:
            ts_ms = self._last_ts_ms + 1
        self._last_ts_ms = ts_ms

        result = self._recognizer.recognize_for_video(mp_img, ts_ms)

        category_name: Optional[str] = None
        score: float = 0.0
        bbox_px: Optional[Tuple[float, float, float, float]] = None

        if getattr(result, "gestures", None) and len(result.gestures) > 0 and len(result.gestures[0]) > 0:
            top = result.gestures[0][0]
            category_name = getattr(top, "category_name", None)
            score = float(getattr(top, "score", 0.0))

        if getattr(result, "hand_landmarks", None) and len(result.hand_landmarks) > 0:
            bbox_px = compute_hand_bbox_px(result.hand_landmarks[0], proc_w, proc_h)

        ev = self.process_recognition(category_name, score, bbox_px, ts=now)
        return [ev] if ev is not None else []

    def step(self) -> None:
        """Read latest frame only when enabled; sleep-idle safely when disabled."""
        if not self._enabled or self._safe_idle:
            return
        if not self._running:
            self.start()
        if self._frame_src is None:
            return
        try:
            frame, ts, _seq = self._frame_src.read()
        except Exception as exc:
            logger.error("FrameSource read failed: %s", exc)
            self._emit_fault("frame_read_error", str(exc))
            return
        if frame is not None:
            self.process(frame, ts=ts)

    def events(self) -> List[Dict[str, Any]]:
        out = list(self._events)
        self._events.clear()
        return out


def main() -> int:
    parser = argparse.ArgumentParser(description="SAHAY standalone MediaPipe gesture runner")
    parser.add_argument("--source", choices=["camera", "file", "shared"], default="camera")
    parser.add_argument("--file", dest="file_path", default=None)
    parser.add_argument("--audio-cfg", default="config/audio.yaml")
    parser.add_argument("--enable", action="store_true", default=True)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    audio_cfg = _load_yaml_file(args.audio_cfg)
    gest = GestureLive({"audio": audio_cfg, "source_mode": args.source, "source_path": args.file_path})
    gest.set_enabled(args.enable, prompt_start_ts=0.0)
    gest.start()
    try:
        while True:
            gest.step()
            for ev in gest.events():
                print(json.dumps(ev), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        gest.stop()
        for ev in gest.events():
            print(json.dumps(ev), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
