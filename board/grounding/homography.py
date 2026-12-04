"""board/grounding/homography.py - Camera Pixel to Floor Plane Homography

Calculates and applies planar projective transformation (homography matrix H)
mapping 2D image pixel coordinates (u, v) to physical room floor coordinates
(X, Y) in millimetres.

Uses direct linear transformation (DLT) with 4 or more known ground control points
using pure NumPy without mandatory OpenCV dependency.
"""

from __future__ import annotations

from typing import List, Optional, Tuple
import numpy as np

from board.grounding.locate import Point2D


class PlanarHomography:
    def __init__(self, matrix_3x3: Optional[np.ndarray] = None):
        if matrix_3x3 is not None:
            mat = np.asarray(matrix_3x3, dtype=np.float64)
            if mat.shape != (3, 3):
                raise ValueError(f"Homography matrix must be 3x3, got {mat.shape}")
            if abs(mat[2, 2]) > 1e-9:
                self.H = mat / mat[2, 2]
            else:
                self.H = mat.copy()
        else:
            self.H = np.eye(3, dtype=np.float64)
        self._H_inv: Optional[np.ndarray] = None

    @property
    def H_inv(self) -> np.ndarray:
        if self._H_inv is None:
            self._H_inv = np.linalg.inv(self.H)
        return self._H_inv

    @classmethod
    def compute_from_points(
        cls,
        image_points: List[Tuple[float, float]],
        floor_points_mm: List[Tuple[float, float]],
    ) -> Tuple[PlanarHomography, float]:
        """Compute 3x3 homography matrix using Direct Linear Transform (DLT) via SVD.

        Requires at least 4 point correspondences.
        Returns (homography_instance, mean_reprojection_error_mm).
        """
        n = len(image_points)
        if n < 4 or len(floor_points_mm) < 4 or n != len(floor_points_mm):
            raise ValueError(
                f"At least 4 point pairs required, got {n} and {len(floor_points_mm)}"
            )

        # Normalize coordinates (Hartley normalization) for numerical conditioning
        img_arr = np.asarray(image_points, dtype=np.float64)
        flr_arr = np.asarray(floor_points_mm, dtype=np.float64)

        def _norm_transform(pts: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
            mean = pts.mean(axis=0)
            centered = pts - mean
            mean_dist = float(np.mean(np.hypot(centered[:, 0], centered[:, 1])))
            scale = math_sqrt2 / mean_dist if mean_dist > 1e-9 else 1.0
            T = np.array(
                [
                    [scale, 0.0, -scale * mean[0]],
                    [0.0, scale, -scale * mean[1]],
                    [0.0, 0.0, 1.0],
                ],
                dtype=np.float64,
            )
            pts_h = np.column_stack([pts, np.ones(len(pts), dtype=np.float64)])
            pts_n = (T @ pts_h.T).T
            return T, pts_n[:, :2]

        math_sqrt2 = float(np.sqrt(2.0))
        T_img, img_n = _norm_transform(img_arr)
        T_flr, flr_n = _norm_transform(flr_arr)

        A = []
        for (u, v), (x, y) in zip(img_n, flr_n):
            A.append([-u, -v, -1.0, 0.0, 0.0, 0.0, u * x, v * x, x])
            A.append([0.0, 0.0, 0.0, -u, -v, -1.0, u * y, v * y, y])

        A_mat = np.asarray(A, dtype=np.float64)
        _, _, Vt = np.linalg.svd(A_mat)
        H_norm = Vt[-1].reshape((3, 3))
        H = np.linalg.inv(T_flr) @ H_norm @ T_img
        if abs(H[2, 2]) > 1e-9:
            H = H / H[2, 2]

        inst = cls(H)

        errors = []
        for (u, v), (x, y) in zip(image_points, floor_points_mm):
            pred = inst.pixel_to_floor(u, v)
            err = float(np.hypot(pred.x - x, pred.y - y))
            errors.append(err)

        mean_error_mm = float(np.mean(errors))
        return inst, round(mean_error_mm, 3)

    def pixel_to_floor(self, u: float, v: float) -> Point2D:
        """Map camera pixel coordinate (u, v) to floor ground coordinate (x, y) in mm."""
        pt_img = np.array([u, v, 1.0], dtype=np.float64)
        pt_floor = self.H @ pt_img
        if abs(pt_floor[2]) < 1e-9:
            raise ZeroDivisionError(
                "Projective singularity: point at infinity on camera-floor plane"
            )
        x = pt_floor[0] / pt_floor[2]
        y = pt_floor[1] / pt_floor[2]
        return Point2D(x=round(float(x), 2), y=round(float(y), 2))

    def pixels_to_floor_batch(self, uv: np.ndarray) -> np.ndarray:
        """Vectorized mapping of (N, 2) pixel coords to (N, 2) floor coords in mm."""
        pts = np.asarray(uv, dtype=np.float64)
        if pts.size == 0:
            return np.empty((0, 2), dtype=np.float64)
        ones = np.ones((pts.shape[0], 1), dtype=np.float64)
        hom = np.hstack([pts, ones])
        res = (self.H @ hom.T).T
        denom = np.where(np.abs(res[:, 2:3]) < 1e-9, 1e-9, res[:, 2:3])
        return res[:, :2] / denom

    def floor_to_pixel(self, x: float, y: float) -> Tuple[float, float]:
        """Map floor ground coordinate (x, y) in mm back to camera pixel (u, v)."""
        pt_fl = np.array([x, y, 1.0], dtype=np.float64)
        pt_img = self.H_inv @ pt_fl
        if abs(pt_img[2]) < 1e-9:
            raise ZeroDivisionError(
                "Projective singularity: point at infinity on floor-camera plane"
            )
        u = pt_img[0] / pt_img[2]
        v = pt_img[1] / pt_img[2]
        return round(float(u), 2), round(float(v), 2)

    def floor_to_pixels_batch(self, xy_mm: np.ndarray) -> np.ndarray:
        """Vectorized mapping of (N, 2) floor coords in mm to (N, 2) image pixels."""
        pts = np.asarray(xy_mm, dtype=np.float64)
        if pts.size == 0:
            return np.empty((0, 2), dtype=np.float64)
        ones = np.ones((pts.shape[0], 1), dtype=np.float64)
        hom = np.hstack([pts, ones])
        res = (self.H_inv @ hom.T).T
        denom = np.where(np.abs(res[:, 2:3]) < 1e-9, 1e-9, res[:, 2:3])
        return res[:, :2] / denom

    def blob_area_cm2(
        self,
        blob_mask: np.ndarray,
        bbox: Tuple[int, int, int, int],
        mm_per_px: float = 10.0,
    ) -> float:
        """Compute physical floor area (cm^2) by warping blob to floor plane at mm_per_px.

        At 10 mm/px, each floor-plane pixel equals 100 mm^2 = 1.0 cm^2.
        """
        x, y, w, h = [int(v) for v in bbox]
        if w <= 0 or h <= 0:
            return 0.0
        img_h, img_w = blob_mask.shape[:2]
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(img_w, x + w)
        y1 = min(img_h, y + h)
        if x1 <= x0 or y1 <= y0:
            return 0.0

        sub_mask = blob_mask[y0:y1, x0:x1] > 0
        if not np.any(sub_mask):
            return 0.0

        # Project bounding box corners + foreground pixels to find floor bounds
        ys, xs = np.nonzero(sub_mask)
        xs = xs + x0
        ys = ys + y0
        fg_pts = np.column_stack([xs.astype(np.float64), ys.astype(np.float64)])
        flr_pts = self.pixels_to_floor_batch(fg_pts)

        min_x = float(np.min(flr_pts[:, 0]))
        max_x = float(np.max(flr_pts[:, 0]))
        min_y = float(np.min(flr_pts[:, 1]))
        max_y = float(np.max(flr_pts[:, 1]))

        # Guard against degenerate or extreme horizon projections
        span_x = max_x - min_x
        span_y = max_y - min_y
        if span_x <= 0 or span_y <= 0:
            return float(np.sum(sub_mask)) * ((mm_per_px * mm_per_px) / 100.0)

        grid_w = max(1, min(1000, int(np.ceil(span_x / mm_per_px)) + 1))
        grid_h = max(1, min(1000, int(np.ceil(span_y / mm_per_px)) + 1))
        step_x = span_x / max(1, grid_w - 1) if grid_w * mm_per_px < span_x else mm_per_px
        step_y = span_y / max(1, grid_h - 1) if grid_h * mm_per_px < span_y else mm_per_px

        gx = np.arange(grid_w, dtype=np.float64) * step_x + min_x
        gy = np.arange(grid_h, dtype=np.float64) * step_y + min_y
        xx, yy = np.meshgrid(gx, gy)
        floor_grid = np.column_stack([xx.ravel(), yy.ravel()])
        img_grid = self.floor_to_pixels_batch(floor_grid)

        iu = np.rint(img_grid[:, 0]).astype(np.int64)
        iv = np.rint(img_grid[:, 1]).astype(np.int64)
        valid = (iu >= x0) & (iu < x1) & (iv >= y0) & (iv < y1)
        count = 0
        if np.any(valid):
            iu_v = iu[valid]
            iv_v = iv[valid]
            count = int(np.sum(blob_mask[iv_v, iu_v] > 0))

        cell_area_cm2 = (step_x * step_y) / 100.0
        return round(count * cell_area_cm2, 2)

    def to_list(self) -> List[List[float]]:
        return self.H.tolist()
