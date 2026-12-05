"""tools/enroll_face.py - Privacy-preserving Face Enrollment Tool (W2, Section 12.4)

Usage:
  python3 tools/enroll_face.py --id person_01 --name Kamala --role resident \\
      --consent-date 2026-12-02 --consent-ref C-001
"""

from __future__ import annotations

import argparse
from datetime import date
import os
import sys
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import yaml

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from board.vision.face import (
    average_enroll_embeddings,
    cosine_similarity,
    l2_normalize,
)

ENROLL_POSES = (
    ["straight"] * 4
    + ["slightly left"] * 3
    + ["slightly right"] * 3
)
ENROLL_MIN_DET_SCORE = 0.9
ENROLL_NEAREST_RATIO = 1.5  # the face enrolled must be this much wider than any other face in view


def save_enrollment(
    person_id: str,
    name: str,
    role: str,
    consent_date: str,
    consent_ref: str,
    embeddings: Sequence[np.ndarray],
    enrolled_path: str = "config/enrolled.yaml",
    drop_farthest: int = 2,
) -> Tuple[np.ndarray, str]:
    """Drop 2 farthest embeddings from mean, average, L2-normalize, write .npy & enrolled.yaml."""
    if not consent_ref or not str(consent_ref).strip():
        raise ValueError("Signed consent reference (--consent-ref) is required before enrollment.")
    if role not in {"resident", "helper"}:
        raise ValueError(f"Role must be 'resident' or 'helper', got {role!r}")

    final_vec = average_enroll_embeddings(embeddings, drop_farthest=drop_farthest)

    enrolled_dir = os.path.dirname(os.path.abspath(enrolled_path))
    emb_dir = os.path.join(enrolled_dir, "emb")
    os.makedirs(emb_dir, exist_ok=True)
    emb_rel = os.path.join("emb", f"{person_id}.npy")
    emb_abs = os.path.join(enrolled_dir, emb_rel)
    np.save(emb_abs, final_vec.astype(np.float32))

    data: Dict[str, Any] = {"enrolled": []}
    if os.path.exists(enrolled_path):
        with open(enrolled_path, "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
            if isinstance(loaded, dict) and isinstance(loaded.get("enrolled"), list):
                data["enrolled"] = list(loaded["enrolled"])

    new_entry = {
        "id": str(person_id),
        "name": str(name),
        "role": str(role),
        "embedding_file": emb_rel.replace("\\", "/"),
        "consented_on": str(consent_date),
        "consent_ref": str(consent_ref).strip(),
    }

    updated = [e for e in data["enrolled"] if str(e.get("id")) != str(person_id)]
    updated.append(new_entry)
    data["enrolled"] = updated

    with open(enrolled_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False)

    return final_vec, emb_abs


def _extract_high_conf_embedding(
    frame: np.ndarray,
    detector: Any,
    recognizer: Any,
    min_score: float = ENROLL_MIN_DET_SCORE,
    min_face_px: int = 60,
) -> Tuple[Optional[np.ndarray], Optional[Tuple[int, int, int, int]], float]:
    fh, fw = frame.shape[:2]
    detector.setInputSize((fw, fh))
    _, faces = detector.detect(frame)
    if faces is None or len(faces) == 0:
        return None, None, 0.0

    # Only the consenting person may be captured: if a second face is nearly as large, which one
    # to take is a guess, so the frame is skipped.
    widths = sorted((float(r[2]) for r in faces), reverse=True)
    if len(widths) > 1 and widths[0] < ENROLL_NEAREST_RATIO * widths[1]:
        return None, None, float(max(float(r[14]) for r in faces))

    best_face = None
    best_area = -1.0
    for row in faces:
        box_w = float(row[2])
        box_h = float(row[3])
        score = float(row[14])
        if score < min_score or box_w < float(min_face_px):
            continue
        area = box_w * box_h
        if area > best_area:
            best_area = area
            best_face = row

    if best_face is None:
        top_score = float(max(float(r[14]) for r in faces))
        return None, None, top_score

    aligned = recognizer.alignCrop(frame, best_face)
    feat = recognizer.feature(aligned)
    vec = l2_normalize(feat)
    box = (int(best_face[0]), int(best_face[1]), int(best_face[2]), int(best_face[3]))
    score = float(best_face[14])
    del aligned, feat
    return vec, box, score


def run_interactive_enrollment(args: argparse.Namespace) -> int:
    consent_ref = args.consent_ref
    if not consent_ref:
        consent_ref = input("Enter signed consent record ID (e.g. C-001): ").strip()
    if not consent_ref:
        print("ERROR: Signed consent record ID is required (Section 22.3). Refusing enrollment.", file=sys.stderr)
        return 2

    try:
        import cv2  # type: ignore
    except ImportError as exc:
        print(f"ERROR: OpenCV (cv2) is required for live enrollment: {exc}", file=sys.stderr)
        return 1

    with open(args.vision_config, "r", encoding="utf-8") as f:
        vision_cfg = (yaml.safe_load(f) or {}).get("face", {})

    detector_path = vision_cfg.get("detector", "models/face/face_detection_yunet_2022mar.onnx")
    recognizer_path = vision_cfg.get("recognizer", "models/face/face_recognition_sface_2021dec.onnx")
    min_px = int(vision_cfg.get("FACE_MIN_PX", 60))
    face_thresh = float(vision_cfg.get("FACE_THRESH", 0.363))

    detector = cv2.FaceDetectorYN.create(
        detector_path, "", (640, 480), score_threshold=ENROLL_MIN_DET_SCORE, nms_threshold=0.3, top_k=10
    )
    recognizer = cv2.FaceRecognizerSF.create(recognizer_path, "")

    src: Any = int(args.camera) if str(args.camera).isdigit() else args.camera
    # V4L2 directly for a camera index: on the Jetson, OpenCV's default (GStreamer) returned no
    # frames once a mode was set.
    cap = cv2.VideoCapture(src, cv2.CAP_V4L2) if isinstance(src, int) else cv2.VideoCapture(src)
    if not cap.isOpened():
        print(f"ERROR: Could not open camera source {args.camera}", file=sys.stderr)
        return 1

    # The runtime's camera mode, so enrolment sees faces the same way recognition will.
    if str(args.camera).isdigit() and os.path.exists(args.io_config):
        with open(args.io_config, "r", encoding="utf-8") as f:
            cam = (yaml.safe_load(f) or {}).get("camera", {})
        if cam.get("fourcc"):
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*str(cam["fourcc"])))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(cam.get("width", 1280)))
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(cam.get("height", 720)))
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    waiter = threading.Event()

    embeddings: List[np.ndarray] = []
    try:
        print(f"Starting enrollment for {args.name} ({args.id}, role={args.role}, consent={consent_ref})")
        for idx, pose in enumerate(ENROLL_POSES, start=1):
            print(f"[{idx}/{len(ENROLL_POSES)}] Look {pose} (need score >= {ENROLL_MIN_DET_SCORE})...")
            ready = cv2.getTickCount() + args.pose_delay * cv2.getTickFrequency()
            while cv2.getTickCount() < ready:  # time to turn the head; keeps the camera buffer fresh
                cap.read()
                waiter.wait(0.01)
            give_up = cv2.getTickCount() + 40 * cv2.getTickFrequency()
            while True:
                if cv2.getTickCount() > give_up:
                    print("ERROR: no usable face in 40 s (is the camera delivering frames, is the face "
                          f"at least {min_px} px wide, and clearly the nearest one?). Nothing was saved.", file=sys.stderr)
                    return 1
                ok, frame = cap.read()
                if not ok or frame is None:
                    waiter.wait(0.05)
                    continue
                vec, box, score = _extract_high_conf_embedding(
                    frame, detector, recognizer, min_score=ENROLL_MIN_DET_SCORE, min_face_px=min_px
                )
                if not args.no_gui and box is not None:
                    x, y, w, h = box
                    cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)
                    cv2.putText(
                        frame,
                        f"Pose {idx}/10: {pose} (score={score:.2f})",
                        (20, 30),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (0, 255, 0),
                        2,
                    )
                    cv2.imshow("SAHAY Enrollment", frame)
                    cv2.waitKey(1)
                del frame
                if vec is not None:
                    embeddings.append(vec)
                    print(f"  Captured {idx}/{len(ENROLL_POSES)} (score={score:.3f})")
                    break

        stored_vec, emb_abs = save_enrollment(
            person_id=args.id,
            name=args.name,
            role=args.role,
            consent_date=args.consent_date,
            consent_ref=consent_ref,
            embeddings=embeddings,
            enrolled_path=args.enrolled_config,
            drop_farthest=2,
        )
        embeddings.clear()
        print(f"Saved 128-d L2-normalized vector to {emb_abs} and updated {args.enrolled_config}.")
        print("All raw face frames discarded from memory; zero images written to disk.")

        print("Running 3-capture self-check...")
        self_scores: List[float] = []
        while len(self_scores) < 3:
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            vec, _, _ = _extract_high_conf_embedding(
                frame, detector, recognizer, min_score=ENROLL_MIN_DET_SCORE, min_face_px=min_px
            )
            del frame
            if vec is not None:
                sim = cosine_similarity(vec, stored_vec)
                self_scores.append(sim)
                print(f"  Self-check {len(self_scores)}/3: cosine={sim:.4f} (thresh={face_thresh})")
    finally:
        cap.release()
        if not args.no_gui:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Enroll a consented person for SAHAY face recognition")
    parser.add_argument("--id", required=True, help="Person ID (e.g., person_01)")
    parser.add_argument("--name", required=True, help="Display/spoken name (e.g., Kamala)")
    parser.add_argument("--role", required=True, choices=["resident", "helper"], help="Person role")
    parser.add_argument("--consent-date", default=date.today().isoformat(), help="YYYY-MM-DD consent date")
    parser.add_argument("--consent-ref", default="", help="Signed consent record ID (e.g., C-001)")
    parser.add_argument("--camera", default="0", help="Camera index/device or video file path")
    parser.add_argument("--io-config", default="config/io.yaml", help="Path to io.yaml (camera mode)")
    parser.add_argument("--pose-delay", type=float, default=2.5, help="Seconds to take up each pose")
    parser.add_argument("--vision-config", default="config/vision.yaml", help="Path to vision.yaml")
    parser.add_argument("--enrolled-config", default="config/enrolled.yaml", help="Path to enrolled.yaml")
    parser.add_argument("--no-gui", action="store_true", help="Disable OpenCV preview window")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run_interactive_enrollment(args)


if __name__ == "__main__":
    raise SystemExit(main())
