"""Shared data structures for points and route results."""
from dataclasses import dataclass
from typing import List, Tuple, Optional

@dataclass
class Point3D:
    x: float
    y: float
    z: float
    id: Optional[str] = None

    def as_tuple(self) -> Tuple[float, float, float]:
        return (self.x, self.y, self.z)

    @staticmethod
    def from_tuple(t: Tuple[float, float, float], pid: Optional[str] = None) -> 'Point3D':
        return Point3D(t[0], t[1], t[2], pid)


@dataclass
class RouteResult:
    """Result of route optimization."""
    tour: List[int]                     # indices into original points list
    ordered_measurements: List[List[Point3D]]  # for single: each list has one Point3D
    total_distance: float
    closed_loop: bool
    distance_metric: str
    probe_type: str                     # 'single' or 'triple'
    # Triple probe specific
    reference_axis: Optional[str] = None
    spacing_mm: Optional[float] = None
    num_groups: Optional[int] = None
    measurement_efficiency: Optional[float] = None
    ungrouped_points: Optional[int] = None