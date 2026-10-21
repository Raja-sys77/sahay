"""board/grounding/homography.py - Camera Pixel to Floor Plane Homography

Calculates and applies planar projective transformation (homography matrix H)
mapping 2D image pixel coordinates (u, v) to physical room floor coordinates
(X, Y) in millimetres.

Uses direct linear transformation (DLT) with 4 or more known ground control points
using pure NumPy without external OpenCV dependency.
"""

from __future__ import annotations
import numpy as np
from typing import List, Tuple, Dict, Any, Optional
from board.grounding.locate import Point2D


class PlanarHomography:
    def __init__(self, matrix_3x3: Optional[np.ndarray] = None):
        if matrix_3x3 is not None:
            if matrix_3x3.shape != (3, 3):
                raise ValueError(f"Homography matrix must be 3x3, got {matrix_3x3.shape}")
            # Normalize so H[2,2] is 1.0 if non-zero
            if abs(matrix_3x3[2, 2]) > 1e-9:
                self.H = matrix_3x3 / matrix_3x3[2, 2]
            else:
                self.H = matrix_3x3
        else:
            self.H = np.eye(3, dtype=np.float64)

    @classmethod
    def compute_from_points(
        cls,
        image_points: List[Tuple[float, float]],
        floor_points_mm: List[Tuple[float, float]]
    ) -> Tuple[PlanarHomography, float]:
        """Compute 3x3 homography matrix using Direct Linear Transform (DLT) via SVD.
        Requires at least 4 point correspondences.
        Returns (homography_instance, mean_reprojection_error_mm).
        """
        n = len(image_points)
        if n < 4 or len(floor_points_mm) < 4 or n != len(floor_points_mm):
            raise ValueError(f"At least 4 point pairs required, got {n} and {len(floor_points_mm)}")

        # Build 2n x 9 matrix A
        A = []
        for (u, v), (x, y) in zip(image_points, floor_points_mm):
            A.append([-u, -v, -1.0, 0.0, 0.0, 0.0, u * x, v * x, x])
            A.append([0.0, 0.0, 0.0, -u, -v, -1.0, u * y, v * y, y])

        A = np.array(A, dtype=np.float64)

        # Solve Ah = 0 via SVD
        _, _, Vt = np.linalg.svd(A)
        h = Vt[-1]
        H = h.reshape((3, 3))
        if abs(H[2, 2]) > 1e-9:
            H = H / H[2, 2]

        inst = cls(H)

        # Calculate reprojection error
        errors = []
        for (u, v), (x, y) in zip(image_points, floor_points_mm):
            pred = inst.pixel_to_floor(u, v)
            err = np.hypot(pred.x - x, pred.y - y)
            errors.append(err)

        mean_error_mm = float(np.mean(errors))
        return inst, round(mean_error_mm, 3)

    def pixel_to_floor(self, u: float, v: float) -> Point2D:
        """Map camera pixel coordinate (u, v) to floor ground coordinate (x, y) in mm."""
        pt_img = np.array([u, v, 1.0], dtype=np.float64)
        pt_floor = self.H @ pt_img
        if abs(pt_floor[2]) < 1e-9:
            raise ZeroDivisionError("Projective singularity: point at infinity on camera-floor plane")
        x = pt_floor[0] / pt_floor[2]
        y = pt_floor[1] / pt_floor[2]
        return Point2D(x=round(float(x), 2), y=round(float(y), 2))

    def floor_to_pixel(self, x: float, y: float) -> Tuple[float, float]:
        """Map floor ground coordinate (x, y) in mm back to camera pixel (u, v)."""
        H_inv = np.linalg.inv(self.H)
        pt_fl = np.array([x, y, 1.0], dtype=np.float64)
        pt_img = H_inv @ pt_fl
        if abs(pt_img[2]) < 1e-9:
            raise ZeroDivisionError("Projective singularity: point at infinity on floor-camera plane")
        u = pt_img[0] / pt_img[2]
        v = pt_img[1] / pt_img[2]
        return round(float(u), 2), round(float(v), 2)

    def to_list(self) -> List[List[float]]:
        return self.H.tolist()
