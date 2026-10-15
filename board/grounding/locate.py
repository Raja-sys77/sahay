"""board/grounding/locate.py - Spatial Grounding Engine

Maps 2D image coordinates (u, v) and LiDAR polar scan data (theta, distance)
to metric room floor coordinates (x, y) in millimetres.
Evaluates which semantic zone (e.g., 'near_door', 'table_area') a point belongs to,
and detects if it falls inside any exclusion zone.
"""

from __future__ import annotations
import math
from dataclasses import dataclass
from typing import List, Tuple, Dict, Any, Optional


@dataclass(frozen=True)
class Point2D:
    x: float
    y: float


@dataclass(frozen=True)
class GroundingExclusionZone:
    zone_id: str
    polygon: List[List[float]]
    reason: str = ""


class SpatialGroundingEngine:
    def __init__(self, zones_config: Dict[str, Any]):
        self.zones_cfg = zones_config
        self.named_zones = zones_config.get("zones", {})
        self.exclusion_zones = [
            GroundingExclusionZone(**z) for z in zones_config.get("exclusion_zones", [])
        ]
        # Camera to floor homography / calibration parameters
        # Default placeholder parameters for height and pitch angle
        self.camera_height_mm = float(zones_config.get("camera", {}).get("height_mm", 1200.0))
        self.camera_pitch_deg = float(zones_config.get("camera", {}).get("pitch_deg", 30.0))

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
        """Find the semantic named zone containing point pt."""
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
