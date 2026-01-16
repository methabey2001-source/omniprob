
"""
================================================================================
Instruction Manual – Omniprobe Traverse Planner (GUI)
================================================================================

Purpose
-------
Read a CSV of 3D measurement points (X, Y, Z), visualize them, and compute an
optimized traverse (route) for an omniprobe system with minimal travel and no
duplicate measurements.

Layouts
-------
1) Single Omniprobe
   - Visits each unique point once (deduped).

2) Triple Omniprobes (bar of 3 probes)
   - Probes spaced by distance (default 50 mm) along axis X/Y/Z.
   - Points that align ~spacing (± tolerance) can be measured in one stop.

Route Optimization
------------------
- Initial route: Nearest Neighbor (NN)
- Refinement: 2‑Opt
- Distance metric: Euclidean (default) or Manhattan
- Optional start XYZ (seeds NN with the nearest node)
- Optional “closed loop” visualization (return to start)

CSV Format & Robust Parsing
---------------------------
- Header row expected: e.g., "X;Y;Z;Units=mm" (units ignored).
- Default delimiter: ';' (EU). You can switch to ','.
- Parser tolerates:
  - Decimal comma ("12,5")
  - Thousands separators ("1.234,56", "1,234.56")
  - Unicode minus (U+2212 → '-')
  - Trailing units ("123,45 mm")
  - Blank/NaN/null -> row skipped

Run
---
(Anaconda PowerShell Prompt)
    conda activate base
    python "C:\\path\\to\\omniprobe_traverse_gui.py"

================================================================================
"""

import csv
import math
import re
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import List, Tuple, Optional, Dict, Set
from decimal import Decimal, InvalidOperation

# ----------------------------- Number Parsing ----------------------------- #
def parse_number_cell(s: str, prefer_comma: Optional[bool] = None) -> Optional[Decimal]:
    """
    Parse a CSV cell to Decimal, tolerant of EU/German styles and stray text.

    - Auto-detect decimal comma vs dot unless prefer_comma is set.
    - Strips thousands separators.
    - Converts Unicode minus (U+2212) to ASCII '-'.
    - Extracts the numeric token when units are present ("123,45 mm" -> "123,45").
    - Returns None for blanks/'nan'/'null'.
    """
    if s is None:
        return None
    s = s.strip()
    if s == '' or s.lower() in {'nan', 'null'}:
        return None

    s = s.replace('\u2212', '-')  # Unicode minus -> ASCII minus
    m = re.search(r'[-+]?[0-9]+(?:[.,][0-9]+)?', s)
    if m:
        s = m.group(0)

    if prefer_comma is None:
        # Heuristic: a single comma and it's positioned after any dot => likely decimal comma
        prefer_comma = (s.count(',') == 1 and (s.rfind(',') > s.rfind('.')))

    try:
        if prefer_comma:
            # "1.234,56" -> remove thousand dots, then ',' -> '.'
            s_norm = s.replace('.', '').replace(',', '.')
            return Decimal(s_norm)
        else:
            # "1,234.56" -> remove thousand commas; but if only comma present, treat it as decimal
            if s.count(',') == 1 and s.count('.') == 0:
                s_norm = s.replace(',', '.')
            else:
                s_norm = s.replace(',', '')
            return Decimal(s_norm)
    except InvalidOperation:
        s2 = re.sub(r'[^0-9\.\-]', '', s)
        return Decimal(s2)  # may still raise; caller handles


def dedupe_points(points: List[Tuple[Decimal, Decimal, Decimal]]) -> List[Tuple[Decimal, Decimal, Decimal]]:
    """Remove exact duplicates using Decimal string representation."""
    seen: Set[Tuple[str, str, str]] = set()
    out: List[Tuple[Decimal, Decimal, Decimal]] = []
    for x, y, z in points:
        key = (str(x), str(y), str(z))
        if key not in seen:
            seen.add(key)
            out.append((x, y, z))
    return out


def to_float_tuple(d: Tuple[Decimal, Decimal, Decimal]) -> Tuple[float, float, float]:
    """Convert a (Decimal, Decimal, Decimal) to floats for distance math."""
    return (float(d[0]), float(d[1]), float(d[2]))


# ------------------------------- Distance --------------------------------- #
def euclidean(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    dx = a[0] - b[0]; dy = a[1] - b[1]; dz = a[2] - b[2]
    return math.sqrt(dx*dx + dy*dy + dz*dz)


def manhattan(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])


# ------------------------- Triple Probe Grouping -------------------------- #
def axis_index(axis: str) -> int:
    axis = axis.lower()
    if axis == 'x': return 0
    if axis == 'y': return 1
    if axis == 'z': return 2
    raise ValueError("Axis must be one of: X, Y, Z")


def group_triplets(points: List[Tuple[Decimal, Decimal, Decimal]],
                   spacing_axis: str,
                   spacing_mm: float = 50.0,
                   tolerance_mm: float = 5.0) -> List[List[Tuple[Decimal, Decimal, Decimal]]]:
    """
    Greedily group points into up-to-3 aligned along the spacing axis.
    Returns a list of groups: [p], [p1,p2], or [p1,p2,p3].
    """
    idx = axis_index(spacing_axis)
    pts_sorted = sorted(points, key=lambda p: float(p[idx]))

    used = [False] * len(pts_sorted)
    groups: List[List[Tuple[Decimal, Decimal, Decimal]]] = []

    for i in range(len(pts_sorted)):
        if used[i]:
            continue
        base = pts_sorted[i]
        base_val = float(base[idx])

        candidates = []
        for j in range(i + 1, len(pts_sorted)):
            if used[j]:
                continue
            val_j = float(pts_sorted[j][idx])
            d = val_j - base_val
            if abs(d - spacing_mm) <= tolerance_mm or abs(d - 2*spacing_mm) <= tolerance_mm:
                candidates.append(j)
            if d > 2*spacing_mm + tolerance_mm:
                break

        selected = [i]
        if candidates:
            # Prefer spacing_mm, then try 2*spacing_mm
            c1 = min(candidates, key=lambda j: abs(float(pts_sorted[j][idx]) - (base_val + spacing_mm)))
            selected.append(c1); used[c1] = True
            c2_candidates = [j for j in candidates if j != c1]
            if c2_candidates:
                c2 = min(c2_candidates, key=lambda j: abs(float(pts_sorted[j][idx]) - (base_val + 2*spacing_mm)))
                selected.append(c2); used[c2] = True

        used[i] = True
        groups.append([pts_sorted[k] for k in selected])

    return groups


def group_centroid(group: List[Tuple[Decimal, Decimal, Decimal]]) -> Tuple[float, float, float]:
    xs = sum(float(p[0]) for p in group) / len(group)
    ys = sum(float(p[1]) for p in group) / len(group)
    zs = sum(float(p[2]) for p in group) / len(group)
    return (xs, ys, zs)


# ------------------------------- TSP Heuristics --------------------------- #
def nearest_neighbor(nodes: List[Tuple[float, float, float]], start_idx: int, dist_fn) -> List[int]:
    n = len(nodes)
    unvisited = set(range(n))
    tour = [start_idx]; unvisited.remove(start_idx); current = start_idx
    while unvisited:
        nxt = min(unvisited, key=lambda j: dist_fn(nodes[current], nodes[j]))
        tour.append(nxt); unvisited.remove(nxt); current = nxt
    return tour


def two_opt(nodes: List[Tuple[float, float, float]], tour: List[int], dist_fn, max_iter: int = 2000) -> List[int]:
    def length(t: List[int]) -> float:
        return sum(dist_fn(nodes[t[i]], nodes[t[i+1]]) for i in range(len(t)-1))
    best = tour[:]; best_len = length(best); improved = True; iters = 0
    while improved and iters < max_iter:
        improved = False; iters += 1
        for i in range(1, len(best) - 2):
            for k in range(i + 1, len(best)):
                if k - i == 1:  # adjacent segments
                    continue
                new = best[:]; new[i:k] = reversed(best[i:k]); new_len = length(new)
                if new_len < best_len:
                    best, best_len, improved = new, new_len, True
    return best


# ------------------------------- Route Builders --------------------------- #
def build_route_single(points: List[Tuple[Decimal, Decimal, Decimal]],
                       dist_metric: str,
                       start_xyz: Optional[Tuple[float, float, float]] = None,
                       closed_loop: bool = False) -> Dict:
    nodes = [to_float_tuple(p) for p in points]
    dist_fn = euclidean if dist_metric == 'euclidean' else manhattan
    start_idx = min(range(len(nodes)), key=lambda i: dist_fn(nodes[i], start_xyz)) if (start_xyz and nodes) else 0
    tour = nearest_neighbor(nodes, start_idx, dist_fn)
    tour = two_opt(nodes, tour, dist_fn)
    return {
        "nodes": nodes,
        "tour": tour,
        "ordered_measurements": [[points[i]] for i in tour],
        "closed_loop": closed_loop
    }


def build_route_triple(points: List[Tuple[Decimal, Decimal, Decimal]],
                       axis: str,
                       spacing_mm: float,
                       tol_mm: float,
                       dist_metric: str,
                       start_xyz: Optional[Tuple[float, float, float]] = None,
                       closed_loop: bool = False) -> Dict:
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


# ---------------------------------- GUI App -------------------------------- #
class OmniprobeApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Omniprobe Traverse Planner")
        self.geometry("1024x720")
        self.resizable(True, True)

        # State
        self.csv_path = tk.StringVar()
        self.delim = tk.StringVar(value=";")
        self.layout = tk.StringVar(value="Single omniprobe")
        self.spacing_axis = tk.StringVar(value="Y")
        self.spacing_mm = tk.StringVar(value="50")
        self.tol_mm = tk.StringVar(value="5")
        self.metric = tk.StringVar(value="euclidean")
        self.start_x = tk.StringVar(); self.start_y = tk.StringVar(); self.start_z = tk.StringVar()
        self.closed_loop = tk.BooleanVar(value=False)

        self.points: List[Tuple[Decimal, Decimal, Decimal]] = []
        self.result: Optional[Dict] = None
        self.canvas = None  # Matplotlib canvas
        self._build_ui()

    # ---- Lazy Matplotlib binding: avoid misleading "install matplotlib" ---- #
    def _ensure_matplotlib(self) -> Tuple[bool, str]:
        """
        Lazy-load Matplotlib with TkAgg backend and bind objects used by the GUI.
        Returns (ok: bool, err: str). On success, sets self._plt and self._Canvas.
        """
        if hasattr(self, "_plt") and hasattr(self, "_Canvas"):
            return True, ""
        try:
            import matplotlib
            matplotlib.use("TkAgg")
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg as _Canvas
            import matplotlib.pyplot as _plt
            self._Canvas = _Canvas
            self._plt = _plt
            return True, ""
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def _build_ui(self):
        pad = {"padx": 8, "pady": 6}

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
        ttk.Combobox(frm_cfg, textvariable=self.layout, values=["Single omniprobe", "Triple omniprobes (bar)"],
                     width=28, state="readonly").grid(row=0, column=1, sticky="w")
        ttk.Label(frm_cfg, text="Spacing axis (Triple)").grid(row=0, column=2, sticky="w")
        ttk.Combobox(frm_cfg, textvariable=self.spacing_axis, values=["X", "Y", "Z"], width=6, state="readonly").grid(row=0, column=3, sticky="w")
        ttk.Label(frm_cfg, text="Spacing [mm]").grid(row=0, column=4, sticky="w")
        ttk.Entry(frm_cfg, textvariable=self.spacing_mm, width=8).grid(row=0, column=5, sticky="w")
        ttk.Label(frm_cfg, text="Tolerance [mm]").grid(row=0, column=6, sticky="w")
        ttk.Entry(frm_cfg, textvariable=self.tol_mm, width=8).grid(row=0, column=7, sticky="w")
        ttk.Label(frm_cfg, text="Metric").grid(row=1, column=0, sticky="w")
        ttk.Combobox(frm_cfg, textvariable=self.metric, values=["euclidean", "manhattan"],
                     width=12, state="readonly").grid(row=1, column=1, sticky="w")
        ttk.Label(frm_cfg, text="Start X").grid(row=1, column=2, sticky="w")
        ttk.Entry(frm_cfg, textvariable=self.start_x, width=10).grid(row=1, column=3, sticky="w")
        ttk.Label(frm_cfg, text="Start Y").grid(row=1, column=4, sticky="w")
        ttk.Entry(frm_cfg, textvariable=self.start_y, width=10).grid(row=1, column=5, sticky="w")
        ttk.Label(frm_cfg, text="Start Z").grid(row=1, column=6, sticky="w")
        ttk.Entry(frm_cfg, textvariable=self.start_z, width=10).grid(row=1, column=7, sticky="w")
        ttk.Checkbutton(frm_cfg, text="Closed loop (visualize return to start)", variable=self.closed_loop).grid(row=1, column=8, sticky="w")

        # Actions
        frm_act = ttk.Frame(self); frm_act.pack(fill="x", **pad)
        ttk.Button(frm_act, text="Analyze & Optimize", command=self._analyze_optimize).pack(side="left")
        ttk.Button(frm_act, text="Visualize", command=self._visualize).pack(side="left")
        ttk.Button(frm_act, text="Export Route CSV", command=self._export_route).pack(side="left")

        # Status
        self.status = tk.StringVar(value="Ready.")
        ttk.Label(self, textvariable=self.status, relief="sunken", anchor="w").pack(fill="x", padx=8, pady=8)

    # ------------------------------- Handlers ------------------------------- #
    def _browse_csv(self):
        path = filedialog.askopenfilename(title="Select measurement CSV",
                                          filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if path:
            self.csv_path.set(path)

    def _load_csv(self):
        try:
            if not self.csv_path.get():
                raise ValueError("Please select a CSV path.")

            points: List[Tuple[Decimal, Decimal, Decimal]] = []
            rownum = 1
            prefer_comma = (self.delim.get() == ';')

            with open(self.csv_path.get(), "r", newline="") as f:
                reader = csv.reader(f, delimiter=self.delim.get())
                header = next(reader, None)  # skip header
                for row in reader:
                    rownum += 1
                    if len(row) < 3:
                        continue
                    try:
                        x = parse_number_cell(row[0], prefer_comma=prefer_comma)
                        y = parse_number_cell(row[1], prefer_comma=prefer_comma)
                        z = parse_number_cell(row[2], prefer_comma=prefer_comma)
                        if x is None or y is None or z is None:
                            continue
                        points.append((x, y, z))
                    except Exception as cell_err:
                        raise ValueError(f"Cannot parse numeric values at CSV row {rownum} "
                                         f"(X='{row[0]}', Y='{row[1]}', Z='{row[2]}'): {cell_err}")

            points = dedupe_points(points)
            self.points = points
            self.status.set(f"Loaded {len(points)} unique points.")
            messagebox.showinfo("CSV Loaded", f"Loaded {len(points)} unique points.")
        except Exception as e:
            self.status.set(f"Load error: {e}")
            messagebox.showerror("Load error", str(e))

    def _get_start_xyz(self) -> Optional[Tuple[float, float, float]]:
        sx = self.start_x.get().strip(); sy = self.start_y.get().strip(); sz = self.start_z.get().strip()
        if not sx or not sy or not sz:
            return None
        try:
            return (float(sx), float(sy), float(sz))
        except:
            raise ValueError("Start X/Y/Z must be numeric.")

    def _analyze_optimize(self):
        try:
            if not self.points:
                raise ValueError("No points loaded. Please load a CSV first.")

            start_xyz = self._get_start_xyz()
            closed_loop = self.closed_loop.get()
            metric = self.metric.get()

            if self.layout.get() == "Single omniprobe":
                self.result = build_route_single(self.points, metric, start_xyz, closed_loop)
            else:
                axis = self.spacing_axis.get().lower()
                spacing = float(self.spacing_mm.get()); tol = float(self.tol_mm.get())
                self.result = build_route_triple(self.points, axis, spacing, tol, metric, start_xyz, closed_loop)

            n_nodes = len(self.result["tour"])
            ordered = self.result["ordered_measurements"]
            n_meas = sum(len(g) if isinstance(g, list) else 1 for g in ordered)
            self.status.set(f"Optimized: {n_nodes} route stops covering {n_meas} measurements.")
            messagebox.showinfo("Optimized", f"Route has {n_nodes} stops; covers {n_meas} measurements.")
        except Exception as e:
            self.status.set(f"Analyze error: {e}")
            messagebox.showerror("Analyze error", str(e))

    def _visualize(self):
        try:
            if self.result is None:
                raise ValueError("No route yet. Click 'Analyze & Optimize' first.")

            ok, err = self._ensure_matplotlib()
            if not ok:
                raise RuntimeError(
                    f"Matplotlib/Tk backend not available: {err}\n"
                    f"Tip: conda install matplotlib tk  (or python -m pip install matplotlib)"
                )

            plt = self._plt
            FigureCanvasTkAgg = self._Canvas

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

            ax.set_title("Omniprobe Traverse")
            ax.set_xlabel("X (mm)"); ax.set_ylabel("Y (mm)"); ax.set_zlabel("Z (mm)")
            ax.legend(loc="upper left")

            if self.canvas is not None:
                self.canvas.get_tk_widget().destroy()
            self.canvas = FigureCanvasTkAgg(fig, master=self)
            self.canvas.draw()
            self.canvas.get_tk_widget().pack(fill="both", expand=True)

            self.status.set("Visualization updated.")
        except Exception as e:
            self.status.set(f"Visualize error: {e}")
            messagebox.showerror("Visualize error", str(e))

    def _export_route(self):
        try:
            if self.result is None:
                raise ValueError("No route yet. Click 'Analyze & Optimize' first.")
            path = filedialog.asksaveasfilename(title="Save route CSV",
                                                defaultextension=".csv",
                                                filetypes=[("CSV files", "*.csv")],
                                                initialfile="omniprobe_route.csv")
            if not path:
                return
            with open(path, "w", newline="") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow(["StopIndex", "X", "Y", "Z"])
                stop_idx = 1
                for item in self.result["ordered_measurements"]:
                    if isinstance(item, list):
                        for p in item:
                            writer.writerow([stop_idx, str(p[0]), str(p[1]), str(p[2])])
                    else:
                        for p in item:
                            writer.writerow([stop_idx, str(p[0]), str(p[1]), str(p[2])])
                    stop_idx += 1
            self.status.set(f"Route exported → {path}")
            messagebox.showinfo("Exported", f"Route saved to:\n{path}")
        except Exception as e:
            self.status.set(f"Export error: {e}")
            messagebox.showerror("Export error", str(e))


def main():
    app = OmniprobeApp()
    app.mainloop()


if __name__ == "__main__":
    main()