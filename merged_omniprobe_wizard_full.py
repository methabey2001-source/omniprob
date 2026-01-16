
# -*- coding: utf-8 -*-
"""
Merged Omniprobe Wizard (Full)
==============================

This is a comprehensive, production-quality, two-step Tkinter wizard that
combines your classic "gui.py" generator and "omniprobe_traverse_gui.py"
planner with substantial improvements:

Step 1 — Generate or Upload CSV of 3D points
    - High-precision stepping via Decimal to avoid float drift
    - Axis priority (x>y>z etc.), asc/desc ordering, inclusive max (exact multiples only)
    - Units & delimiter selection; optional point IDs (P0001..)
    - Upload an existing CSV instead of generating (shared path to Step 2)
    - Save/Load presets (JSON)
    - Progress bar & status messages (validation and helpful warnings)

Step 2 — Plan, Visualize & Simulate Omniprobe Traverse
    - Robust CSV parsing (EU/German numeric formats with comma decimals, Unicode minus)
    - Single omniprobe or triple-probe "bar" grouping along X/Y/Z with spacing & tolerance
    - Route optimization: Nearest Neighbor + 2-Opt (Euclidean/Manhattan)
    - Visualization:
        * STRICT lazy import of Matplotlib (bind TkAgg only in visualize step)
        * Show actual backend errors (missing tk, wrong interpreter) instead of generic messages
        * Gridlines for easier visual interpretation
        * Fallback to a pure Tkinter Canvas top-down XY visualization when Matplotlib/TkAgg isn't available
    - Animation:
        * Play / Stop / Reset controls
        * Works in both Matplotlib and Canvas modes
    - Export Route CSV: StopIndex;ID(optional);X;Y;Z (preserves IDs)
    - Preset Save/Load (JSON)

Design Notes
------------
- All Matplotlib imports happen strictly inside the visualization step to
  minimize import failures at startup and to surface precise backend errors.
- If visualization backend errors persist (e.g., headless environment), a
  graceful fallback uses Tk Canvas without Matplotlib to provide an XY
  top-down route view, including gridlines and animated probe path.
- Plenty of inline comments and docstrings for maintainability.

Run:
    python merged_omniprobe_wizard_full.py

Requirements:
    - Python 3.8+
    - Tkinter (bundled with most Python builds or via OS packages)
    - Matplotlib (optional, for 3D plotting); not required for Canvas fallback
      If missing, the app shows a clear error and uses Canvas fallback.

"""

from __future__ import annotations

# Standard Library Imports
import csv
import json
import math
import os
import re
import sys
import tkinter as tk
from decimal import Decimal, InvalidOperation, getcontext
from typing import Dict, List, Optional, Set, Tuple
from tkinter import filedialog, messagebox, ttk

# ---------------------------------------------------------------------------
# Global Configuration & Precision
# ---------------------------------------------------------------------------

# Increase Decimal precision to avoid float stepping drift in sequences
getcontext().prec = 28

# ---------------------------------------------------------------------------
# Utility Functions (Generator)
# ---------------------------------------------------------------------------

def frange(start: Decimal, stop: Decimal, step: Decimal, inclusive: bool) -> List[Decimal]:
    """
    Create a high-precision numeric sequence using Decimal.

    Args:
        start: Decimal start value.
        stop: Decimal stop value.
        step: Decimal step size (cannot be zero).
        inclusive: Include stop if it falls exactly on a step boundary.

    Returns:
        List[Decimal]: Sequence from start to stop.
    """
    if step == 0:
        raise ValueError("Step cannot be zero")
    values: List[Decimal] = []
    current = start
    if step > 0:
        while current < stop or (inclusive and current == stop):
            values.append(current)
            current = current + step
    else:
        while current > stop or (inclusive and current == stop):
            values.append(current)
            current = current + step
    return values


def parse_priority(s: str) -> List[str]:
    """
    Parse a priority string like 'x>y>z', 'y>z>x', etc. into ['x','y','z'] order.

    Raises ValueError if not a permutation of x,y,z.
    """
    s = s.strip().lower().replace(" ", "")
    if ">" in s:
        parts = s.split(">")
    elif "," in s:
        parts = s.split(",")
    else:
        parts = list(s)
    if len(parts) != 3 or sorted(parts) != ["x", "y", "z"]:
        raise ValueError("Priority must be a permutation of x,y,z (e.g., x>y>z).")
    return parts


def generate_points(
    xr: Tuple[Decimal, Decimal], xs: Decimal, xinclusive: bool, xdir: str,
    yr: Tuple[Decimal, Decimal], ys: Decimal, yinclusive: bool, ydir: str,
    zr: Tuple[Decimal, Decimal], zs: Decimal, zinclusive: bool, zdir: str,
    priority: List[str],
) -> List[Tuple[Decimal, Decimal, Decimal]]:
    """
    Generate points across X/Y/Z axes per priority using Decimal stepping.

    Args:
        xr, xs, xinclusive, xdir: X-axis range, step, inclusive, direction ('asc'/'desc')
        yr, ys, yinclusive, ydir: Y-axis range, step, inclusive, direction ('asc'/'desc')
        zr, zs, zinclusive, zdir: Z-axis range, step, inclusive, direction ('asc'/'desc')
        priority: e.g. ['x','y','z'], controlling nested loops order.

    Returns:
        List of (x,y,z) Decimal tuples in selected order.
    """
    xseq = frange(xr[0], xr[1], xs if xdir == "asc" else -xs, xinclusive)
    yseq = frange(yr[0], yr[1], ys if ydir == "asc" else -ys, yinclusive)
    zseq = frange(zr[0], zr[1], zs if zdir == "asc" else -zs, zinclusive)
    axes = {"x": xseq, "y": yseq, "z": zseq}
    a0, a1, a2 = priority
    points: List[Tuple[Decimal, Decimal, Decimal]] = []
    for v0 in axes[a0]:
        for v1 in axes[a1]:
            for v2 in axes[a2]:
                coords = {a0: v0, a1: v1, a2: v2}
                points.append((coords["x"], coords["y"], coords["z"]))
    return points


def write_csv(
    points: List[Tuple[Decimal, Decimal, Decimal]],
    path: str,
    units: str = "mm",
    delimiter: str = ";",
    include_id: bool = True,
    id_prefix: str = "P",
    id_pad: int = 4,
) -> None:
    """
    Write points to CSV with a header and optional ID column.

    Header formats:
        with IDs:  ID;X;Y;Z;Units=mm
        no IDs:    X;Y;Z;Units=mm
    """
    with open(path, "w", newline="") as f:
        writer = csv.writer(f, delimiter=delimiter)
        header_units = f"Units={units}"
        if include_id:
            writer.writerow(["ID", "X", "Y", "Z", header_units])
            for i, (x, y, z) in enumerate(points, start=1):
                pid = f"{id_prefix}{str(i).zfill(id_pad)}"
                writer.writerow([pid, str(x), str(y), str(z), ""])
        else:
            writer.writerow(["X", "Y", "Z", header_units])
            for (x, y, z) in points:
                writer.writerow([str(x), str(y), str(z), ""])

# ---------------------------------------------------------------------------
# Utility Functions (Planner)
# ---------------------------------------------------------------------------

def parse_number_cell(s: str, prefer_comma: Optional[bool] = None) -> Optional[Decimal]:
    """
    Parse CSV cell into Decimal. Robust to EU/German formats:
    - Comma decimal separators
    - Thousands separators
    - Unicode minus

    Returns None for empty/NAN/NULL cells.
    """
    if s is None:
        return None
    s = s.strip()
    if s == '' or s.lower() in {'nan', 'null'}:
        return None
    # Unicode minus to ASCII
    s = s.replace('\u2212', '-')
    # Extract one numeric token
    m = re.search(r"[\-\+]?\d+(?:[.,]\d+)?", s)
    if m:
        s = m.group(0)
    # Determine preference: comma decimal or not
    if prefer_comma is None:
        prefer_comma = (s.count(',') == 1 and (s.rfind(',') > s.rfind('.')))
    try:
        if prefer_comma:
            # convert "1.234,56" -> "1234.56"
            s_norm = s.replace('.', '').replace(',', '.')
            return Decimal(s_norm)
        else:
            # convert "1,234.56" or "1234,56" -> "1234.56"
            if s.count(',') == 1 and s.count('.') == 0:
                s_norm = s.replace(',', '.')
            else:
                s_norm = s.replace(',', '')
            return Decimal(s_norm)
    except InvalidOperation:
        s2 = re.sub(r"[^0-9\.\-]", '', s)
        try:
            return Decimal(s2)
        except InvalidOperation:
            return None


Point4 = Tuple[Decimal, Decimal, Decimal, Optional[str]]


def dedupe_points(points: List[Point4]) -> List[Point4]:
    """
    Remove exact duplicates using Decimal string representation, preserving
    first-seen ID if present.
    """
    seen: Set[Tuple[str, str, str]] = set()
    out: List[Point4] = []
    for x, y, z, pid in points:
        key = (str(x), str(y), str(z))
        if key not in seen:
            seen.add(key)
            out.append((x, y, z, pid))
    return out


def to_float_tuple(d: Tuple[Decimal, Decimal, Decimal]) -> Tuple[float, float, float]:
    return (float(d[0]), float(d[1]), float(d[2]))


# Distance metrics
def euclidean(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    dz = a[2] - b[2]
    return math.sqrt(dx*dx + dy*dy + dz*dz)


def manhattan(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])


def axis_index(axis: str) -> int:
    axis = axis.lower()
    if axis == 'x':
        return 0
    if axis == 'y':
        return 1
    if axis == 'z':
        return 2
    raise ValueError("Axis must be one of: X, Y, Z")


def group_triplets(
    points: List[Point4],
    spacing_axis: str,
    spacing_mm: float = 50.0,
    tolerance_mm: float = 5.0
) -> List[List[Point4]]:
    """
    Greedily group points into up-to-3 aligned along the spacing axis.

    The idea is to take small 'bars' of 1..3 points along the chosen axis,
    spaced around spacing_mm and 2*spacing_mm with tolerance_mm wiggle room.
    """
    idx = axis_index(spacing_axis)
    pts_sorted = sorted(points, key=lambda p: float((p[0], p[1], p[2])[idx]))
    used = [False] * len(pts_sorted)
    groups: List[List[Point4]] = []
    for i in range(len(pts_sorted)):
        if used[i]:
            continue
        base = pts_sorted[i]
        base_val = float((base[0], base[1], base[2])[idx])
        candidates = []
        for j in range(i + 1, len(pts_sorted)):
            if used[j]:
                continue
            val_j = float((pts_sorted[j][0], pts_sorted[j][1], pts_sorted[j][2])[idx])
            d = val_j - base_val
            if abs(d - spacing_mm) <= tolerance_mm or abs(d - 2*spacing_mm) <= tolerance_mm:
                candidates.append(j)
            if d > 2*spacing_mm + tolerance_mm:
                break
        selected = [i]
        if candidates:
            c1 = min(
                candidates,
                key=lambda j: abs(float((pts_sorted[j][0], pts_sorted[j][1], pts_sorted[j][2])[idx]) - (base_val + spacing_mm))
            )
            selected.append(c1)
            used[c1] = True
            c2_candidates = [j for j in candidates if j != c1]
            if c2_candidates:
                c2 = min(
                    c2_candidates,
                    key=lambda j: abs(float((pts_sorted[j][0], pts_sorted[j][1], pts_sorted[j][2])[idx]) - (base_val + 2*spacing_mm))
                )
                selected.append(c2)
                used[c2] = True
        used[i] = True
        groups.append([pts_sorted[k] for k in selected])
    return groups


def group_centroid(group: List[Point4]) -> Tuple[float, float, float]:
    xs = sum(float(p[0]) for p in group) / len(group)
    ys = sum(float(p[1]) for p in group) / len(group)
    zs = sum(float(p[2]) for p in group) / len(group)
    return (xs, ys, zs)


def nearest_neighbor(nodes: List[Tuple[float, float, float]], start_idx: int, dist_fn) -> List[int]:
    """
    Nearest neighbor heuristic to get an initial tour.
    """
    n = len(nodes)
    unvisited = set(range(n))
    tour = [start_idx]
    unvisited.remove(start_idx)
    current = start_idx
    while unvisited:
        nxt = min(unvisited, key=lambda j: dist_fn(nodes[current], nodes[j]))
        tour.append(nxt)
        unvisited.remove(nxt)
        current = nxt
    return tour


def two_opt(nodes: List[Tuple[float, float, float]], tour: List[int], dist_fn, max_iter: int = 2000) -> List[int]:
    """
    2-Opt local search to refine the tour.
    """
    def length(t: List[int]) -> float:
        return sum(dist_fn(nodes[t[i]], nodes[t[i+1]]) for i in range(len(t)-1))

    best = tour[:]
    best_len = length(best)
    improved = True
    iters = 0
    while improved and iters < max_iter:
        improved = False
        iters += 1
        for i in range(1, len(best) - 2):
            for k in range(i + 1, len(best)):
                if k - i == 1:
                    continue
                new = best[:]
                new[i:k] = reversed(best[i:k])
                new_len = length(new)
                if new_len < best_len:
                    best, best_len, improved = new, new_len, True
    return best


def build_route_single(
    points: List[Point4],
    dist_metric: str,
    start_xyz: Optional[Tuple[float, float, float]] = None,
    closed_loop: bool = False
) -> Dict:
    """
    Build an optimized route for a single omniprobe: measure points 1-by-1.
    """
    pts3 = [(p[0], p[1], p[2]) for p in points]
    nodes = [to_float_tuple(p) for p in pts3]
    dist_fn = euclidean if dist_metric == 'euclidean' else manhattan
    start_idx = min(range(len(nodes)), key=lambda i: dist_fn(nodes[i], start_xyz)) if (start_xyz and nodes) else 0
    tour = nearest_neighbor(nodes, start_idx, dist_fn)
    tour = two_opt(nodes, tour, dist_fn)
    ordered = [[points[i]] for i in tour]
    return {
        "nodes": nodes,
        "tour": tour,
        "ordered_measurements": ordered,
        "closed_loop": closed_loop
    }


def build_route_triple(
    points: List[Point4],
    axis: str,
    spacing_mm: float,
    tol_mm: float,
    dist_metric: str,
    start_xyz: Optional[Tuple[float, float, float]] = None,
    closed_loop: bool = False
) -> Dict:
    """
    Build an optimized route for triple omniprobes: group points and measure
    per centroid order.
    """
    dist_fn = euclidean if dist_metric == 'euclidean' else manhattan
    groups = group_triplets(points, spacing_axis=axis, spacing_mm=spacing_mm, tolerance_mm=tol_mm)
    nodes = [group_centroid(g) for g in groups]
    start_idx = min(range(len(nodes)), key=lambda i: dist_fn(nodes[i], start_xyz)) if (start_xyz and nodes) else 0
    tour = nearest_neighbor(nodes, start_idx, dist_fn)
    tour = two_opt(nodes, tour, dist_fn)
    return {
        "nodes": nodes,
        "tour": tour,
        "ordered_measurements": [groups[i] for i in tour],
        "closed_loop": closed_loop
    }

# ---------------------------------------------------------------------------
# Tk UI: Wizard & Frames
# ---------------------------------------------------------------------------

class WizardApp(tk.Tk):
    """
    The main application hosting two frames:
      - GeneratorFrame (Step 1)
      - PlannerFrame (Step 2)
    Shared CSV path flows from Step 1 to Step 2.
    """
    def __init__(self):
        super().__init__()
        self.title("Vehicle Points → Omniprobe Route Wizard (Lazy Visualize + Canvas Fallback)")
        self.geometry("1200x800")
        self.resizable(True, True)

        # Shared CSV path between steps (generated or uploaded)
        self.shared_csv_path = tk.StringVar()

        # Container frame
        self.container = ttk.Frame(self)
        self.container.pack(fill="both", expand=True)

        # Status bar
        self.status = tk.StringVar(value="Ready.")
        ttk.Label(self, textvariable=self.status, relief="sunken", anchor="w").pack(fill="x", padx=8, pady=8)

        # Build and show frames
        self.frames: Dict[str, tk.Frame] = {}
        self._build_frames()
        self._show_frame("GeneratorFrame")

    def _build_frames(self):
        gen = GeneratorFrame(self.container, self)
        plan = PlannerFrame(self.container, self)
        self.frames["GeneratorFrame"] = gen
        self.frames["PlannerFrame"] = plan
        gen.grid(row=0, column=0, sticky="nsew")
        plan.grid(row=0, column=0, sticky="nsew")
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)

    def _show_frame(self, name: str):
        frame = self.frames[name]
        frame.tkraise()

    def goto_planner(self):
        # Pass CSV path into planner and switch
        planner: PlannerFrame = self.frames["PlannerFrame"]  # type: ignore
        if self.shared_csv_path.get():
            planner.set_csv_path(self.shared_csv_path.get())
        self._show_frame("PlannerFrame")

# ---------------------------------------------------------------------------
# Generator Frame (Step 1)
# ---------------------------------------------------------------------------

class GeneratorFrame(ttk.Frame):
    """
    Step 1: Generate or Upload CSV
    """
    def __init__(self, parent, app: WizardApp):
        super().__init__(parent)
        self.app = app

        # UI state
        self.units = tk.StringVar(value="mm")
        self.delim = tk.StringVar(value=";")
        self.include_ids = tk.BooleanVar(value=True)

        self.x_min = tk.StringVar()
        self.x_max = tk.StringVar()
        self.x_step = tk.StringVar()
        self.x_inc = tk.BooleanVar(value=True)
        self.x_dir = tk.StringVar(value="asc")

        self.y_min = tk.StringVar()
        self.y_max = tk.StringVar()
        self.y_step = tk.StringVar()
        self.y_inc = tk.BooleanVar(value=True)
        self.y_dir = tk.StringVar(value="asc")

        self.z_min = tk.StringVar()
        self.z_max = tk.StringVar()
        self.z_step = tk.StringVar()
        self.z_inc = tk.BooleanVar(value=True)
        self.z_dir = tk.StringVar(value="asc")

        self.priority = tk.StringVar(value="x>y>z")

        # Shared path used by Planner step (generated or uploaded)
        self.out_path = self.app.shared_csv_path

        # NEW: allow uploading an existing CSV (optional)
        self.existing_csv_path = tk.StringVar()

        # Progress
        self.progress = ttk.Progressbar(self, mode="determinate")

        # Build UI
        self._build_ui()

    # Helper for Decimal parsing of entry values
    @staticmethod
    def d(s: str) -> Decimal:
        return Decimal(s)

    def _build_ui(self):
        pad = {"padx": 8, "pady": 6}
        ttk.Label(self, text="Step 1 – Generate or Upload Measurement CSV",
                  font=("TkDefaultFont", 12, "bold")).pack(anchor="w", **pad)

        # Existing CSV section (optional)
        frm_exist = ttk.LabelFrame(self, text="Use existing CSV (optional)")
        frm_exist.pack(fill="x", **pad)
        ttk.Label(frm_exist, text="CSV path").grid(row=0, column=0, sticky="w")
        ttk.Entry(frm_exist, textvariable=self.existing_csv_path, width=60).grid(row=0, column=1, sticky="w")
        ttk.Button(frm_exist, text="Browse...", command=self._browse_existing).grid(row=0, column=2, sticky="w")
        ttk.Label(frm_exist,
                  text="Tip: If you choose an existing CSV here, you can skip generation and click Next.")\
            .grid(row=1, column=0, columnspan=3, sticky="w")

        # CSV Settings (for generation)
        frm_top = ttk.LabelFrame(self, text="CSV Settings (for generation)")
        frm_top.pack(fill="x", **pad)
        ttk.Label(frm_top, text="Units").grid(row=0, column=0, sticky="w")
        ttk.Entry(frm_top, textvariable=self.units, width=10).grid(row=0, column=1, sticky="w")
        ttk.Label(frm_top, text="Delimiter").grid(row=0, column=2, sticky="w")
        ttk.Combobox(frm_top, textvariable=self.delim, values=[",", ";"], width=5, state="readonly").grid(row=0, column=3, sticky="w")
        ttk.Checkbutton(frm_top, text="Include Point IDs", variable=self.include_ids).grid(row=0, column=4, sticky="w")
        ttk.Button(frm_top, text="Save Preset", command=self._save_preset).grid(row=0, column=5, sticky="e")
        ttk.Button(frm_top, text="Load Preset", command=self._load_preset).grid(row=0, column=6, sticky="e")

        # Axis frames (X/Y/Z)
        frm_x = ttk.LabelFrame(self, text="X-axis")
        frm_y = ttk.LabelFrame(self, text="Y-axis")
        frm_z = ttk.LabelFrame(self, text="Z-axis")
        frm_x.pack(fill="x", **pad)
        frm_y.pack(fill="x", **pad)
        frm_z.pack(fill="x", **pad)

        def axis_rows(frame, min_var, max_var, step_var, inc_var, dir_var):
            ttk.Label(frame, text="min").grid(row=0, column=0, sticky="w")
            ttk.Entry(frame, textvariable=min_var, width=12).grid(row=0, column=1, sticky="w")
            ttk.Label(frame, text="max").grid(row=0, column=2, sticky="w")
            ttk.Entry(frame, textvariable=max_var, width=12).grid(row=0, column=3, sticky="w")
            ttk.Label(frame, text="step").grid(row=0, column=4, sticky="w")
            ttk.Entry(frame, textvariable=step_var, width=12).grid(row=0, column=5, sticky="w")
            ttk.Checkbutton(frame, text="Include max if on step", variable=inc_var).grid(row=0, column=6, sticky="w")
            ttk.Label(frame, text="direction").grid(row=0, column=7, sticky="w")
            ttk.Combobox(frame, textvariable=dir_var, values=["asc", "desc"], width=8, state="readonly").grid(row=0, column=8, sticky="w")

        axis_rows(frm_x, self.x_min, self.x_max, self.x_step, self.x_inc, self.x_dir)
        axis_rows(frm_y, self.y_min, self.y_max, self.y_step, self.y_inc, self.y_dir)
        axis_rows(frm_z, self.z_min, self.z_max, self.z_step, self.z_inc, self.z_dir)

        # Priority
        frm_pri = ttk.LabelFrame(self, text="Order / Priority")
        frm_pri.pack(fill="x", **pad)
        ttk.Label(frm_pri, text="Axis priority").grid(row=0, column=0, sticky="w")
        ttk.Combobox(frm_pri, textvariable=self.priority,
                     values=["x>y>z", "x>z>y", "y>x>z", "y>z>x", "z>x>y", "z>y>x"],
                     width=10, state="readonly").grid(row=0, column=1, sticky="w")

        # Output (for generation)
        frm_out = ttk.LabelFrame(self, text="Output (for generation)")
        frm_out.pack(fill="x", **pad)
        ttk.Label(frm_out, text="Generated CSV path").grid(row=0, column=0, sticky="w")
        ttk.Entry(frm_out, textvariable=self.out_path, width=60).grid(row=0, column=1, sticky="w")
        ttk.Button(frm_out, text="Browse...", command=self._browse_out).grid(row=0, column=2, sticky="w")

        # Buttons
        frm_btn = ttk.Frame(self)
        frm_btn.pack(fill="x", **pad)
        ttk.Button(frm_btn, text="Generate CSV", command=self.on_generate).pack(side="left")
        ttk.Button(frm_btn, text="Next → Planner", command=self._next).pack(side="right")

        # Progressbar
        self.progress.pack(fill="x", padx=8, pady=4)

    def _browse_out(self):
        path = filedialog.asksaveasfilename(
            title="Save CSV",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile="car_points.csv"
        )
        if path:
            self.out_path.set(path)

    def _browse_existing(self):
        path = filedialog.askopenfilename(
            title="Select existing measurement CSV",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if path:
            self.existing_csv_path.set(path)
            # Bind uploaded to shared so Next works seamlessly
            self.out_path.set(path)
            self.app.status.set(f"Using existing CSV → {path}")

    def on_generate(self):
        try:
            # Validate inputs
            required = [
                ("x-min", self.x_min.get()), ("x-max", self.x_max.get()), ("x-step", self.x_step.get()),
                ("y-min", self.y_min.get()), ("y-max", self.y_max.get()), ("y-step", self.y_step.get()),
                ("z-min", self.z_min.get()), ("z-max", self.z_max.get()), ("z-step", self.z_step.get()),
                ("priority", self.priority.get()), ("output path", self.out_path.get()),
            ]
            missing = [name for name, val in required if not val.strip()]
            if missing:
                raise ValueError(f"Missing fields: {', '.join(missing)}")

            # Parse numbers
            prio = parse_priority(self.priority.get())
            x_min = self.d(self.x_min.get()); x_max = self.d(self.x_max.get()); x_step = self.d(self.x_step.get())
            y_min = self.d(self.y_min.get()); y_max = self.d(self.y_max.get()); y_step = self.d(self.y_step.get())
            z_min = self.d(self.z_min.get()); z_max = self.d(self.z_max.get()); z_step = self.d(self.z_step.get())
            if x_step == 0 or y_step == 0 or z_step == 0:
                raise ValueError("Step cannot be zero. Use step=1 for constant axis if needed.")

            # Inclusive max warnings: if max isn't exact multiple of step
            def on_step(minv: Decimal, maxv: Decimal, step: Decimal) -> bool:
                diff = (maxv - minv) / step
                return diff == diff.to_integral_value()

            warnings = []
            if self.x_inc.get() and not on_step(x_min, x_max, x_step):
                warnings.append("X max won't be included (not an exact multiple of step)")
            if self.y_inc.get() and not on_step(y_min, y_max, y_step):
                warnings.append("Y max won't be included (not an exact multiple of step)")
            if self.z_inc.get() and not on_step(z_min, z_max, z_step):
                warnings.append("Z max won't be included (not an exact multiple of step)")
            if warnings:
                messagebox.showwarning("Inclusive max", "\n".join(warnings))

            # Progress
            self.progress.configure(mode="determinate", maximum=100, value=10)
            self.app.status.set("Generating points...")
            self.update_idletasks()

            # Generate points
            pts = generate_points(
                (x_min, x_max), x_step, self.x_inc.get(), self.x_dir.get(),
                (y_min, y_max), y_step, self.y_inc.get(), self.y_dir.get(),
                (z_min, z_max), z_step, self.z_inc.get(), self.z_dir.get(),
                prio
            )
            self.progress['value'] = 60
            self.update_idletasks()

            # Write CSV
            write_csv(
                pts,
                self.out_path.get(),
                units=self.units.get(),
                delimiter=self.delim.get(),
                include_id=self.include_ids.get(),
            )
            self.progress['value'] = 100
            self.app.status.set(f"OK: wrote {len(pts)} points → {self.out_path.get()}")
            messagebox.showinfo("Done", f"Wrote {len(pts)} points to:\n{self.out_path.get()}")
        except Exception as e:
            self.app.status.set(f"Error: {e}")
            messagebox.showerror("Error", str(e))
        finally:
            self.progress['value'] = 0

    def _next(self):
        path = self.out_path.get().strip()
        if not path:
            messagebox.showwarning("No CSV", "Please upload an existing CSV or generate one before continuing.")
            return
        self.app.goto_planner()

    # Presets
    def _save_preset(self):
        path = filedialog.asksaveasfilename(
            title="Save generator preset",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="generator_preset.json"
        )
        if not path:
            return
        data = {
            "units": self.units.get(), "delim": self.delim.get(), "include_ids": self.include_ids.get(),
            "x": {"min": self.x_min.get(), "max": self.x_max.get(), "step": self.x_step.get(), "inc": self.x_inc.get(), "dir": self.x_dir.get()},
            "y": {"min": self.y_min.get(), "max": self.y_max.get(), "step": self.y_step.get(), "inc": self.y_inc.get(), "dir": self.y_dir.get()},
            "z": {"min": self.z_min.get(), "max": self.z_max.get(), "step": self.z_step.get(), "inc": self.z_inc.get(), "dir": self.z_dir.get()},
            "priority": self.priority.get(), "out_path": self.out_path.get(), "existing_csv": self.existing_csv_path.get(),
        }
        with open(path, 'w') as f:
            json.dump(data, f, indent=2)
        self.app.status.set(f"Preset saved → {path}")

    def _load_preset(self):
        path = filedialog.askopenfilename(
            title="Load generator preset",
            filetypes=[("JSON", "*.json"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            with open(path, 'r') as f:
                data = json.load(f)
            self.units.set(data.get("units", "mm"))
            self.delim.set(data.get("delim", ";"))
            self.include_ids.set(bool(data.get("include_ids", True)))
            for axis in ('x','y','z'):
                ax = data.get(axis, {})
                getattr(self, f"{axis}_min").set(ax.get("min", ""))
                getattr(self, f"{axis}_max").set(ax.get("max", ""))
                getattr(self, f"{axis}_step").set(ax.get("step", ""))
                getattr(self, f"{axis}_inc").set(bool(ax.get("inc", True)))
                getattr(self, f"{axis}_dir").set(ax.get("dir", "asc"))
            self.priority.set(data.get("priority", "x>y>z"))
            self.out_path.set(data.get("out_path", ""))
            self.existing_csv_path.set(data.get("existing_csv", ""))
            self.app.status.set(f"Preset loaded ← {path}")
        except Exception as e:
            messagebox.showerror("Preset error", str(e))

# ---------------------------------------------------------------------------
# Planner Frame (Step 2)
# ---------------------------------------------------------------------------

class PlannerFrame(ttk.Frame):
    """
    Step 2: Plan, Visualize (lazy Matplotlib import + Canvas fallback), Animate, Export
    """
    def __init__(self, parent, app: WizardApp):
        super().__init__(parent)
        self.app = app

        # State
        self.csv_path = tk.StringVar()
        self.delim = tk.StringVar(value=";")
        self.layout = tk.StringVar(value="Single omniprobe")
        self.spacing_axis = tk.StringVar(value="Y")
        self.spacing_mm = tk.StringVar(value="50")
        self.tol_mm = tk.StringVar(value="5")
        self.metric = tk.StringVar(value="euclidean")

        self.start_x = tk.StringVar()
        self.start_y = tk.StringVar()
        self.start_z = tk.StringVar()
        self.closed_loop = tk.BooleanVar(value=False)

        self.points: List[Point4] = []
        self.result: Optional[Dict] = None

        # Visualization
        self.canvas = None  # Matplotlib canvas (FigureCanvasTkAgg) if used
        self._tk_canvas_widget: Optional[tk.Canvas] = None  # Canvas fallback widget

        # Animation state (Matplotlib mode)
        self.anim_running = False
        self.anim_idx = 0
        self.anim_line = None
        self.anim_dot = None
        self.anim_after_id = None

        # Canvas animation state
        self._anim_canvas: Optional[Dict] = None

        # Progress
        self.progress = ttk.Progressbar(self, mode="indeterminate")

        # Build UI
        self._build_ui()

    def set_csv_path(self, path: str):
        self.csv_path.set(path)

    def _build_ui(self):
        pad = {"padx": 8, "pady": 6}
        ttk.Label(self, text="Step 2 – Plan, Visualize & Simulate Omniprobe Route",
                  font=("TkDefaultFont", 12, "bold")).pack(anchor="w", **pad)

        # Input CSV
        frm_csv = ttk.LabelFrame(self, text="Input CSV")
        frm_csv.pack(fill="x", **pad)
        ttk.Label(frm_csv, text="Path").grid(row=0, column=0, sticky="w")
        ttk.Entry(frm_csv, textvariable=self.csv_path, width=60).grid(row=0, column=1, sticky="w")
        ttk.Button(frm_csv, text="Browse...", command=self._browse_csv).grid(row=0, column=2, sticky="w")
        ttk.Label(frm_csv, text="Delimiter").grid(row=0, column=3, sticky="w")
        ttk.Combobox(frm_csv, textvariable=self.delim, values=[",", ";"], width=5, state="readonly").grid(row=0, column=4, sticky="w")
        ttk.Button(frm_csv, text="Load CSV", command=self._load_csv).grid(row=0, column=5, sticky="w")

        # Layout & Parameters
        frm_cfg = ttk.LabelFrame(self, text="Layout & Parameters")
        frm_cfg.pack(fill="x", **pad)
        ttk.Label(frm_cfg, text="Layout").grid(row=0, column=0, sticky="w")
        ttk.Combobox(frm_cfg, textvariable=self.layout, values=["Single omniprobe", "Triple omniprobes (bar)"], width=28, state="readonly").grid(row=0, column=1, sticky="w")
        ttk.Label(frm_cfg, text="Spacing axis (Triple)").grid(row=0, column=2, sticky="w")
        ttk.Combobox(frm_cfg, textvariable=self.spacing_axis, values=["X", "Y", "Z"], width=6, state="readonly").grid(row=0, column=3, sticky="w")
        ttk.Label(frm_cfg, text="Spacing [mm]").grid(row=0, column=4, sticky="w")
        ttk.Entry(frm_cfg, textvariable=self.spacing_mm, width=8).grid(row=0, column=5, sticky="w")
        ttk.Label(frm_cfg, text="Tolerance [mm]").grid(row=0, column=6, sticky="w")
        ttk.Entry(frm_cfg, textvariable=self.tol_mm, width=8).grid(row=0, column=7, sticky="w")
        ttk.Label(frm_cfg, text="Metric").grid(row=1, column=0, sticky="w")
        ttk.Combobox(frm_cfg, textvariable=self.metric, values=["euclidean", "manhattan"], width=12, state="readonly").grid(row=1, column=1, sticky="w")
        ttk.Label(frm_cfg, text="Start X").grid(row=1, column=2, sticky="w")
        ttk.Entry(frm_cfg, textvariable=self.start_x, width=10).grid(row=1, column=3, sticky="w")
        ttk.Label(frm_cfg, text="Start Y").grid(row=1, column=4, sticky="w")
        ttk.Entry(frm_cfg, textvariable=self.start_y, width=10).grid(row=1, column=5, sticky="w")
        ttk.Label(frm_cfg, text="Start Z").grid(row=1, column=6, sticky="w")
        ttk.Entry(frm_cfg, textvariable=self.start_z, width=10).grid(row=1, column=7, sticky="w")
        ttk.Checkbutton(frm_cfg, text="Closed loop (visualize return)", variable=self.closed_loop).grid(row=1, column=8, sticky="w")
        ttk.Button(frm_cfg, text="Save Preset", command=self._save_preset).grid(row=2, column=7, sticky="e")
        ttk.Button(frm_cfg, text="Load Preset", command=self._load_preset).grid(row=2, column=8, sticky="e")

        # Actions
        frm_act = ttk.Frame(self)
        frm_act.pack(fill="x", **pad)
        ttk.Button(frm_act, text="Analyze & Optimize", command=self._analyze_optimize).pack(side="left")
        ttk.Button(frm_act, text="Visualize", command=self._visualize).pack(side="left")
        ttk.Button(frm_act, text="Export Route CSV", command=self._export_route).pack(side="left")
        ttk.Button(frm_act, text="← Back", command=lambda: self.app._show_frame("GeneratorFrame")).pack(side="right")

        # Animation controls (work for both Matplotlib and Canvas modes)
        frm_anim = ttk.LabelFrame(self, text="Simulation Controls")
        frm_anim.pack(fill="x", **pad)
        ttk.Button(frm_anim, text="Play", command=self._anim_play).grid(row=0, column=0, padx=4)
        ttk.Button(frm_anim, text="Stop", command=self._anim_stop).grid(row=0, column=1, padx=4)
        ttk.Button(frm_anim, text="Reset", command=self._anim_reset).grid(row=0, column=2, padx=4)

        # Progressbar
        self.progress.pack(fill="x", padx=8, pady=4)

    def _browse_csv(self):
        path = filedialog.askopenfilename(
            title="Select measurement CSV",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if path:
            self.csv_path.set(path)

    def _load_csv(self):
        try:
            if not self.csv_path.get():
                raise ValueError("Please select a CSV path.")
            points: List[Point4] = []
            prefer_comma = (self.delim.get() == ';')
            with open(self.csv_path.get(), "r", newline="") as f:
                reader = csv.reader(f, delimiter=self.delim.get())
                header = next(reader, None)  # skip header
                has_id = False
                if header:
                    has_id = (len(header) >= 1 and header[0].strip().upper() == 'ID')
                for row in reader:
                    if len(row) < 3:
                        continue
                    try:
                        pid = row[0].strip() if (has_id and len(row) >= 4) else None
                        if has_id:
                            x = parse_number_cell(row[1], prefer_comma=prefer_comma)
                            y = parse_number_cell(row[2], prefer_comma=prefer_comma)
                            z = parse_number_cell(row[3], prefer_comma=prefer_comma)
                        else:
                            x = parse_number_cell(row[0], prefer_comma=prefer_comma)
                            y = parse_number_cell(row[1], prefer_comma=prefer_comma)
                            z = parse_number_cell(row[2], prefer_comma=prefer_comma)
                        if x is None or y is None or z is None:
                            continue
                        points.append((x, y, z, pid))
                    except Exception as cell_err:
                        raise ValueError(f"Cannot parse numeric values at row {row}: {cell_err}")
            self.points = dedupe_points(points)
            self.app.status.set(
                f"Loaded {len(self.points)} unique points (IDs preserved: {'yes' if any(p[3] for p in self.points) else 'no'})."
            )
            messagebox.showinfo("CSV Loaded", f"Loaded {len(self.points)} unique points.")
        except Exception as e:
            self.app.status.set(f"Load error: {e}")
            messagebox.showerror("Load error", str(e))

    def _get_start_xyz(self) -> Optional[Tuple[float, float, float]]:
        sx = self.start_x.get().strip()
        sy = self.start_y.get().strip()
        sz = self.start_z.get().strip()
        if not sx or not sy or not sz:
            return None
        try:
            return (float(sx), float(sy), float(sz))
        except Exception:
            raise ValueError("Start X/Y/Z must be numeric.")

    def _analyze_optimize(self):
        try:
            if not self.points:
                raise ValueError("No points loaded. Please load a CSV first.")
            start_xyz = self._get_start_xyz()
            closed_loop = self.closed_loop.get()
            metric = self.metric.get()

            # Spinner
            self.progress.configure(mode="indeterminate")
            self.progress.start(5)
            self.app.status.set("Optimizing route...")
            self.update_idletasks()

            # Build route
            if self.layout.get() == "Single omniprobe":
                self.result = build_route_single(self.points, metric, start_xyz, closed_loop)
            else:
                axis = self.spacing_axis.get().lower()
                spacing = float(self.spacing_mm.get())
                tol = float(self.tol_mm.get())
                self.result = build_route_triple(self.points, axis, spacing, tol, metric, start_xyz, closed_loop)

            self.progress.stop()

            # Summary
            n_nodes = len(self.result["tour"]) if self.result else 0
            ordered = self.result["ordered_measurements"] if self.result else []
            n_meas = sum(len(g) for g in ordered)
            self.app.status.set(f"Optimized: {n_nodes} route stops covering {n_meas} measurements.")
            messagebox.showinfo("Optimized", f"Route has {n_nodes} stops; covers {n_meas} measurements.")
        except Exception as e:
            self.progress.stop()
            self.app.status.set(f"Analyze error: {e}")
            messagebox.showerror("Analyze error", str(e))

    # -----------------------------------------------------------------------
    # STRICT Lazy Matplotlib Import
    # -----------------------------------------------------------------------

    def _lazy_import_matplotlib(self) -> Tuple[bool, str, object, object]:
        """
        Import Matplotlib only when needed; return (ok, err, plt, CanvasClass).
        Bind TkAgg backend here; surface real backend errors.
        """
        try:
            import matplotlib
            try:
                matplotlib.use("TkAgg", force=True)
            except Exception as be:
                return False, f"Backend bind error ({type(be).__name__}): {be}", None, None
            try:
                from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg as Canvas
                import matplotlib.pyplot as plt
                return True, "", plt, Canvas
            except Exception as ie:
                return False, f"Import error ({type(ie).__name__}): {ie}", None, None
        except Exception as e:
            return False, f"Matplotlib missing ({type(e).__name__}): {e}", None, None

    # -----------------------------------------------------------------------
    # Visualization (Matplotlib 3D or Canvas fallback)
    # -----------------------------------------------------------------------

    def _visualize(self):
        try:
            if self.result is None:
                raise ValueError("No route yet. Click 'Analyze & Optimize' first.")

            # Try Matplotlib
            ok, err, plt, Canvas = self._lazy_import_matplotlib()
            if not ok:
                # Fallback: pure Tk Canvas XY visualization
                self.app.status.set(f"Matplotlib/Tk unavailable: {err}. Using Canvas fallback.")
                self._visualize_canvas()
                return

            # Matplotlib 3D scatter+route with gridlines
            fig = plt.Figure(figsize=(8, 6), dpi=100)
            ax = fig.add_subplot(111, projection="3d")
            xs = [float(p[0]) for p in self.points]
            ys = [float(p[1]) for p in self.points]
            zs = [float(p[2]) for p in self.points]
            ax.scatter(xs, ys, zs, s=12, c="tab:blue", label="Points")

            nodes = self.result["nodes"]; tour = self.result["tour"]
            rx = [nodes[i][0] for i in tour]
            ry = [nodes[i][1] for i in tour]
            rz = [nodes[i][2] for i in tour]
            if self.closed_loop.get() and len(nodes) > 1:
                rx.append(nodes[tour[0]][0]); ry.append(nodes[tour[0]][1]); rz.append(nodes[tour[0]][2])

            ax.plot(rx, ry, rz, c="tab:red", lw=2, label="Route")
            ax.grid(True)
            ax.set_title("Omniprobe Traverse")
            ax.set_xlabel("X (mm)")
            ax.set_ylabel("Y (mm)")
            ax.set_zlabel("Z (mm)")
            ax.legend(loc="upper left")

            # Bind canvas (destroy prior if present)
            if self.canvas is not None:
                try:
                    self.canvas.get_tk_widget().destroy()
                except Exception:
                    pass
                self.canvas = None
            if self._tk_canvas_widget:
                try:
                    self._tk_canvas_widget.destroy()
                except Exception:
                    pass
                self._tk_canvas_widget = None

            self.canvas = Canvas(fig, master=self)
            self.canvas.draw()
            self.canvas.get_tk_widget().pack(fill="both", expand=True)

            # Prepare animation objects (Matplotlib mode)
            self._prepare_animation_matplotlib(ax, rx, ry, rz)
            self.app.status.set("Visualization updated. Use Play/Stop/Reset to simulate.")
        except Exception as e:
            self.app.status.set(f"Visualize error: {type(e).__name__}: {e}")
            messagebox.showerror("Visualize error", f"{type(e).__name__}: {e}")

    # --------------------------- Canvas Fallback ----------------------------

    def _visualize_canvas(self):
        """
        Pure Tkinter Canvas visualization (XY top-down) with gridlines and animated probe path.
        Runs when Matplotlib/TkAgg is unavailable.
        """
        # Destroy prior Matplotlib widget if any
        if self.canvas is not None:
            try:
                self.canvas.get_tk_widget().destroy()
            except Exception:
                pass
            self.canvas = None

        # Destroy prior Canvas widget if any
        if self._tk_canvas_widget is not None:
            try:
                self._tk_canvas_widget.destroy()
            except Exception:
                pass
            self._tk_canvas_widget = None

        # Create Canvas
        c = tk.Canvas(self, bg="white")
        c.pack(fill="both", expand=True)
        self._tk_canvas_widget = c

        xs = [float(p[0]) for p in self.points]
        ys = [float(p[1]) for p in self.points]
        if not xs or not ys:
            messagebox.showwarning("No points", "No points loaded.")
            return

        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(ys), max(ys)
        dx = max(1.0, (xmax - xmin) or 1.0)
        dy = max(1.0, (ymax - ymin) or 1.0)
        margin = 40

        # Ensure we obtain canvas dimensions
        c.update_idletasks()
        W = max(600, c.winfo_width())
        H = max(450, c.winfo_height())

        # Fit-to-canvas scale (preserve aspect)
        sx = (W - 2*margin) / dx
        sy = (H - 2*margin) / dy
        s = min(sx, sy)

        def world_to_canvas(x, y):
            # Flip Y for screen coords (top-left origin)
            cx = margin + (x - xmin) * s
            cy = H - margin - (y - ymin) * s
            return cx, cy

        # Gridlines
        grid_div = 10
        for i in range(grid_div + 1):
            gx = xmin + i * dx / grid_div
            gy = ymin + i * dy / grid_div
            x1, y1 = world_to_canvas(gx, ymin)
            x2, y2 = world_to_canvas(gx, ymax)
            c.create_line(x1, y1, x2, y2, fill="#eee")
            x1, y1 = world_to_canvas(xmin, gy)
            x2, y2 = world_to_canvas(xmax, gy)
            c.create_line(x1, y1, x2, y2, fill="#eee")

        # Route (XY) from optimized tour
        nodes = self.result["nodes"]; tour = self.result["tour"]
        rx = [nodes[i][0] for i in tour]
        ry = [nodes[i][1] for i in tour]
        if self.closed_loop.get() and len(nodes) > 1:
            rx.append(nodes[tour[0]][0]); ry.append(nodes[tour[0]][1])

        # Draw points
        for x, y in zip(xs, ys):
            cx, cy = world_to_canvas(x, y)
            r = 2
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#3b82f6", outline="")

        # Draw the route polyline
        route_coords: List[float] = []
        for x, y in zip(rx, ry):
            cx, cy = world_to_canvas(x, y)
            route_coords.extend([cx, cy])
        c.create_line(*route_coords, fill="#ef4444", width=2)

        # Canvas animation state
        self._anim_canvas = {
            "c": c,
            "coords": [world_to_canvas(x, y) for x, y in zip(rx, ry)],
            "idx": 0,
            "dot": None,
            "speed_ms": 80  # reuse same speed as matplotlib animation
        }

        # Reset animation dot
        self._canvas_anim_reset()
        self.app.status.set("Canvas visualization ready. Use Play/Stop/Reset to simulate.")

    # -----------------------------------------------------------------------
    # Animation: Matplotlib Mode
    # -----------------------------------------------------------------------

    def _prepare_animation_matplotlib(self, ax, rx, ry, rz):
        """
        Prepare Matplotlib artists for animation.
        """
        # Remove previous artists if any
        if self.anim_line is not None:
            try:
                self.anim_line.remove()
            except Exception:
                pass
            self.anim_line = None
        if self.anim_dot is not None:
            try:
                self.anim_dot.remove()
            except Exception:
                pass
            self.anim_dot = None

        self.anim_idx = 0
        self.anim_line, = ax.plot([], [], [], c="tab:orange", lw=3, label="Simulation")
        self.anim_dot = ax.scatter([], [], [], s=50, c="orange")
        self._rx = rx
        self._ry = ry
        self._rz = rz

    def _anim_step_matplotlib(self):
        """
        Perform one Matplotlib animation step.
        """
        if not self.anim_running:
            return
        if not hasattr(self, "_rx"):
            return
        if self.anim_idx >= len(self._rx):
            self.anim_running = False
            return

        x = self._rx[:self.anim_idx+1]
        y = self._ry[:self.anim_idx+1]
        z = self._rz[:self.anim_idx+1]
        self.anim_line.set_data(x, y)
        self.anim_line.set_3d_properties(z)
        self.anim_dot._offsets3d = ([self._rx[self.anim_idx]], [self._ry[self.anim_idx]], [self._rz[self.anim_idx]])
        if self.canvas:
            self.canvas.draw()
        self.anim_idx += 1
        self.anim_after_id = self.after(80, self._anim_step_matplotlib)

    # -----------------------------------------------------------------------
    # Animation: Canvas Mode (Fallback)
    # -----------------------------------------------------------------------

    def _canvas_anim_step(self):
        """
        One animation step on Canvas fallback.
        """
        a = self._anim_canvas
        if not a:
            return
        if a["idx"] >= len(a["coords"]):
            return
        c = a["c"]
        x, y = a["coords"][a["idx"]]
        r = 5
        if a["dot"] is not None:
            c.delete(a["dot"])
        a["dot"] = c.create_oval(x - r, y - r, x + r, y + r, fill="#f59e0b", outline="")
        a["idx"] += 1
        c.update_idletasks()
        self.after(a["speed_ms"], self._canvas_anim_step)

    def _canvas_anim_play(self):
        a = self._anim_canvas
        if not a:
            return
        # Restart from current idx and step forward
        self._canvas_anim_step()

    def _canvas_anim_stop(self):
        a = self._anim_canvas
        if not a:
            return
        # Stop by jumping to end (no timer handle to cancel)
        a["idx"] = len(a["coords"])

    def _canvas_anim_reset(self):
        a = self._anim_canvas
        if not a:
            return
        a["idx"] = 0
        if a["dot"] is not None:
            a["c"].delete(a["dot"])
            a["dot"] = None

    # -----------------------------------------------------------------------
    # Animation: Unified Control
    # -----------------------------------------------------------------------

    def _anim_play(self):
        """
        Play animation; auto-detect Matplotlib vs Canvas mode.
        """
        if self.result is None:
            messagebox.showwarning("No route", "Analyze & visualize the route first.")
            return

        # Canvas mode?
        if self._anim_canvas is not None:
            self._canvas_anim_play()
            return

        # Matplotlib mode
        if self.anim_running:
            return
        self.anim_running = True
        self._anim_step_matplotlib()

    def _anim_stop(self):
        """
        Stop animation; auto-detect Matplotlib vs Canvas mode.
        """
        # Canvas mode?
        if self._anim_canvas is not None:
            self._canvas_anim_stop()
            return

        # Matplotlib mode
        self.anim_running = False
        if self.anim_after_id is not None:
            try:
                self.after_cancel(self.anim_after_id)
            except Exception:
                pass
            self.anim_after_id = None

    def _anim_reset(self):
        """
        Reset animation; auto-detect Matplotlib vs Canvas mode.
        """
        # Canvas mode?
        if self._anim_canvas is not None:
            self._canvas_anim_reset()
            return

        # Matplotlib mode
        self._anim_stop()
        self.anim_idx = 0
        if hasattr(self, "_rx"):
            if self.anim_line is not None:
                self.anim_line.set_data([], [])
                self.anim_line.set_3d_properties([])
            if self.anim_dot is not None:
                self.anim_dot._offsets3d = ([], [], [])
            if self.canvas:
                self.canvas.draw()

    # -----------------------------------------------------------------------
    # Export Route
    # -----------------------------------------------------------------------

    def _export_route(self):
        try:
            if self.result is None:
                raise ValueError("No route yet. Click 'Analyze & Optimize' first.")
            path = filedialog.asksaveasfilename(
                title="Save route CSV",
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv")],
                initialfile="omniprobe_route.csv"
            )
            if not path:
                return
            with open(path, "w", newline="") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow(["StopIndex", "ID", "X", "Y", "Z"])
                stop_idx = 1
                for group in self.result["ordered_measurements"]:
                    for p in group:
                        pid = p[3] if p[3] else ""
                        writer.writerow([stop_idx, pid, str(p[0]), str(p[1]), str(p[2])])
                    stop_idx += 1
            self.app.status.set(f"Route exported → {path}")
            messagebox.showinfo("Exported", f"Route saved to:\n{path}")
        except Exception as e:
            self.app.status.set(f"Export error: {e}")
            messagebox.showerror("Export error", str(e))

    # -----------------------------------------------------------------------
    # Presets (Planner)
    # -----------------------------------------------------------------------

    def _save_preset(self):
        path = filedialog.asksaveasfilename(
            title="Save planner preset",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="planner_preset.json"
        )
        if not path:
            return
        data = {
            "csv_path": self.csv_path.get(), "delim": self.delim.get(),
            "layout": self.layout.get(), "spacing_axis": self.spacing_axis.get(),
            "spacing_mm": self.spacing_mm.get(), "tol_mm": self.tol_mm.get(),
            "metric": self.metric.get(),
            "start": {"x": self.start_x.get(), "y": self.start_y.get(), "z": self.start_z.get()},
            "closed_loop": self.closed_loop.get(),
        }
        with open(path, 'w') as f:
            json.dump(data, f, indent=2)
        self.app.status.set(f"Preset saved → {path}")

    def _load_preset(self):
        path = filedialog.askopenfilename(
            title="Load planner preset",
            filetypes=[("JSON", "*.json"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            with open(path, 'r') as f:
                data = json.load(f)
            self.csv_path.set(data.get("csv_path", ""))
            self.delim.set(data.get("delim", ";"))
            self.layout.set(data.get("layout", "Single omniprobe"))
            self.spacing_axis.set(data.get("spacing_axis", "Y"))
            self.spacing_mm.set(data.get("spacing_mm", "50"))
            self.tol_mm.set(data.get("tol_mm", "5"))
            self.metric.set(data.get("metric", "euclidean"))
            st = data.get("start", {})
            self.start_x.set(st.get("x", ""))
            self.start_y.set(st.get("y", ""))
            self.start_z.set(st.get("z", ""))
            self.closed_loop.set(bool(data.get("closed_loop", False)))
            self.app.status.set(f"Preset loaded ← {path}")
        except Exception as e:
            messagebox.showerror("Preset error", str(e))

# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------

def main():
    """
    Entry point: construct and run the WizardApp.
    """
    app = WizardApp()
    app.mainloop()


if __name__ == "__main__":
    # Optional convenience: write out a local copy of this file (when run from REPL)
    try:
        with open('merged_omniprobe_wizard_full.py', 'w', encoding='utf-8') as f:
            import inspect
            src = inspect.getsource(sys.modules[__name__])
            f.write(src)
    except Exception:
        # Ignore any issues writing self
        pass

    # Start the app
    try:
        main()
    except Exception as e:
        # In headless environments, Tk may fail; show clear message on stderr
        sys.stderr.write(f"Fatal UI error: {type(e).__name__}: {e}\n")
        sys.stderr.flush()

