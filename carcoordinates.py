
from decimal import Decimal, getcontext
import csv
import argparse
from typing import List, Tuple

getcontext().prec = 28  # high precision for stepping

def frange(start: Decimal, stop: Decimal, step: Decimal, inclusive: bool) -> List[Decimal]:
    """Floating range using Decimal to avoid drift. Returns a list of Decimal values.
    If inclusive=True, includes 'stop' when (stop-start) is an exact multiple of step.
    """
    values = []
    if step == 0:
        raise ValueError("Step cannot be zero")
    forward = step > 0
    current = start
    if forward:
        while current < stop or (inclusive and current == stop):
            values.append(current)
            current = current + step
    else:
        while current > stop or (inclusive and current == stop):
            values.append(current)
            current = current + step
    return values

def generate_points(
    xr: Tuple[Decimal, Decimal], xs: Decimal, xinclusive: bool, xdir: str,
    yr: Tuple[Decimal, Decimal], ys: Decimal, yinclusive: bool, ydir: str,
    zr: Tuple[Decimal, Decimal], zs: Decimal, zinclusive: bool, zdir: str,
    priority: List[str],
    offset: Tuple[Decimal, Decimal, Decimal] = (Decimal(0), Decimal(0), Decimal(0)),
    units: str = "mm",
    bound_shape: str = "box",  # 'box' or 'sphere'
    sphere_radius: Decimal = Decimal(0),
    center: Tuple[Decimal, Decimal, Decimal] = (Decimal(0), Decimal(0), Decimal(0)),
) -> List[Tuple[Decimal, Decimal, Decimal]]:
    """Generate 3D points with specified ranges, steps, ordering, and optional bounding filter.
    - priority is an ordered list of axis labels (e.g., ["x", "y", "z"]).
    - xdir, ydir, zdir: 'asc' or 'desc' for sorting per-axis.
    - bound_shape: 'box' (default, uses ranges) or 'sphere' (uses sphere_radius & center).
    Returns a list of (x, y, z) in the requested nesting order.
    """
    xseq = frange(xr[0], xr[1], xs if xdir == 'asc' else -xs, xinclusive)
    yseq = frange(yr[0], yr[1], ys if ydir == 'asc' else -ys, yinclusive)
    zseq = frange(zr[0], zr[1], zs if zdir == 'asc' else -zs, zinclusive)

    axes = {'x': xseq, 'y': yseq, 'z': zseq}

    if sorted(priority) != ['x', 'y', 'z']:
        raise ValueError("priority must be a permutation of ['x', 'y', 'z']")

    pts = []
    a0, a1, a2 = priority
    for v0 in axes[a0]:
        for v1 in axes[a1]:
            for v2 in axes[a2]:
                coords = {'x': None, 'y': None, 'z': None}
                coords[a0] = v0
                coords[a1] = v1
                coords[a2] = v2
                x = coords['x'] + offset[0]
                y = coords['y'] + offset[1]
                z = coords['z'] + offset[2]

                if bound_shape == 'sphere':
                    cx, cy, cz = center
                    dx = x - cx; dy = y - cy; dz = z - cz
                    if (dx*dx + dy*dy + dz*dz) > (sphere_radius * sphere_radius):
                        continue
                pts.append((x, y, z))
    return pts

def write_csv(points: List[Tuple[Decimal, Decimal, Decimal]], path: str, units: str = "mm"):
    with open(path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(["X", "Y", "Z", f"Units={units}"])  # header with units
        for x, y, z in points:
            writer.writerow([str(x), str(y), str(z), ""])

def parse_decimal(value: str) -> Decimal:
    return Decimal(value)

def main():
    parser = argparse.ArgumentParser(description="Generate 3D measurement points CSV for vehicle coordinate system")

    # Ranges
    parser.add_argument('--x-min', required=True, type=parse_decimal)
    parser.add_argument('--x-max', required=True, type=parse_decimal)
    parser.add_argument('--x-step', required=True, type=parse_decimal)
    parser.add_argument('--x-inclusive', action='store_true', help='Include x-max if divisible by step')
    parser.add_argument('--x-dir', choices=['asc', 'desc'], default='asc')

    parser.add_argument('--y-min', required=True, type=parse_decimal)
    parser.add_argument('--y-max', required=True, type=parse_decimal)
    parser.add_argument('--y-step', required=True, type=parse_decimal)
    parser.add_argument('--y-inclusive', action='store_true')
    parser.add_argument('--y-dir', choices=['asc', 'desc'], default='asc')

    parser.add_argument('--z-min', required=True, type=parse_decimal)
    parser.add_argument('--z-max', required=True, type=parse_decimal)
    parser.add_argument('--z-step', required=True, type=parse_decimal)
    parser.add_argument('--z-inclusive', action='store_true')
    parser.add_argument('--z-dir', choices=['asc', 'desc'], default='asc')

    # Priority order
    parser.add_argument('--priority', required=True, help="Axis priority like x>y>z or z>y>x")

    # Offset & units
    parser.add_argument('--x-offset', type=parse_decimal, default=Decimal(0))
    parser.add_argument('--y-offset', type=parse_decimal, default=Decimal(0))
    parser.add_argument('--z-offset', type=parse_decimal, default=Decimal(0))
    parser.add_argument('--units', default='mm')

    # Bounding shape
    parser.add_argument('--bound-shape', choices=['box', 'sphere'], default='box')
    parser.add_argument('--sphere-radius', type=parse_decimal, default=Decimal(0))
    parser.add_argument('--center-x', type=parse_decimal, default=Decimal(0))
    parser.add_argument('--center-y', type=parse_decimal, default=Decimal(0))
    parser.add_argument('--center-z', type=parse_decimal, default=Decimal(0))

    # Output
    parser.add_argument('--out', required=True, help='Output CSV path')

    args = parser.parse_args()

    # Parse priority
    prio = args.priority.lower().replace(' ', '')
    if '>' in prio:
        prio_list = prio.split('>')
    elif ',' in prio:
        prio_list = prio.split(',')
    else:
        prio_list = list(prio)
    if len(prio_list) != 3:
        raise ValueError("priority must include exactly three axes (x,y,z)")

    points = generate_points(
        (args.x_min, args.x_max), args.x_step, args.x_inclusive, args.x_dir,
        (args.y_min, args.y_max), args.y_step, args.y_inclusive, args.y_dir,
        (args.z_min, args.z_max), args.z_step, args.z_inclusive, args.z_dir,
        prio_list,
        (args.x_offset, args.y_offset, args.z_offset),
        args.units,
        args.bound_shape,
        args.sphere_radius,
        (args.center_x, args.center_y, args.center_z)
    )

    write_csv(points, args.out, args.units)

if __name__ == '__main__':
    main()
