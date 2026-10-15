"""Tests for Spatial Grounding Engine (Worker C - Phase 4 prep).
Verifies polar-to-Cartesian conversion, polygon ray-casting, zone lookup, and exclusion zones.
"""
import pytest
from board.grounding.locate import SpatialGroundingEngine, Point2D

@pytest.fixture
def zones_config():
    return {
        "camera": {"height_mm": 1200.0, "pitch_deg": 30.0},
        "zones": {
            "near_door": {
                "polygon": [[0.0, 0.0], [2000.0, 0.0], [2000.0, 2000.0], [0.0, 2000.0]],
                "spoken_name": "near the front door"
            },
            "couch_area": {
                "polygon": [[3000.0, 3000.0], [5000.0, 3000.0], [5000.0, 5000.0], [3000.0, 5000.0]],
                "spoken_name": "near the couch"
            }
        },
        "exclusion_zones": [
            {
                "zone_id": "shrine",
                "polygon": [[100.0, 100.0], [500.0, 100.0], [500.0, 500.0], [100.0, 500.0]],
                "reason": "Exclusion prayer altar"
            }
        ]
    }

def test_polar_to_cartesian(zones_config):
    engine = SpatialGroundingEngine(zones_config)
    
    # 0 deg (along x axis)
    p0 = engine.polar_to_cartesian(0.0, 1000.0)
    assert p0.x == 1000.0
    assert p0.y == 0.0
    
    # 90 deg (along y axis)
    p90 = engine.polar_to_cartesian(90.0, 1000.0)
    assert abs(p90.x) < 1e-2
    assert p90.y == 1000.0

def test_point_in_polygon_and_zones(zones_config):
    engine = SpatialGroundingEngine(zones_config)
    
    # Point inside 'near_door'
    inside_pt = Point2D(x=1000.0, y=1000.0)
    assert engine.get_zone_for_point(inside_pt) == "near_door"
    
    # Point in unmapped area
    outside_pt = Point2D(x=7000.0, y=7000.0)
    assert engine.get_zone_for_point(outside_pt) is None

def test_exclusion_detection(zones_config):
    engine = SpatialGroundingEngine(zones_config)
    
    # Point inside shrine exclusion zone
    shrine_pt = Point2D(x=200.0, y=200.0)
    is_ex, zone_id = engine.check_exclusion(shrine_pt)
    assert is_ex is True
    assert zone_id == "shrine"
    
    # Point outside exclusion
    clear_pt = Point2D(x=1500.0, y=1500.0)
    is_ex, zone_id = engine.check_exclusion(clear_pt)
    assert is_ex is False
    assert zone_id is None
