"""Route optimization using Manhattan distance and nearest neighbour + 2-opt."""
from typing import List, Tuple, Optional
import numpy as np

from .data_models import Point3D, RouteResult
from .triple_grouping import group_triple_probe_points
from utils.logger import get_logger

logger = get_logger(__name__)


def manhattan_distance(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    return abs(a[0]-b[0]) + abs(a[1]-b[1]) + abs(a[2]-b[2])


def nearest_neighbor_tour(points: List[Point3D], start_idx: int = 0) -> List[int]:
    n = len(points)
    visited = [False] * n
    tour = [start_idx]
    visited[start_idx] = True
    for _ in range(n-1):
        curr = tour[-1]
        best_dist = float('inf')
        best_j = -1
        for j in range(n):
            if not visited[j]:
                d = manhattan_distance(points[curr].as_tuple(), points[j].as_tuple())
                if d < best_dist:
                    best_dist = d
                    best_j = j
        if best_j != -1:
            tour.append(best_j)
            visited[best_j] = True
    return tour


def two_opt_optimize(points: List[Point3D], tour: List[int], max_iter: int = 100) -> List[int]:
    n = len(tour)
    if n <= 3:
        return tour
    improved = True
    iteration = 0
    best = tour[:]
    best_dist = sum(manhattan_distance(points[best[i]].as_tuple(), points[best[i+1]].as_tuple())
                    for i in range(len(best)-1))
    while improved and iteration < max_iter:
        improved = False
        iteration += 1
        for i in range(1, n-2):
            for k in range(i+1, n-1):
                new_tour = best[:i] + best[i:k+1][::-1] + best[k+1:]
                new_dist = sum(manhattan_distance(points[new_tour[j]].as_tuple(),
                                                  points[new_tour[j+1]].as_tuple())
                               for j in range(len(new_tour)-1))
                if new_dist < best_dist:
                    best = new_tour
                    best_dist = new_dist
                    improved = True
                    break
            if improved:
                break
    return best


def optimize_single_probe(
    points: List[Point3D],
    start_xyz: Optional[Tuple[float, float, float]] = None,
    closed_loop: bool = False
) -> RouteResult:
    if not points:
        raise ValueError("No points to optimize")
    if start_xyz is not None:
        start_idx = min(range(len(points)),
                        key=lambda i: manhattan_distance(points[i].as_tuple(), start_xyz))
    else:
        start_idx = 0

    tour = nearest_neighbor_tour(points, start_idx)
    tour = two_opt_optimize(points, tour)

    ordered = [[points[i]] for i in tour]
    total = sum(manhattan_distance(points[tour[i]].as_tuple(), points[tour[i+1]].as_tuple())
                for i in range(len(tour)-1))
    if closed_loop and len(tour) > 1:
        total += manhattan_distance(points[tour[-1]].as_tuple(), points[tour[0]].as_tuple())

    return RouteResult(
        tour=tour,
        ordered_measurements=ordered,
        total_distance=total,
        closed_loop=closed_loop,
        distance_metric='manhattan',
        probe_type='single'
    )


def optimize_triple_probe(
    points: List[Point3D],
    axis: str,
    spacing_mm: float,
    start_xyz: Optional[Tuple[float, float, float]] = None,
    closed_loop: bool = False
) -> RouteResult:
    groups, ungrouped = group_triple_probe_points(points, axis, spacing_mm)
    if not groups:
        raise ValueError("No valid triple-probe groups could be formed. Check spacing and axis.")
    logger.info(f"Formed {len(groups)} groups, {len(ungrouped)} points left ungrouped")

    ref_points = [g[0] for g in groups]
    if not ref_points:
        raise ValueError("No reference points available for routing")

    if start_xyz is not None:
        start_idx = min(range(len(ref_points)),
                        key=lambda i: manhattan_distance(ref_points[i].as_tuple(), start_xyz))
    else:
        start_idx = 0

    tour = nearest_neighbor_tour(ref_points, start_idx)
    tour = two_opt_optimize(ref_points, tour)

    ordered = [groups[i] for i in tour]
    total = sum(manhattan_distance(ref_points[tour[i]].as_tuple(), ref_points[tour[i+1]].as_tuple())
                for i in range(len(tour)-1))
    if closed_loop and len(tour) > 1:
        total += manhattan_distance(ref_points[tour[-1]].as_tuple(), ref_points[tour[0]].as_tuple())

    efficiency = (len(groups)*3 / len(points)) * 100 if points else 0
    return RouteResult(
        tour=tour,
        ordered_measurements=ordered,
        total_distance=total,
        closed_loop=closed_loop,
        distance_metric='manhattan',
        probe_type='triple',
        reference_axis=axis,
        spacing_mm=spacing_mm,
        num_groups=len(groups),
        measurement_efficiency=efficiency,
        ungrouped_points=len(ungrouped)
    )