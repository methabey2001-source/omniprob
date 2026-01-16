
# Interactive vehicle measurement points CSV generator (minimal)
from __future__ import annotations
from decimal import Decimal, getcontext
import csv
from typing import List, Tuple, Optional

getcontext().prec = 28  # high precision for stepping

def frange(start: Decimal, stop: Decimal, step: Decimal, inclusive: bool) -> List[Decimal]:
    """Return a Decimal-based range. Includes 'stop' only if inclusive=True and it lands on a step."""
    if step == 0:
        raise ValueError("Step cannot be zero")
    values: List[Decimal] = []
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

def parse_priority(s: str) -> List[str]:
    s = s.strip().lower().replace(' ', '')
    if '>' in s:
        parts = s.split('>')
    elif ',' in s:
        parts = s.split(',')
    else:
        parts = list(s)
    if sorted(parts) != ['x', 'y', 'z'] or len(parts) != 3:
        raise ValueError("Priority must be a permutation of x,y,z (e.g., x>y>z)")
    return parts

def ask_decimal(prompt: str) -> Decimal:
    while True:
        val = input(prompt).strip()
        try:
            return Decimal(val)
        except Exception:
            print("Please enter a numeric value using '.' as decimal separator (e.g., 1000 or 12.5).")

def ask_choice(prompt: str, choices: List[str], default: Optional[str] = None) -> str:
    choices_l = [c.lower() for c in choices]
    label = prompt + (f" [{'/'.join(choices)}]" + (f" (default {default})" if default else "")) + ": "
    while True:
        val = input(label).strip().lower()
        if not val and default:
            return default
        if val in choices_l:
            return val
        print(f"Please choose one of: {', '.join(choices)}")

def ask_bool(prompt: str, default: bool = False) -> bool:
    while True:
        val = input(f"{prompt} [{'Y/n' if default else 'y/N'}]: ").strip().lower()
        if val == '':
            return default
        if val in ('y', 'yes', 'true', '1'):
            return True
        if val in ('n', 'no', 'false', '0'):
            return False
        print("Please answer y or n.")

def generate_points(
    xr: Tuple[Decimal, Decimal], xs: Decimal, xinclusive: bool, xdir: str,
    yr: Tuple[Decimal, Decimal], ys: Decimal, yinclusive: bool, ydir: str,
    zr: Tuple[Decimal, Decimal], zs: Decimal, zinclusive: bool, zdir: str,
    priority: List[str],
) -> List[Tuple[Decimal, Decimal, Decimal]]:
    xseq = frange(xr[0], xr[1], xs if xdir == 'asc' else -xs, xinclusive)
    yseq = frange(yr[0], yr[1], ys if ydir == 'asc' else -ys, yinclusive)
    zseq = frange(zr[0], zr[1], zs if zdir == 'asc' else -zs, zinclusive)
    axes = {'x': xseq, 'y': yseq, 'z': zseq}

    a0, a1, a2 = priority
    pts: List[Tuple[Decimal, Decimal, Decimal]] = []
    for v0 in axes[a0]:
        for v1 in axes[a1]:
            for v2 in axes[a2]:
                pts.append((v0, v1, v2))
    return pts

def write_csv(points: List[Tuple[Decimal, Decimal, Decimal]], path: str, units: str = "mm", delimiter: str = ';'):
    """Write points to CSV with chosen delimiter (semicolon default)."""
    with open(path, 'w', newline='') as f:
        writer = csv.writer(f, delimiter=delimiter)
        writer.writerow(["X", "Y", "Z", f"Units={units}"])  # header
        for x, y, z in points:
            writer.writerow([str(x), str(y), str(z), ""])

def main():
    print("\nInteractive vehicle measurement points CSV generator (minimal)")
    print("(Enter numbers with '.' as decimal separator; press Enter for defaults where shown)\n")

    # Units and delimiter (semicolon default)
    units = input("Units [mm]: ").strip() or 'mm'
    delimiter_choice = ask_choice("CSV delimiter", [',', ';'], default=';')

    # X-axis
    print("\nX-axis range and step")
    x_min = ask_decimal("x-min: ")
    x_max = ask_decimal("x-max: ")
    x_step = ask_decimal("x-step: ")
    x_inclusive = ask_bool("Include x-max when divisible by step?", default=True)
    x_dir = ask_choice("x direction", ['asc', 'desc'], default='asc')

    # Y-axis
    print("\nY-axis range and step")
    y_min = ask_decimal("y-min: ")
    y_max = ask_decimal("y-max: ")
    y_step = ask_decimal("y-step: ")
    y_inclusive = ask_bool("Include y-max when divisible by step?", default=True)
    y_dir = ask_choice("y direction", ['asc', 'desc'], default='asc')

    # Z-axis
    print("\nZ-axis range and step")
    z_min = ask_decimal("z-min: ")
    z_max = ask_decimal("z-max: ")
    z_step = ask_decimal("z-step: ")
    z_inclusive = ask_bool("Include z-max when divisible by step?", default=True)
    z_dir = ask_choice("z direction", ['asc', 'desc'], default='asc')

    # Priority
    prio_str = input("Axis priority (e.g., x>y>z or z>y>x): ")
    priority = parse_priority(prio_str)

    # Output path
    out_path = input("\nOutput CSV path (e.g., C:\\path\\points.csv): ").strip()

    # Generate
    points = generate_points(
        (x_min, x_max), x_step, x_inclusive, x_dir,
        (y_min, y_max), y_step, y_inclusive, y_dir,
        (z_min, z_max), z_step, z_inclusive, z_dir,
        priority,
    )

    # Preview and write
    print(f"\nWill write {len(points)} points to: {out_path}")
    if len(points) == 0:
        print("Warning: No points generated. Check your ranges/steps.")
    write_csv(points, out_path, units=units, delimiter=delimiter_choice)
    print("Done.")

if __name__ == '__main__':
    main()



    