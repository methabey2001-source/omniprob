
"""
================================================================================
Instruction Manual – FKFS Vehicle Grid Generator (GUI)
================================================================================

Purpose
-------
This desktop tool generates a CSV containing 3D measurement points in a vehicle
coordinate system. You specify axis ranges, increments (steps), per-axis sort
direction, whether to include exact max values, and the nesting priority
(e.g., x>y>z). The CSV is written with a Units header and a selectable delimiter.

What's Included
--------------
- Tkinter GUI (built into Python – no extra install needed)
- High-precision stepping via Decimal (avoids float drift)
- Axis priority as a drop-down (all permutations of x,y,z)
- Optional Point IDs column (P0001, P0002, …)
- Default CSV delimiter is semicolon (';') – changeable via the GUI

Prerequisites
-------------
- Python 3.8+ recommended (Anaconda/conda OK)
- No packages required beyond the Python standard library

How to Run
----------
Windows PowerShell (example):
    conda activate base
    python "C:\\Users\\LENOVO\\OneDrive\\Documents\\Hiwi Task\\gui_carcoords.py"

Steps in the App
----------------
1) CSV Settings:
   - Units: text field (default: mm)
   - Delimiter: dropdown (',' or ';') – default is ';'
   - Include Point IDs: checkbox (adds first column 'ID' with P0001...)

2) For each axis (X, Y, Z):
   - min, max, step (numbers; use '.' for decimals)
   - "Include max if on step": checkbox
   - direction: 'asc' or 'desc'

3) Order / Priority:
   - Dropdown with all permutations of x, y, z (controls nested loop order)

4) Output:
   - Choose the CSV path (use the "Browse..." button), then click "Generate CSV"

Important Notes
---------------
- Inclusive Max: the max is included only if it lies *exactly* on a step from min.
- Direction: keep steps positive; 'desc' will invert the iteration internally.
- Priority: determines row ordering in the CSV (outer -> middle -> inner loops).

Troubleshooting
---------------
- "Missing fields": fill in all required entries (min/max/step for all axes, priority, and path).
- "Step cannot be zero": choose non-zero steps. Choose 1 of a constant axis instead.
- "No points generated": verify ranges and step magnitude; ensure min/max align with direction.
- CSV delimiter issues: use ';' for many EU setups; Excel can import both.

================================================================================
"""

from decimal import Decimal, getcontext
import csv
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import List, Tuple

# Use high precision so stepping like 0.1 doesn't accumulate float errors
getcontext().prec = 28


# ----------------------------- Core Engine ---------------------------------- #
def frange(start: Decimal, stop: Decimal, step: Decimal, inclusive: bool) -> List[Decimal]:
    """
    Create a high-precision numeric sequence using Decimal.

    Parameters
    ----------
    start : Decimal
        The starting value for the axis.
    stop : Decimal
        The end value for the axis.
    step : Decimal
        The increment (must be non-zero). Positive for 'asc'; negative for 'desc'.
    inclusive : bool
        If True, include 'stop' only when it lies exactly on a step from 'start'.

    Returns
    -------
    List[Decimal]
        A list of Decimal values representing the axis sequence.

    Notes
    -----
    - This function avoids float drift (e.g., 0.1 + 0.2 != 0.3 problems).
    - The loop condition honors 'inclusive' only on exact step alignment.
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
    Turn a user string like 'x>y>z' into ['x', 'y', 'z'] and validate it.

    Accepts:
    - 'x>y>z' style (recommended)
    - 'x,y,z' style
    - 'xyz' contiguous style

    Raises
    ------
    ValueError
        If the result is not a permutation of ['x', 'y', 'z'].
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
    Generate all (X, Y, Z) combinations based on axis sequences and priority.

    Parameters
    ----------
    xr, yr, zr : Tuple[Decimal, Decimal]
        (min, max) pairs for X, Y, Z axes.
    xs, ys, zs : Decimal
        Steps for X, Y, Z axes.
    xinclusive, yinclusive, zinclusive : bool
        Inclusive flags for X, Y, Z axes.
    xdir, ydir, zdir : str
        'asc' or 'desc' per axis.
    priority : List[str]
        Axis nesting order, e.g., ['x', 'y', 'z'].

    Returns
    -------
    List[Tuple[Decimal, Decimal, Decimal]]
        List of all points in the requested nested iteration order.

    Notes
    -----
    - Step sign is set using the direction: 'desc' flips step negative internally.
    - The nested loop order is exactly the 'priority' provided.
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
                # Reconstruct in X, Y, Z order independent of nesting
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
    Write points to CSV with header and optional ID column.

    Parameters
    ----------
    points : list of (Decimal, Decimal, Decimal)
        Generated coordinate tuples.
    path : str
        Output CSV path. Folders must already exist.
    units : str
        Units string stored in the header's fourth column (e.g., 'Units=mm').
    delimiter : str
        CSV delimiter; default ';' for EU setups (Excel-friendly).
    include_id : bool
        If True, prepend an 'ID' column (e.g., P0001, P0002).
    id_prefix : str
        Prefix for IDs.
    id_pad : int
        Zero-padding width for the numeric part.
    """
    with open(path, "w", newline="") as f:
        writer = csv.writer(f, delimiter=delimiter)

        if include_id:
            writer.writerow(["ID", "X", "Y", "Z", f"Units={units}"])
            for i, (x, y, z) in enumerate(points, start=1):
                pid = f"{id_prefix}{str(i).zfill(id_pad)}"
                writer.writerow([pid, str(x), str(y), str(z), ""])
        else:
            writer.writerow(["X", "Y", "Z", f"Units={units}"])
            for x, y, z in points:
                writer.writerow([str(x), str(y), str(z), ""])


# ------------------------------- GUI Layer ---------------------------------- #
PRIORITY_OPTIONS = [
    "x>y>z", "x>z>y",
    "y>x>z", "y>z>x",
    "z>x>y", "z>y>x",
]


class App(tk.Tk):
    """
    Tkinter application class encapsulating UI and actions.

    Notes
    -----
    - The window is resizable in both directions.
    - Every widget is grouped logically: CSV settings, axes, priority, output.
    - Status bar shows success/errors.
    """

    def __init__(self):
        super().__init__()

        # Window title and resizability
        self.title("Vehicle Measurement Points CSV Generator")
        self.geometry("880x450")
        self.resizable(True, True)  # <-- make window resizable

        # GUI state variables
        self.units = tk.StringVar(value="mm")
        self.delim = tk.StringVar(value=";")  # default semicolon
        self.include_ids = tk.BooleanVar(value=True)

        # Axis vars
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

        # Priority dropdown
        self.priority = tk.StringVar(value=PRIORITY_OPTIONS[0])

        # Output path
        self.out_path = tk.StringVar()

        # Build UI
        self._build_ui()

    def _build_ui(self):
        """Assemble all frames and widgets."""
        pad = {"padx": 8, "pady": 6}

        # CSV Settings
        frm_top = ttk.LabelFrame(self, text="CSV Settings")
        frm_top.pack(fill="x", **pad)

        ttk.Label(frm_top, text="Units").grid(row=0, column=0, sticky="w")
        ttk.Entry(frm_top, textvariable=self.units, width=10).grid(row=0, column=1, sticky="w")

        ttk.Label(frm_top, text="Delimiter").grid(row=0, column=2, sticky="w")
        ttk.Combobox(
            frm_top, textvariable=self.delim, values=[",", ";"], width=5, state="readonly"
        ).grid(row=0, column=3, sticky="w")

        ttk.Checkbutton(frm_top, text="Include Point IDs", variable=self.include_ids).grid(
            row=0, column=4, sticky="w"
        )

        # Axis Frames
        frm_x = ttk.LabelFrame(self, text="X-axis")
        frm_y = ttk.LabelFrame(self, text="Y-axis")
        frm_z = ttk.LabelFrame(self, text="Z-axis")
        frm_x.pack(fill="x", **pad)
        frm_y.pack(fill="x", **pad)
        frm_z.pack(fill="x", **pad)

        def axis_rows(frame, min_var, max_var, step_var, inc_var, dir_var):
            """Helper to build one axis row uniformly."""
            ttk.Label(frame, text="min").grid(row=0, column=0, sticky="w")
            ttk.Entry(frame, textvariable=min_var, width=12).grid(row=0, column=1, sticky="w")
            ttk.Label(frame, text="max").grid(row=0, column=2, sticky="w")
            ttk.Entry(frame, textvariable=max_var, width=12).grid(row=0, column=3, sticky="w")
            ttk.Label(frame, text="step").grid(row=0, column=4, sticky="w")
            ttk.Entry(frame, textvariable=step_var, width=12).grid(row=0, column=5, sticky="w")
            ttk.Checkbutton(frame, text="Include max if on step", variable=inc_var).grid(
                row=0, column=6, sticky="w"
            )
            ttk.Label(frame, text="direction").grid(row=0, column=7, sticky="w")
            ttk.Combobox(frame, textvariable=dir_var, values=["asc", "desc"], width=8, state="readonly").grid(
                row=0, column=8, sticky="w"
            )

        axis_rows(frm_x, self.x_min, self.x_max, self.x_step, self.x_inc, self.x_dir)
        axis_rows(frm_y, self.y_min, self.y_max, self.y_step, self.y_inc, self.y_dir)
        axis_rows(frm_z, self.z_min, self.z_max, self.z_step, self.z_inc, self.z_dir)

        # Priority
        frm_pri = ttk.LabelFrame(self, text="Order / Priority")
        frm_pri.pack(fill="x", **pad)
        ttk.Label(frm_pri, text="Axis priority").grid(row=0, column=0, sticky="w")
        ttk.Combobox(frm_pri, textvariable=self.priority, values=PRIORITY_OPTIONS, width=10, state="readonly").grid(
            row=0, column=1, sticky="w"
        )

        # Output
        frm_out = ttk.LabelFrame(self, text="Output")
        frm_out.pack(fill="x", **pad)
        ttk.Label(frm_out, text="CSV path").grid(row=0, column=0, sticky="w")
        ttk.Entry(frm_out, textvariable=self.out_path, width=60).grid(row=0, column=1, sticky="w")
        ttk.Button(frm_out, text="Browse...", command=self.browse_out).grid(row=0, column=2, sticky="w")

        # Buttons
        frm_btn = ttk.Frame(self)
        frm_btn.pack(fill="x", **pad)
        ttk.Button(frm_btn, text="Generate CSV", command=self.on_generate).pack(side="left")
        ttk.Button(frm_btn, text="Quit", command=self.destroy).pack(side="right")

        # Status bar
        self.status = tk.StringVar(value="Ready.")
        ttk.Label(self, textvariable=self.status, relief="sunken", anchor="w").pack(fill="x", padx=8, pady=8)

    def browse_out(self):
        """Open a file dialog to select the output CSV path."""
        path = filedialog.asksaveasfilename(
            title="Save CSV",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile="car_points.csv",
        )
        if path:
            self.out_path.set(path)

    @staticmethod
    def d(s: str) -> Decimal:
        """Convert string to Decimal, raising if invalid."""
        return Decimal(s)

    def on_generate(self):
        """
        Validate inputs, build sequences, generate points, and write the CSV.
        Shows a message box on success or failure and updates the status bar.
        """
        try:
            # Validate presence of required fields
            required = [
                ("x-min", self.x_min.get()), ("x-max", self.x_max.get()), ("x-step", self.x_step.get()),
                ("y-min", self.y_min.get()), ("y-max", self.y_max.get()), ("y-step", self.y_step.get()),
                ("z-min", self.z_min.get()), ("z-max", self.z_max.get()), ("z-step", self.z_step.get()),
                ("priority", self.priority.get()), ("output path", self.out_path.get()),
            ]
            missing = [name for name, val in required if not val.strip()]
            if missing:
                raise ValueError(f"Missing fields: {', '.join(missing)}")

            # Parse priority and numerics
            prio = parse_priority(self.priority.get())
            x_min = self.d(self.x_min.get()); x_max = self.d(self.x_max.get()); x_step = self.d(self.x_step.get())
            y_min = self.d(self.y_min.get()); y_max = self.d(self.y_max.get()); y_step = self.d(self.y_step.get())
            z_min = self.d(self.z_min.get()); z_max = self.d(self.z_max.get()); z_step = self.d(self.z_step.get())

            # Generate points
            pts = generate_points(
                (x_min, x_max), x_step, self.x_inc.get(), self.x_dir.get(),
                (y_min, y_max), y_step, self.y_inc.get(), self.y_dir.get(),
                (z_min, z_max), z_step, self.z_inc.get(), self.z_dir.get(),
                prio
            )

            # Write CSV
            write_csv(
                pts,
                self.out_path.get(),
                units=self.units.get(),
                delimiter=self.delim.get(),
                include_id=self.include_ids.get(),
            )

            self.status.set(f"OK: wrote {len(pts)} points → {self.out_path.get()}")
            messagebox.showinfo("Done", f"Wrote {len(pts)} points to:\n{self.out_path.get()}")

        except Exception as e:
            self.status.set(f"Error: {e}")
            messagebox.showerror("Error", str(e))


def main():
    """Entry point: start the Tkinter event loop."""
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()