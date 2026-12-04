"""board/grounding/locate.py - Spatial Grounding Engine

Maps 2D image coordinates (u, v) and LiDAR polar scan data (theta, distance)
to metric room floor coordinates (x, y) in millimetres.
Evaluates which semantic zone (e.g., 'near_door', 'walkway', 'couch') a point
belongs to, whether it is a walkway or exclusion zone, and provides Stage 3
zones.yaml loading.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Union


@dataclass(frozen=True)
class Point2D:
    x: float
    y: float


@dataclass(frozen=True)
class GroundingExclusionZone:
    zone_id: str
    polygon: List[List[float]]
    reason: str = ""


@dataclass(frozen=True)
class GroundingZoneMetadata:
    name: str
    spoken_as: str
    polygon_mm: List[List[float]]
    walkway: bool = False
    exclusion: bool = False


class SpatialGroundingEngine:
    def __init__(self, zones_config: Dict[str, Any]):
        self.zones_cfg = zones_config
        self.calibration_id: str = str(
            zones_config.get("calibration_id", zones_config.get("scan_id", "uncalibrated"))
        )
        self.image_size: Tuple[int, int] = tuple(
            int(v) for v in zones_config.get("image_size", [640, 480])
        )  # type: ignore[assignment]
        self.reprojection_mm: Dict[str, float] = dict(
            zones_config.get("reprojection_mm", {"mean": 0.0, "max": 0.0})
        )

        raw_zones = zones_config.get("zones", {})
        self.named_zones: Dict[str, Dict[str, Any]] = {}
        self.zone_metadata: Dict[str, GroundingZoneMetadata] = {}
        self.walkway_zones: set[str] = set()
        self.exclusion_zones: List[GroundingExclusionZone] = [
            GroundingExclusionZone(**z) for z in zones_config.get("exclusion_zones", [])
        ]

        if isinstance(raw_zones, dict):
            for zone_id, zone_data in raw_zones.items():
                poly = list(zone_data.get("polygon", zone_data.get("polygon_mm", [])))
                spoken = str(
                    zone_data.get("spoken_as", zone_data.get("spoken_name", zone_id))
                )
                is_walkway = bool(zone_data.get("walkway", False))
                is_excl = bool(zone_data.get("exclusion", False))
                if is_excl:
                    self.exclusion_zones.append(
                        GroundingExclusionZone(
                            zone_id=str(zone_id),
                            polygon=poly,
                            reason="Configured exclusion zone",
                        )
                    )
                else:
                    self.named_zones[str(zone_id)] = {
                        "polygon": poly,
                        "spoken_as": spoken,
                        "walkway": is_walkway,
                    }
                    if is_walkway:
                        self.walkway_zones.add(str(zone_id))
                self.zone_metadata[str(zone_id)] = GroundingZoneMetadata(
                    name=str(zone_id),
                    spoken_as=spoken,
                    polygon_mm=poly,
                    walkway=is_walkway,
                    exclusion=is_excl,
                )
        elif isinstance(raw_zones, list):
            for z in raw_zones:
                if not isinstance(z, dict):
                    continue
                zone_id = str(z.get("name", ""))
                if not zone_id:
                    continue
                poly = [list(map(float, pt)) for pt in z.get("polygon_mm", z.get("polygon", []))]
                spoken = str(z.get("spoken_as", z.get("spoken_name", zone_id)))
                is_walkway = bool(z.get("walkway", False))
                is_excl = bool(z.get("exclusion", False))
                if is_excl:
                    self.exclusion_zones.append(
                        GroundingExclusionZone(
                            zone_id=zone_id,
                            polygon=poly,
                            reason="Configured exclusion zone",
                        )
                    )
                else:
                    self.named_zones[zone_id] = {
                        "polygon": poly,
                        "spoken_as": spoken,
                        "walkway": is_walkway,
                    }
                    if is_walkway:
                        self.walkway_zones.add(zone_id)
                self.zone_metadata[zone_id] = GroundingZoneMetadata(
                    name=zone_id,
                    spoken_as=spoken,
                    polygon_mm=poly,
                    walkway=is_walkway,
                    exclusion=is_excl,
                )

        # Default camera mounting geometry parameters
        self.camera_height_mm = float(zones_config.get("camera", {}).get("height_mm", 1200.0))
        self.camera_pitch_deg = float(zones_config.get("camera", {}).get("pitch_deg", 30.0))

        # Optional planar homography attached when provided in config
        self.homography = None
        h_raw = zones_config.get("homography", zones_config.get("camera_homography"))
        if h_raw is not None:
            import numpy as np
            from board.grounding.homography import PlanarHomography

            mat = np.asarray(h_raw, dtype=np.float64)
            if mat.shape == (3, 3):
                self.homography = PlanarHomography(mat)

    def polar_to_cartesian(self, angle_deg: float, distance_mm: float) -> Point2D:
        """Convert LiDAR range reading (theta in deg, distance in mm) to Cartesian (x, y)."""
        rad = math.radians(angle_deg)
        x = distance_mm * math.cos(rad)
        y = distance_mm * math.sin(rad)
        return Point2D(x=round(x, 2), y=round(y, 2))

    def is_point_in_polygon(self, pt: Point2D, polygon: List[List[float]]) -> bool:
        """Ray-casting algorithm for point-in-polygon check."""
        n = len(polygon)
        if n < 3:
            return False
        inside = False
        p1x, p1y = polygon[0]
        for i in range(n + 1):
            p2x, p2y = polygon[i % n]
            if pt.y > min(p1y, p2y):
                if pt.y <= max(p1y, p2y):
                    if pt.x <= max(p1x, p2x):
                        if p1y != p2y:
                            xinters = (pt.y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                        if p1x == p2x or pt.x <= xinters:
                            inside = not inside
            p1x, p1y = p2x, p2y
        return inside

    def get_zone_for_point(self, pt: Point2D) -> Optional[str]:
        """Find the semantic named zone containing point pt (excluding exclusion zones)."""
        is_ex, _ = self.check_exclusion(pt)
        if is_ex:
            return None
        for zone_id, zone_data in self.named_zones.items():
            poly = zone_data.get("polygon", [])
            if self.is_point_in_polygon(pt, poly):
                return zone_id
        return None

    def check_exclusion(self, pt: Point2D) -> Tuple[bool, Optional[str]]:
        """Check if point falls within any configured exclusion zone."""
        for ex in self.exclusion_zones:
            if self.is_point_in_polygon(pt, ex.polygon):
                return True, ex.zone_id
        return False, None

    def is_walkway(self, zone_name: Optional[str]) -> bool:
        """Return True if the named zone is marked as a walkway."""
        if not zone_name:
            return False
        return zone_name in self.walkway_zones

    def spoken_as(self, zone_name: Optional[str]) -> str:
        """Return the spoken phrase for a zone, falling back to zone_name."""
        if not zone_name:
            return ""
        meta = self.zone_metadata.get(zone_name)
        if meta is not None and meta.spoken_as:
            return meta.spoken_as
        return zone_name.replace("_", " ")

    def pixel_to_floor(self, u: float, v: float) -> Optional[Point2D]:
        """Project image pixel (u, v) to floor coordinates in mm using calibrated homography."""
        if self.homography is None:
            return None
        return self.homography.pixel_to_floor(u, v)

    def locate_pixel(self, u: float, v: float) -> Dict[str, Any]:
        """Map pixel (u, v) to floor point, exclusion check, zone name, and walkway flag."""
        pt = self.pixel_to_floor(u, v)
        if pt is None:
            return {
                "floor_pt": None,
                "excluded": False,
                "zone": None,
                "walkway": False,
                "spoken_as": "",
            }
        is_ex, ex_id = self.check_exclusion(pt)
        if is_ex:
            return {
                "floor_pt": pt,
                "excluded": True,
                "zone": ex_id,
                "walkway": False,
                "spoken_as": "",
            }
        zone = self.get_zone_for_point(pt)
        return {
            "floor_pt": pt,
            "excluded": False,
            "zone": zone,
            "walkway": self.is_walkway(zone),
            "spoken_as": self.spoken_as(zone),
        }


def load_grounding_from_zones_config(
    zones_cfg: Union[str, Dict[str, Any], Any]
) -> SpatialGroundingEngine:
    """Create a SpatialGroundingEngine from a Stage 3 zones.yaml path, dict, or ZonesConfig.

    Supports both Stage 3 keys (calibration_id, homography, walkway, exclusion, polygon_mm)
    and legacy keys (scan_id, camera_homography, zones dict).
    """
    if isinstance(zones_cfg, str):
        import yaml

        with open(zones_cfg, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ValueError(f"Invalid zones YAML mapping in {zones_cfg}")
        return SpatialGroundingEngine(data)

    if isinstance(zones_cfg, dict):
        return SpatialGroundingEngine(zones_cfg)

    # Support dataclass objects like common.config.ZonesConfig
    calibration_id = getattr(
        zones_cfg, "calibration_id", getattr(zones_cfg, "scan_id", "uncalibrated")
    )
    homography = getattr(
        zones_cfg, "homography", getattr(zones_cfg, "camera_homography", None)
    )
    raw_zones = getattr(zones_cfg, "zones", {})
    normalized_zones: Dict[str, Dict[str, Any]] = {}
    if isinstance(raw_zones, dict):
        for name, z in raw_zones.items():
            poly = getattr(z, "polygon_mm", [])
            normalized_zones[str(name)] = {
                "polygon_mm": [list(pt) for pt in poly],
                "spoken_as": getattr(z, "spoken_as", str(name)),
                "walkway": bool(getattr(z, "walkway", False)),
                "exclusion": bool(getattr(z, "exclusion", False)),
            }
    elif isinstance(raw_zones, list):
        for z in raw_zones:
            if isinstance(z, dict):
                name = str(z["name"])
                normalized_zones[name] = dict(z)
            else:
                name = str(getattr(z, "name"))
                normalized_zones[name] = {
                    "polygon_mm": [list(pt) for pt in getattr(z, "polygon_mm", [])],
                    "spoken_as": getattr(z, "spoken_as", name),
                    "walkway": bool(getattr(z, "walkway", False)),
                    "exclusion": bool(getattr(z, "exclusion", False)),
                }

    cfg_dict: Dict[str, Any] = {
        "calibration_id": calibration_id,
        "homography": homography,
        "image_size": getattr(zones_cfg, "image_size", [640, 480]),
        "reprojection_mm": getattr(zones_cfg, "reprojection_mm", {"mean": 0.0, "max": 0.0}),
        "zones": normalized_zones,
    }
    return SpatialGroundingEngine(cfg_dict)
