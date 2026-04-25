"""Dialogs for block deletion, instructions, etc."""
from PyQt5 import QtWidgets

class DeleteBlockDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Delete Points in Block")
        self.setModal(True)
        self.setMinimumWidth(400)
        layout = QtWidgets.QFormLayout(self)

        self.bounds = {}
        for ax in ['X', 'Y', 'Z']:
            min_edit = QtWidgets.QLineEdit()
            max_edit = QtWidgets.QLineEdit()
            hbox = QtWidgets.QHBoxLayout()
            hbox.addWidget(QtWidgets.QLabel("Min:"))
            hbox.addWidget(min_edit)
            hbox.addWidget(QtWidgets.QLabel("Max:"))
            hbox.addWidget(max_edit)
            layout.addRow(f"{ax} axis:", hbox)
            self.bounds[ax.lower()] = (min_edit, max_edit)

        btns = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addRow(btns)

    def get_bounds(self):
        try:
            xmin = float(self.bounds['x'][0].text())
            xmax = float(self.bounds['x'][1].text())
            ymin = float(self.bounds['y'][0].text())
            ymax = float(self.bounds['y'][1].text())
            zmin = float(self.bounds['z'][0].text())
            zmax = float(self.bounds['z'][1].text())
            if xmin > xmax or ymin > ymax or zmin > zmax:
                raise ValueError
            return (xmin, xmax, ymin, ymax, zmin, zmax)
        except:
            return None


class InstructionsDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Instructions")
        self.resize(700, 600)
        layout = QtWidgets.QVBoxLayout(self)
        text = QtWidgets.QTextEdit()
        text.setReadOnly(True)
        text.setPlainText("""
FKFS Wind Tunnel Omni-Probe Planner – Instructions

1. Data Source
   - Load CSV: Provide a file with X, Y, Z columns (optional ID column). Delimiter can be set.
   - Generate Grid: Define ranges, step sizes, direction, and scan priority. Optionally constrain to a plane.

2. Probe Configuration
   - Single Omni-Probe: Traditional single‑probe measurements.
   - Triple Omni-Probe: Three probes spaced along an axis (X, Y, or Z). Set spacing (mm). The reference probe (P1) is the smallest coordinate on that axis.

3. Route Optimization
   - Manhattan distance (grid‑based movement) is used.
   - Optional start point (X, Y, Z) and closed loop.
   - Click "Optimize Route" – the route is computed in a background thread.

4. Visualization
   - Points are shown as blue dots.
   - The optimized route is a red line. Start: green sphere, End: orange sphere (if open loop).
   - Triple probe: additional cyan (P2) and magenta (P3) spheres.
   - Left‑click on a point to delete it immediately (the route is automatically cleared).

5. Deleting a Block of Points
   - Use "Delete Block..." to remove all points inside a user‑defined 3D box.
   - A translucent block will appear in the 3D view (toggle visibility in the block dialog).
   - After deletion, you must re‑optimize the route.

6. Export
   - Saves the optimized route to a structured CSV file with full metadata, probe identifiers, and notes.

For CLI usage: python app.py --config config.json --output route.csv
        """)
        layout.addWidget(text)
        btn = QtWidgets.QPushButton("Close")
        btn.clicked.connect(self.accept)
        layout.addWidget(btn)