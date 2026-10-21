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

def test_camera_pixel_to_floor_homography():
    """Verify camera-pixel to floor-plane homography transformation and reprojection error."""
    from board.grounding.homography import PlanarHomography
    
    # 4 synthetic ground control points
    img_points = [(480.0, 720.0), (1440.0, 720.0), (1200.0, 360.0), (720.0, 360.0)]
    floor_points = [(500.0, 1000.0), (3500.0, 1000.0), (3500.0, 3500.0), (500.0, 3500.0)]
    
    homo, mean_err_mm = PlanarHomography.compute_from_points(img_points, floor_points)
    
    # Reprojection error should be sub-millimetre on synthetic correspondences
    assert mean_err_mm < 1.0, f"Reprojection error too high: {mean_err_mm} mm"
    
    # Test forward projection
    for (u, v), (x, y) in zip(img_points, floor_points):
        pred_pt = homo.pixel_to_floor(u, v)
        assert abs(pred_pt.x - x) < 0.5
        assert abs(pred_pt.y - y) < 0.5

    # Test inverse projection
    u_rec, v_rec = homo.floor_to_pixel(500.0, 1000.0)
    assert abs(u_rec - 480.0) < 0.5
    assert abs(v_rec - 720.0) < 0.5
