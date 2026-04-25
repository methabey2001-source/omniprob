"""Intelligent grouping of points for triple probe simultaneous measurements."""
from typing import List, Tuple, Optional
import numpy as np
from .data_models import Point3D
from utils.logger import get_logger

logger = get_logger(__name__)

try:
    from scipy.spatial import KDTree
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False


def group_triple_probe_points(
    points: List[Point3D],
    axis: str,
    spacing_mm: float,
    tolerance: float = 1e-6
) -> Tuple[List[List[Point3D]], List[Point3D]]:
    """
    Group points into valid triple‑probe measurement stops.
    Returns (groups, ungrouped_points).
    Each group contains [P1, P2, P3] where P1 is the reference (smallest coordinate on axis).
    """
    if len(points) < 3:
        return [], points[:]

    axis_idx = {'x': 0, 'y': 1, 'z': 2}[axis.lower()]
    sorted_pts = sorted(points, key=lambda p: p.as_tuple()[axis_idx])
    n = len(sorted_pts)
    used = [False] * n
    groups = []

    coords = np.array([p.as_tuple() for p in sorted_pts])
    if SCIPY_AVAILABLE:
        tree = KDTree(coords[:, axis_idx].reshape(-1, 1))
    else:
        tree = None

    for i in range(n):
        if used[i]:
            continue
        p1 = sorted_pts[i]
        p1_val = p1.as_tuple()[axis_idx]

        if tree is not None:
            p2_ideal = p1_val + spacing_mm
            p3_ideal = p1_val + 2 * spacing_mm
            idx_p2 = tree.query_ball_point([p2_ideal], tolerance * 2)
            idx_p3 = tree.query_ball_point([p3_ideal], tolerance * 2)
            candidates_p2 = [j for j in idx_p2[0] if not used[j] and j > i]
            candidates_p3 = [j for j in idx_p3[0] if not used[j] and j > i]
        else:
            candidates_p2, candidates_p3 = [], []
            for j in range(i+1, n):
                if used[j]:
                    continue
                val = sorted_pts[j].as_tuple()[axis_idx]
                dist = val - p1_val
                if abs(dist - spacing_mm) <= tolerance:
                    candidates_p2.append(j)
                elif abs(dist - 2*spacing_mm) <= tolerance:
                    candidates_p3.append(j)
                if dist > 2*spacing_mm + tolerance:
                    break

        if candidates_p2 and candidates_p3:
            candidates_p2.sort(key=lambda j: abs(sorted_pts[j].as_tuple()[axis_idx] - (p1_val + spacing_mm)))
            candidates_p3.sort(key=lambda j: abs(sorted_pts[j].as_tuple()[axis_idx] - (p1_val + 2*spacing_mm)))
            p2_idx = candidates_p2[0]
            p3_idx = candidates_p3[0]
            p2_val = sorted_pts[p2_idx].as_tuple()[axis_idx]
            p3_val = sorted_pts[p3_idx].as_tuple()[axis_idx]
            if p1_val < p2_val < p3_val:
                groups.append([p1, sorted_pts[p2_idx], sorted_pts[p3_idx]])
                used[i] = used[p2_idx] = used[p3_idx] = True

    ungrouped = [sorted_pts[i] for i in range(n) if not used[i]]
    return groups, ungrouped