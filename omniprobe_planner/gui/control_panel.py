"""Control panel widget with all input parameters."""
from PyQt5 import QtCore, QtWidgets

class ControlPanel(QtWidgets.QWidget):
    sourceChanged = QtCore.pyqtSignal(str)
    loadCsvRequested = QtCore.pyqtSignal()
    generatePointsRequested = QtCore.pyqtSignal()
    optimizeRequested = QtCore.pyqtSignal()
    visualizePointsRequested = QtCore.pyqtSignal()
    animateRequested = QtCore.pyqtSignal()
    exportRequested = QtCore.pyqtSignal()
    clearPointsRequested = QtCore.pyqtSignal()
    deleteBlockRequested = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()
        self.connect_signals()

    def setup_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(10)

        # Data Source
        ds_group = QtWidgets.QGroupBox("1. Data Source")
        ds_layout = QtWidgets.QVBoxLayout(ds_group)
        self.source_combo = QtWidgets.QComboBox()
        self.source_combo.addItems(["Load CSV", "Generate Grid"])
        ds_layout.addWidget(self.source_combo)

        self.csv_frame = QtWidgets.QWidget()
        csv_layout = QtWidgets.QFormLayout(self.csv_frame)
        self.csv_path_edit = QtWidgets.QLineEdit()
        self.csv_browse_btn = QtWidgets.QPushButton("Browse...")
        self.csv_delim = QtWidgets.QComboBox()
        self.csv_delim.addItems([",", ";", "\t", "|"])
        self.csv_delim.setCurrentText(";")
        file_layout = QtWidgets.QHBoxLayout()
        file_layout.addWidget(self.csv_path_edit)
        file_layout.addWidget(self.csv_browse_btn)
        csv_layout.addRow("CSV File:", file_layout)
        csv_layout.addRow("Delimiter:", self.csv_delim)
        self.load_btn = QtWidgets.QPushButton("Load CSV")
        csv_layout.addRow(self.load_btn)
        ds_layout.addWidget(self.csv_frame)

        self.gen_frame = QtWidgets.QWidget()
        gen_layout = QtWidgets.QFormLayout(self.gen_frame)
        self.plane_axis = QtWidgets.QComboBox()
        self.plane_axis.addItems(["none", "X=const", "Y=const", "Z=const"])
        self.plane_value = QtWidgets.QLineEdit("0")
        gen_layout.addRow("Plane:", self.plane_axis)
        gen_layout.addRow("Value:", self.plane_value)

        self.axis_widgets = {}
        for ax in ['X', 'Y', 'Z']:
            sub = QtWidgets.QWidget()
            sub_layout = QtWidgets.QHBoxLayout(sub)
            min_edit = QtWidgets.QLineEdit("0")
            max_edit = QtWidgets.QLineEdit("100")
            step_edit = QtWidgets.QLineEdit("10")
            dir_combo = QtWidgets.QComboBox()
            dir_combo.addItems(["asc", "desc"])
            sub_layout.addWidget(QtWidgets.QLabel("Min:"))
            sub_layout.addWidget(min_edit)
            sub_layout.addWidget(QtWidgets.QLabel("Max:"))
            sub_layout.addWidget(max_edit)
            sub_layout.addWidget(QtWidgets.QLabel("Step:"))
            sub_layout.addWidget(step_edit)
            sub_layout.addWidget(QtWidgets.QLabel("Dir:"))
            sub_layout.addWidget(dir_combo)
            gen_layout.addRow(f"{ax} axis:", sub)
            self.axis_widgets[ax.lower()] = (min_edit, max_edit, step_edit, dir_combo)

        self.priority_combo = QtWidgets.QComboBox()
        self.priority_combo.addItems(["x>y>z", "x>z>y", "y>x>z", "y>z>x", "z>x>y", "z>y>x"])
        gen_layout.addRow("Priority:", self.priority_combo)
        self.generate_btn = QtWidgets.QPushButton("Generate Points")
        gen_layout.addRow(self.generate_btn)
        ds_layout.addWidget(self.gen_frame)
        layout.addWidget(ds_group)

        # Probe Configuration
        probe_group = QtWidgets.QGroupBox("2. Probe Configuration")
        probe_layout = QtWidgets.QFormLayout(probe_group)
        self.probe_type = QtWidgets.QComboBox()
        self.probe_type.addItems(["Single Omni-Probe", "Triple Omni-Probe"])
        probe_layout.addRow("Type:", self.probe_type)
        self.triple_frame = QtWidgets.QWidget()
        triple_layout = QtWidgets.QFormLayout(self.triple_frame)
        self.spacing_axis = QtWidgets.QComboBox()
        self.spacing_axis.addItems(["x", "y", "z"])
        self.spacing_mm = QtWidgets.QLineEdit("50.0")
        triple_layout.addRow("Spacing axis:", self.spacing_axis)
        triple_layout.addRow("Spacing (mm):", self.spacing_mm)
        probe_layout.addRow(self.triple_frame)
        layout.addWidget(probe_group)

        # Route Optimization
        opt_group = QtWidgets.QGroupBox("3. Route Optimization")
        opt_layout = QtWidgets.QFormLayout(opt_group)
        self.start_x = QtWidgets.QLineEdit()
        self.start_y = QtWidgets.QLineEdit()
        self.start_z = QtWidgets.QLineEdit()
        start_layout = QtWidgets.QHBoxLayout()
        start_layout.addWidget(QtWidgets.QLabel("X:"))
        start_layout.addWidget(self.start_x)
        start_layout.addWidget(QtWidgets.QLabel("Y:"))
        start_layout.addWidget(self.start_y)
        start_layout.addWidget(QtWidgets.QLabel("Z:"))
        start_layout.addWidget(self.start_z)
        opt_layout.addRow("Start point (opt):", start_layout)
        self.closed_loop = QtWidgets.QCheckBox("Closed loop")
        opt_layout.addRow(self.closed_loop)
        self.optimize_btn = QtWidgets.QPushButton("Optimize Route")
        opt_layout.addRow(self.optimize_btn)
        layout.addWidget(opt_group)

        # Actions
        action_group = QtWidgets.QGroupBox("4. Actions")
        action_layout = QtWidgets.QVBoxLayout(action_group)
        btn_grid = QtWidgets.QGridLayout()
        self.viz_btn = QtWidgets.QPushButton("Visualize Points")
        self.animate_btn = QtWidgets.QPushButton("Animate Route")
        self.export_btn = QtWidgets.QPushButton("Export Route")
        self.clear_btn = QtWidgets.QPushButton("Clear Points")
        self.delete_block_btn = QtWidgets.QPushButton("Delete Block...")
        btn_grid.addWidget(self.viz_btn, 0, 0)
        btn_grid.addWidget(self.animate_btn, 0, 1)
        btn_grid.addWidget(self.export_btn, 1, 0)
        btn_grid.addWidget(self.clear_btn, 1, 1)
        btn_grid.addWidget(self.delete_block_btn, 2, 0, 1, 2)
        action_layout.addLayout(btn_grid)
        layout.addWidget(action_group)
        layout.addStretch()

        self.on_source_changed()
        self.on_probe_type_changed()

    def connect_signals(self):
        self.source_combo.currentTextChanged.connect(self.on_source_changed)
        self.probe_type.currentTextChanged.connect(self.on_probe_type_changed)
        self.csv_browse_btn.clicked.connect(self.browse_csv)
        self.load_btn.clicked.connect(self.loadCsvRequested.emit)
        self.generate_btn.clicked.connect(self.generatePointsRequested.emit)
        self.optimize_btn.clicked.connect(self.optimizeRequested.emit)
        self.viz_btn.clicked.connect(self.visualizePointsRequested.emit)
        self.animate_btn.clicked.connect(self.animateRequested.emit)
        self.export_btn.clicked.connect(self.exportRequested.emit)
        self.clear_btn.clicked.connect(self.clearPointsRequested.emit)
        self.delete_block_btn.clicked.connect(self.deleteBlockRequested.emit)

    def on_source_changed(self):
        is_csv = self.source_combo.currentText() == "Load CSV"
        self.csv_frame.setVisible(is_csv)
        self.gen_frame.setVisible(not is_csv)

    def on_probe_type_changed(self):
        is_triple = self.probe_type.currentText() == "Triple Omni-Probe"
        self.triple_frame.setVisible(is_triple)

    def browse_csv(self):
        fname, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Select CSV", "", "CSV files (*.csv);;All files (*.*)")
        if fname:
            self.csv_path_edit.setText(fname)

    def get_csv_params(self):
        return self.csv_path_edit.text(), self.csv_delim.currentText()

    def get_generation_params(self):
        plane_txt = self.plane_axis.currentText()
        plane_axis = None
        if plane_txt != "none":
            plane_axis = {'X=const': 'x', 'Y=const': 'y', 'Z=const': 'z'}[plane_txt]
        plane_val = float(self.plane_value.text()) if plane_axis else None
        axes = {}
        for ax, (min_ed, max_ed, step_ed, dir_cb) in self.axis_widgets.items():
            axes[ax] = {
                'min': float(min_ed.text()),
                'max': float(max_ed.text()),
                'step': float(step_ed.text()),
                'dir': dir_cb.currentText()
            }
        priority = self.priority_combo.currentText().split('>')
        return {
            'axes': axes,
            'priority': priority,
            'plane_axis': plane_axis,
            'plane_value': plane_val
        }

    def get_probe_params(self):
        is_triple = self.probe_type.currentText() == "Triple Omni-Probe"
        return {
            'type': 'triple' if is_triple else 'single',
            'spacing_axis': self.spacing_axis.currentText().lower(),
            'spacing_mm': float(self.spacing_mm.text()) if is_triple else None
        }

    def get_optimization_params(self):
        start = None
        if self.start_x.text() and self.start_y.text() and self.start_z.text():
            start = (float(self.start_x.text()), float(self.start_y.text()), float(self.start_z.text()))
        return {
            'start_xyz': start,
            'closed_loop': self.closed_loop.isChecked()
        }