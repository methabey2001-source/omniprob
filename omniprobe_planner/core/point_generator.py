"""Point generation from CSV or parametric grid."""
import csv
import re
from typing import List, Optional, Tuple
import numpy as np

from .data_models import Point3D
from utils.logger import get_logger

logger = get_logger(__name__)


def parse_number_cell(s: str) -> Optional[float]:
    """Robustly parse a number from CSV (supports EU/US format)."""
    if not s or s.lower() in ('nan', 'null', 'none'):
        return None
    s = s.strip().replace('\u2212', '-').replace('\u2013', '-')
    m = re.search(r"[\-\+]?\d+(?:[.,]\d+)?(?:[eE][\+\-]?\d+)?", s)
    if m:
        s = m.group(0)
    comma_cnt = s.count(',')
    dot_cnt = s.count('.')
    if comma_cnt == 1 and dot_cnt == 0:
        s = s.replace(',', '.')
    elif comma_cnt >= 1 and dot_cnt >= 1:
        s = s.replace(',', '')
    elif comma_cnt == 0 and dot_cnt == 0:
        pass
    else:
        s = s.replace(',', '')
    try:
        return float(s)
    except ValueError:
        logger.warning(f"Failed to parse number: {s}")
        return None


def load_points_from_csv(file_path: str, delimiter: str = ';') -> List[Point3D]:
    """Load points from CSV file. Expects columns: X, Y, Z (optional ID)."""
    points = []
    with open(file_path, 'r', encoding='utf-8-sig') as f:
        sample = f.read(1024)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=',;|\t')
            actual_delim = dialect.delimiter
        except:
            actual_delim = delimiter

        reader = csv.reader(f, delimiter=actual_delim)
        header = next(reader, None)
        if not header:
            raise ValueError("Empty CSV file")

        has_id = any(h.strip().upper() == 'ID' for h in header[:4])

        for row in reader:
            if len(row) < 3:
                continue
            try:
                if has_id and len(row) >= 4:
                    pid = row[0].strip()
                    x = parse_number_cell(row[1])
                    y = parse_number_cell(row[2])
                    z = parse_number_cell(row[3])
                else:
                    pid = None
                    x = parse_number_cell(row[0])
                    y = parse_number_cell(row[1])
                    z = parse_number_cell(row[2])
                if x is not None and y is not None and z is not None:
                    points.append(Point3D(x, y, z, pid))
            except Exception:
                continue

    # Remove duplicates
    unique = {}
    for p in points:
        key = (round(p.x, 6), round(p.y, 6), round(p.z, 6))
        if key not in unique:
            unique[key] = p
    return list(unique.values())


def generate_grid_points(
    x_min: float, x_max: float, x_step: float, x_dir: str,
    y_min: float, y_max: float, y_step: float, y_dir: str,
    z_min: float, z_max: float, z_step: float, z_dir: str,
    priority: List[str],
    plane_axis: Optional[str] = None,
    plane_value: Optional[float] = None
) -> List[Point3D]:
    """Generate a structured grid with optional plane constraint."""
    def frange(start, stop, step, direction):
        vals = []
        if direction == 'asc':
            cur = start
            while cur <= stop + 1e-9:
                vals.append(cur)
                cur += step
        else:
            cur = start
            while cur >= stop - 1e-9:
                vals.append(cur)
                cur -= step
        return vals

    if plane_axis == 'x' and plane_value is not None:
        x_seq = [plane_value]
    else:
        x_seq = frange(x_min, x_max, x_step, x_dir)

    if plane_axis == 'y' and plane_value is not None:
        y_seq = [plane_value]
    else:
        y_seq = frange(y_min, y_max, y_step, y_dir)

    if plane_axis == 'z' and plane_value is not None:
        z_seq = [plane_value]
    else:
        z_seq = frange(z_min, z_max, z_step, z_dir)

    axes_map = {'x': x_seq, 'y': y_seq, 'z': z_seq}
    a0, a1, a2 = priority

    points = []
    for v0 in axes_map[a0]:
        for v1 in axes_map[a1]:
            for v2 in axes_map[a2]:
                coords = {a0: v0, a1: v1, a2: v2}
                points.append(Point3D(coords['x'], coords['y'], coords['z']))
    return points