"""board/io/lidar.py - 2D LiDAR scan binning, background differencing, clustering & tracking.

Implements Spec §15.8 & §10.2:
- Resamples (angle_deg, distance_mm, quality) scans into 360 1-degree median bins
- Builds/loads empty-room reference scan (config/lidar_ref.npy)
- Extracts foreground bins closer than reference by > LIDAR_DIFF_MM within LIDAR_RANGE_MM
- Clusters adjacent foreground bins within 100 mm with physical width >= 60 mm
- Tracks cluster centroids across scans (> 100 mm displacement in 2 s = moving)
- Emits lidar_presence (with 3 s hold) and walkway lidar_obstacle (with persistence & cleared)
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

logger = logging.getLogger(__name__)


def _make_envelope(
    event_type: str,
    data: Dict[str, Any],
    seq: int,
    ts: float,
    source: str = "io.lidar",
) -> Dict[str, Any]:
    return {
        "type": event_type,
        "ts": float(ts),
        "source": source,
        "seq": int(seq),
        "data": data,
    }


@dataclass
class _ClusterTrack:
    track_id: int
    first_seen_ts: float
    last_seen_ts: float
    centroid_xy: Tuple[float, float]
    width_mm: float
    nearest_mm: float
    angle_deg: float
    history: List[Tuple[float, Tuple[float, float]]] = field(default_factory=list)
    is_moving: bool = False
    ever_moved: bool = False
    last_moved_ts: Optional[float] = None
    obstacle_emitted: bool = False
    obstacle_zone: Optional[str] = None
    obstacle_id: Optional[str] = None


def _extract_lidar_cfg(cfg: Any) -> Dict[str, Any]:
    if cfg is None:
        return {}
    if isinstance(cfg, dict):
        if "io" in cfg and "lidar" not in cfg:
            return _extract_lidar_cfg(cfg["io"])
        lidar_raw = cfg.get("lidar", cfg)
        return dict(lidar_raw) if isinstance(lidar_raw, dict) else {}
    if hasattr(cfg, "io"):
        return _extract_lidar_cfg(getattr(cfg, "io"))
    if hasattr(cfg, "lidar"):
        lidar_raw = getattr(cfg, "lidar")
        return dict(lidar_raw) if isinstance(lidar_raw, dict) else {}
    raw_cfg = dict(cfg)
    lidar_raw = raw_cfg.get("lidar", raw_cfg)
    return dict(lidar_raw) if isinstance(lidar_raw, dict) else {}


class LidarProcessor:
    """Processes 360-degree 2D LiDAR scans into presence and walkway obstacle events."""

    def __init__(
        self,
        cfg: Optional[Any] = None,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        lidar_cfg = _extract_lidar_cfg(cfg)

        self.enabled: bool = bool(lidar_cfg.get("enabled", True))
        self.model: str = str(lidar_cfg.get("model", "RPLIDAR_A1M8"))
        self.port: str = str(lidar_cfg.get("port", "/dev/ttyUSB1"))
        self.driver: str = str(lidar_cfg.get("driver", "rplidar"))
        self.baud: int = int(lidar_cfg.get("baud", 115200))
        self.ref_path: Path = Path(lidar_cfg.get("ref_path", "config/lidar_ref.npy"))

        self.lidar_range_mm: float = float(lidar_cfg.get("LIDAR_RANGE_MM", 4000.0))
        self.lidar_diff_mm: float = float(lidar_cfg.get("LIDAR_DIFF_MM", 150.0))
        self.obstacle_min_mm: float = float(lidar_cfg.get("OBSTACLE_MIN_MM", 80.0))
        self.obstacle_persist_s: float = float(lidar_cfg.get("OBSTACLE_PERSIST_S", 5.0))

        self.walkway_sectors_deg: List[Tuple[float, float]] = [
            (float(s[0]) % 360.0, float(s[1]) % 360.0)
            for s in lidar_cfg.get("walkway_sectors_deg", [[350, 30]])
        ]
        raw_zone_map = lidar_cfg.get("zone_for_sector", {"walkway": [350, 30]})
        self.zone_for_sector: Dict[str, Tuple[float, float]] = {
            str(k): (float(v[0]) % 360.0, float(v[1]) % 360.0)
            for k, v in raw_zone_map.items()
        }

        self.cluster_dist_mm: float = float(lidar_cfg.get("cluster_dist_mm", 100.0))
        self.min_cluster_width_mm: float = float(lidar_cfg.get("min_cluster_width_mm", 60.0))
        self.move_thresh_mm: float = float(lidar_cfg.get("move_thresh_mm", 100.0))
        self.move_window_s: float = float(lidar_cfg.get("move_window_s", 2.0))
        self.presence_hold_s: float = float(lidar_cfg.get("presence_hold_s", 3.0))
        self.presence_heartbeat_s: float = float(lidar_cfg.get("presence_heartbeat_s", 2.0))
        self.person_leg_max_mm: float = float(lidar_cfg.get("person_leg_max_mm", 250.0))
        self.track_match_mm: float = float(lidar_cfg.get("track_match_mm", 500.0))

        self._clock: Callable[[], float] = clock or time.time
        self.ref_bins: Optional[np.ndarray] = None
        self.last_bins: Optional[np.ndarray] = None
        self.last_clusters: List[Dict[str, Any]] = []

        self._lidar_drv: Optional[Any] = None
        self._scan_iter: Optional[Any] = None
        self._seq: int = 0
        self._events: List[Dict[str, Any]] = []

        self._next_track_id: int = 1
        self._tracks: Dict[int, _ClusterTrack] = {}
        self._present_state: bool = False
        self._last_presence_ts: Optional[float] = None
        self._last_presence_emit_ts: float = 0.0

    def _next_seq(self) -> int:
        val = self._seq
        self._seq += 1
        return val

    def _emit(self, event_type: str, data: Dict[str, Any], ts: float) -> None:
        self._events.append(_make_envelope(event_type, data, self._next_seq(), ts))

    def start(self) -> None:
        """Load saved reference if present and open physical LiDAR stream if enabled."""
        if self.ref_bins is None and self.ref_path.exists():
            self.load_reference(self.ref_path)

        if not self.enabled:
            return

        if self._lidar_drv is None:
            try:
                open_driver = self._driver_factory()
            except ImportError as exc:
                raise RuntimeError(
                    f"{self.driver} driver is unavailable; it is required to read from a physical LiDAR"
                ) from exc
            try:
                self._lidar_drv = open_driver()
                self._scan_iter = self._lidar_drv.iter_scans()
            except Exception as exc:
                logger.error("Failed to open LiDAR on %s: %s", self.port, exc)
                self._emit(
                    "fault",
                    {"proc": "p_io", "what": "lidar_open_failed", "detail": str(exc)},
                    ts=self._clock(),
                )
                self._lidar_drv = None
                self._scan_iter = None

    def _driver_factory(self) -> Callable[[], Any]:
        if self.driver == "ldrobot":
            from board.io.ldrobot import LDRobotLidar

            return lambda: LDRobotLidar(self.port, self.baud)
        if self.driver == "rplidar":
            from rplidar import RPLidar  # type: ignore

            return lambda: RPLidar(self.port)
        raise RuntimeError(f"unknown lidar driver: {self.driver!r} (ldrobot or rplidar)")

    @property
    def is_open(self) -> bool:
        """True when a LiDAR driver (real or injected) is attached."""
        return self._lidar_drv is not None

    def stop(self) -> None:
        """Stop LiDAR motor and close serial connection if open."""
        if self._lidar_drv is not None:
            try:
                self._lidar_drv.stop()
                self._lidar_drv.stop_motor()
                self._lidar_drv.disconnect()
            except Exception as exc:
                logger.warning("Error stopping LiDAR: %s", exc)
            finally:
                self._lidar_drv = None
                self._scan_iter = None

    def events(self) -> List[Dict[str, Any]]:
        """Drain and return queued Section 10.2 event envelopes."""
        out = list(self._events)
        self._events.clear()
        return out

    @staticmethod
    def bin_scan(scan: Sequence[Sequence[float]]) -> np.ndarray:
        """Resample a scan of (angle_deg, distance_mm, quality) into 360 1-deg median bins."""
        buckets: List[List[float]] = [[] for _ in range(360)]
        for pt in scan:
            if len(pt) < 2:
                continue
            angle = float(pt[0])
            dist = float(pt[1])
            if not (math.isfinite(angle) and math.isfinite(dist)) or dist <= 0.0:
                continue
            b = int(math.floor(angle)) % 360
            buckets[b].append(dist)

        out = np.full(360, np.nan, dtype=np.float64)
        for idx, vals in enumerate(buckets):
            if vals:
                out[idx] = float(np.median(vals))
        return out

    def build_reference(
        self,
        scans: Sequence[Sequence[Sequence[float]]],
        save_path: Optional[str | Path] = None,
    ) -> np.ndarray:
        """Compute per-bin median empty-room reference across scans."""
        if not scans:
            raise ValueError("At least one scan is required to build LiDAR reference")
        binned = np.stack([self.bin_scan(s) for s in scans], axis=0)
        ref = np.full(360, np.nan, dtype=np.float64)
        for b in range(360):
            col = binned[:, b]
            valid = col[np.isfinite(col) & (col > 0.0)]
            if valid.size > 0:
                ref[b] = float(np.median(valid))
        self.ref_bins = ref
        target = Path(save_path) if save_path is not None else self.ref_path
        target.parent.mkdir(parents=True, exist_ok=True)
        np.save(target, ref)
        return ref

    def load_reference(self, path: Optional[str | Path] = None) -> Optional[np.ndarray]:
        """Load 360-bin empty-room reference from .npy file."""
        target = Path(path) if path is not None else self.ref_path
        if not target.exists():
            return None
        arr = np.load(target).astype(np.float64)
        if arr.shape != (360,):
            raise ValueError(f"Expected reference shape (360,), got {arr.shape}")
        arr[arr <= 0.0] = np.nan
        self.ref_bins = arr
        return arr

    def detect_foreground(self, bins: np.ndarray) -> np.ndarray:
        """Return boolean mask of bins closer than reference by > LIDAR_DIFF_MM within range."""
        if self.ref_bins is None:
            return np.zeros(360, dtype=bool)
        valid = (
            np.isfinite(bins)
            & (bins > 0.0)
            & (bins <= self.lidar_range_mm)
            & np.isfinite(self.ref_bins)
            & (self.ref_bins > 0.0)
        )
        return valid & ((self.ref_bins - bins) > self.lidar_diff_mm)

    def cluster_foreground(self, bins: np.ndarray, fg_mask: np.ndarray) -> List[Dict[str, Any]]:
        """Group adjacent foreground bins within cluster_dist_mm and filter by physical width."""
        fg_indices = [int(i) for i in np.flatnonzero(fg_mask)]
        if not fg_indices:
            return []

        def _xy(b: int) -> Tuple[float, float]:
            d = float(bins[b])
            rad = math.radians(float(b) + 0.5)
            return d * math.cos(rad), d * math.sin(rad)

        def _dist(p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
            return math.hypot(p1[0] - p2[0], p1[1] - p2[1])

        raw_groups: List[List[int]] = [[fg_indices[0]]]
        for b in fg_indices[1:]:
            prev = raw_groups[-1][-1]
            if (b - prev) <= 2 and _dist(_xy(prev), _xy(b)) <= self.cluster_dist_mm:
                raw_groups[-1].append(b)
            else:
                raw_groups.append([b])

        # Merge wrap-around across 359 -> 0 degrees
        if len(raw_groups) > 1:
            last_b = raw_groups[-1][-1]
            first_b = raw_groups[0][0]
            if ((first_b + 360) - last_b) <= 2 and _dist(_xy(last_b), _xy(first_b)) <= self.cluster_dist_mm:
                raw_groups[0] = raw_groups[-1] + raw_groups[0]
                raw_groups.pop()

        clusters: List[Dict[str, Any]] = []
        for grp in raw_groups:
            pts = np.array([_xy(b) for b in grp], dtype=np.float64)
            dists = np.array([float(bins[b]) for b in grp], dtype=np.float64)
            mean_d = float(np.mean(dists))
            nearest_mm = float(np.min(dists))

            if len(pts) == 1:
                chord_mm = 0.0
            else:
                diff = pts[:, None, :] - pts[None, :, :]
                chord_mm = float(np.max(np.hypot(diff[..., 0], diff[..., 1])))

            # Account for 1-degree angular quantization footprint on multi-bin objects
            bin_arc_mm = mean_d * math.radians(1.0)
            width_mm = chord_mm + bin_arc_mm if len(pts) >= 2 else bin_arc_mm

            if width_mm < self.min_cluster_width_mm:
                continue

            cx = float(np.mean(pts[:, 0]))
            cy = float(np.mean(pts[:, 1]))
            angle_deg = math.degrees(math.atan2(cy, cx)) % 360.0
            clusters.append(
                {
                    "bins": grp,
                    "centroid_xy": (cx, cy),
                    "nearest_mm": nearest_mm,
                    "mean_mm": mean_d,
                    "angle_deg": angle_deg,
                    "width_mm": width_mm,
                }
            )
        return clusters

    @staticmethod
    def _angle_in_sector(angle_deg: float, sector: Tuple[float, float]) -> bool:
        a = angle_deg % 360.0
        start, end = sector[0] % 360.0, sector[1] % 360.0
        if start <= end:
            return start <= a <= end
        return a >= start or a <= end

    def _walkway_zone_for_angle(self, angle_deg: float) -> Optional[str]:
        for zone_name, sector in self.zone_for_sector.items():
            if self._angle_in_sector(angle_deg, sector):
                return zone_name
        for sector in self.walkway_sectors_deg:
            if self._angle_in_sector(angle_deg, sector):
                return "walkway"
        return None

    def process(self, scan: Sequence[Sequence[float]], ts: Optional[float] = None) -> List[Dict[str, Any]]:
        """Process one full 360-degree scan and return newly emitted events."""
        start_idx = len(self._events)
        now = self._clock() if ts is None else float(ts)
        bins = self.bin_scan(scan)
        self.last_bins = bins

        if self.ref_bins is None:
            return []

        fg_mask = self.detect_foreground(bins)
        clusters = self.cluster_foreground(bins, fg_mask)
        self.last_clusters = clusters

        # Match clusters to existing tracks via greedy nearest centroid
        matched_tracks: Dict[int, Dict[str, Any]] = {}
        unmatched_clusters: List[Dict[str, Any]] = []
        used_track_ids = set()

        pairs: List[Tuple[float, int, int]] = []
        for ci, cl in enumerate(clusters):
            cx, cy = cl["centroid_xy"]
            for tid, tr in self._tracks.items():
                d = math.hypot(cx - tr.centroid_xy[0], cy - tr.centroid_xy[1])
                if d <= self.track_match_mm:
                    pairs.append((d, ci, tid))
        pairs.sort(key=lambda x: x[0])

        assigned_clusters = set()
        for _, ci, tid in pairs:
            if ci in assigned_clusters or tid in used_track_ids:
                continue
            assigned_clusters.add(ci)
            used_track_ids.add(tid)
            matched_tracks[tid] = clusters[ci]

        for ci, cl in enumerate(clusters):
            if ci not in assigned_clusters:
                unmatched_clusters.append(cl)

        # Handle disappeared tracks (emit cleared for active obstacles)
        gone_tids = [tid for tid in self._tracks if tid not in matched_tracks]
        for tid in gone_tids:
            tr = self._tracks.pop(tid)
            if tr.obstacle_emitted and tr.obstacle_id is not None:
                self._emit(
                    "lidar_obstacle",
                    {
                        "zone": tr.obstacle_zone or "walkway",
                        "size_mm": round(tr.width_mm, 1),
                        "distance_mm": round(tr.nearest_mm, 1),
                        "angle_deg": round(tr.angle_deg, 1),
                        "obstacle_id": tr.obstacle_id,
                        "cleared": True,
                    },
                    ts=now,
                )

        # Update matched tracks
        for tid, cl in matched_tracks.items():
            tr = self._tracks[tid]
            tr.last_seen_ts = now
            tr.centroid_xy = cl["centroid_xy"]
            tr.width_mm = cl["width_mm"]
            tr.nearest_mm = cl["nearest_mm"]
            tr.angle_deg = cl["angle_deg"]
            tr.history.append((now, cl["centroid_xy"]))
            cutoff = now - self.move_window_s - 0.5
            tr.history = [(t, xy) for (t, xy) in tr.history if t >= cutoff]

            max_disp = 0.0
            for prev_t, prev_xy in tr.history:
                if (now - prev_t) <= self.move_window_s:
                    disp = math.hypot(
                        tr.centroid_xy[0] - prev_xy[0],
                        tr.centroid_xy[1] - prev_xy[1],
                    )
                    if disp > max_disp:
                        max_disp = disp

            tr.is_moving = max_disp > self.move_thresh_mm
            if tr.is_moving:
                tr.ever_moved = True
                tr.last_moved_ts = now

        # Spawn new tracks
        for cl in unmatched_clusters:
            tid = self._next_track_id
            self._next_track_id += 1
            self._tracks[tid] = _ClusterTrack(
                track_id=tid,
                first_seen_ts=now,
                last_seen_ts=now,
                centroid_xy=cl["centroid_xy"],
                width_mm=cl["width_mm"],
                nearest_mm=cl["nearest_mm"],
                angle_deg=cl["angle_deg"],
                history=[(now, cl["centroid_xy"])],
            )

        # Evaluate presence (moving cluster or standing person's legs that recently moved)
        person_clusters: List[_ClusterTrack] = []
        for tr in self._tracks.values():
            is_standing_person = (
                tr.ever_moved and (self.min_cluster_width_mm <= tr.width_mm <= self.person_leg_max_mm)
            )
            if tr.is_moving or is_standing_person:
                person_clusters.append(tr)

        if person_clusters:
            self._last_presence_ts = now

        present_now = (
            self._last_presence_ts is not None
            and (now - self._last_presence_ts) <= self.presence_hold_s
        )
        should_emit_presence = (
            present_now != self._present_state
            or (present_now and (now - self._last_presence_emit_ts) >= self.presence_heartbeat_s)
        )
        if should_emit_presence:
            self._present_state = present_now
            self._last_presence_emit_ts = now
            if present_now and person_clusters:
                nearest_tr = min(person_clusters, key=lambda t: t.nearest_mm)
                nearest_mm: Optional[float] = round(nearest_tr.nearest_mm, 1)
                angle_deg: Optional[float] = round(nearest_tr.angle_deg, 1)
            else:
                nearest_mm = None
                angle_deg = None
            self._emit(
                "lidar_presence",
                {
                    "present": present_now,
                    "nearest_mm": nearest_mm,
                    "angle_deg": angle_deg,
                    "clusters": len(clusters),
                },
                ts=now,
            )

        # Evaluate static walkway obstacles
        for tr in self._tracks.values():
            if tr.obstacle_emitted or tr.is_moving or tr.ever_moved:
                continue
            if tr.width_mm < self.obstacle_min_mm:
                continue
            zone = self._walkway_zone_for_angle(tr.angle_deg)
            if zone is None:
                continue
            if (now - tr.first_seen_ts) >= self.obstacle_persist_s:
                tr.obstacle_emitted = True
                tr.obstacle_zone = zone
                tr.obstacle_id = f"ob_{tr.track_id:04d}"
                self._emit(
                    "lidar_obstacle",
                    {
                        "zone": zone,
                        "size_mm": round(tr.width_mm, 1),
                        "distance_mm": round(tr.nearest_mm, 1),
                        "angle_deg": round(tr.angle_deg, 1),
                        "obstacle_id": tr.obstacle_id,
                    },
                    ts=now,
                )

        return list(self._events[start_idx:])

    def view(self) -> Optional[Dict[str, Any]]:
        """Display-only picture of the last scan for the web app (never used for a decision)."""
        if self.last_bins is None:
            return None

        def _clean(arr: Optional[np.ndarray]) -> Optional[List[Optional[float]]]:
            if arr is None:
                return None
            return [None if not np.isfinite(v) else round(float(v), 1) for v in arr]

        return {
            "bins_mm": _clean(self.last_bins),
            "reference_mm": _clean(self.ref_bins),
            "range_mm": self.lidar_range_mm,
            "clusters": [
                {"x_mm": round(float(c["centroid_xy"][0]), 1), "y_mm": round(float(c["centroid_xy"][1]), 1),
                 "width_mm": round(float(c["width_mm"]), 1)}
                for c in self.last_clusters
            ],
            "present": bool(self._present_state),
            "sectors_deg": {k: list(v) for k, v in self.zone_for_sector.items()},
            "model": self.model,
        }

    def step(self, now: Optional[float] = None) -> None:
        """Pull one scan from the connected LiDAR driver and process it."""
        if not self.enabled or self._scan_iter is None:
            return
        try:
            raw_scan = next(self._scan_iter)
            # both drivers yield [(quality, angle, distance), ...]
            converted = [(float(pt[1]), float(pt[2]), float(pt[0])) for pt in raw_scan]
            self.process(converted, ts=now)
        except StopIteration:
            pass
        except Exception as exc:
            logger.error("LiDAR read error: %s", exc)
            self._emit(
                "fault",
                {"proc": "p_io", "what": "lidar_read_failed", "detail": str(exc)},
                ts=self._clock() if now is None else float(now),
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="SAHAY 2D LiDAR processor standalone runner")
    parser.add_argument("--source", choices=["serial", "file"], default="file")
    parser.add_argument("--port", default="/dev/ttyUSB1")
    parser.add_argument("--ref", default="config/lidar_ref.npy")
    parser.add_argument("--file", help="Path to JSON/JSONL file of scans [[angle, dist_mm, qual], ...]")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    proc = LidarProcessor({"port": args.port, "ref_path": args.ref})
    if Path(args.ref).exists():
        proc.load_reference(args.ref)

    if args.source == "file":
        if not args.file:
            parser.error("--file is required with --source file")
        with open(args.file, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                scan = rec["scan"] if isinstance(rec, dict) else rec
                ts = rec.get("ts") if isinstance(rec, dict) else None
                proc.process(scan, ts=ts)
        for evt in proc.events():
            print(json.dumps(evt))
        return 0

    proc.start()
    try:
        while True:
            proc.step()
            for evt in proc.events():
                print(json.dumps(evt), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        proc.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
