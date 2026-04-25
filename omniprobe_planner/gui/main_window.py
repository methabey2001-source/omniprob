"""Main window orchestrating GUI components and background tasks."""
from PyQt5 import QtCore, QtWidgets
import traceback
from typing import List, Optional

from core.data_models import Point3D, RouteResult
from core.point_generator import load_points_from_csv, generate_grid_points
from core.route_optimizer import optimize_single_probe, optimize_triple_probe
from gui.gl_widget import GLViewWidget
from gui.control_panel import ControlPanel
from gui.dialogs import DeleteBlockDialog, InstructionsDialog
from utils.logger import get_logger

logger = get_logger(__name__)


class WorkerThread(QtCore.QThread):
    finished = QtCore.pyqtSignal(object, object)

    def __init__(self, func, args=(), kwargs={}):
        super().__init__()
        self.func = func
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            result = self.func(*self.args, **self.kwargs)
            self.finished.emit(result, None)
        except Exception as e:
            self.finished.emit(None, e)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FKFS Wind Tunnel - Omni-Probe Planner")
        self.resize(1400, 900)

        self.points: List[Point3D] = []
        self.route_result: Optional[RouteResult] = None
        self.block_bounds = None

        self.central_widget = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.setCentralWidget(self.central_widget)

        self.control_panel = ControlPanel()
        self.central_widget.addWidget(self.control_panel)

        self.viewer = GLViewWidget()
        self.central_widget.addWidget(self.viewer)

        self.statusBar().showMessage("Ready")
        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setMaximum(100)
        self.statusBar().addPermanentWidget(self.progress_bar)

        self.connect_signals()

    def connect_signals(self):
        self.control_panel.loadCsvRequested.connect(self.load_csv)
        self.control_panel.generatePointsRequested.connect(self.generate_points)
        self.control_panel.optimizeRequested.connect(self.optimize_route)
        self.control_panel.visualizePointsRequested.connect(self.visualize_points)
        self.control_panel.animateRequested.connect(self.animate_route)
        self.control_panel.exportRequested.connect(self.export_route)
        self.control_panel.clearPointsRequested.connect(self.clear_points)
        self.control_panel.deleteBlockRequested.connect(self.show_delete_block_dialog)
        self.viewer.pointPicked.connect(self.delete_point_by_index)

    def run_task(self, func, args=(), kwargs={}, callback=None):
        self.progress_bar.setValue(0)
        self.statusBar().showMessage("Working...")
        self.setEnabled(False)
        self.worker = WorkerThread(func, args, kwargs)
        self.worker.finished.connect(lambda res, err: self.task_finished(res, err, callback))
        self.worker.start()

    def task_finished(self, result, error, callback):
        self.setEnabled(True)
        self.progress_bar.setValue(100)
        if error:
            self.statusBar().showMessage(f"Error: {str(error)}")
            QtWidgets.QMessageBox.critical(self, "Error", str(error))
            logger.error(traceback.format_exc())
        else:
            self.statusBar().showMessage("Done")
            if callback:
                callback(result)
        self.progress_bar.setValue(0)

    def load_csv(self):
        path, delim = self.control_panel.get_csv_params()
        if not path:
            QtWidgets.QMessageBox.warning(self, "No File", "Please select a CSV file.")
            return
        self.run_task(load_points_from_csv, args=(path, delim), callback=self.on_points_loaded)

    def on_points_loaded(self, points):
        self.points = points
        self.route_result = None
        self.viewer.set_points(points)
        self.statusBar().showMessage(f"Loaded {len(points)} points")
        logger.info(f"Loaded {len(points)} points from CSV")

    def generate_points(self):
        params = self.control_panel.get_generation_params()
        axes = params['axes']
        try:
            pts = generate_grid_points(
                axes['x']['min'], axes['x']['max'], axes['x']['step'], axes['x']['dir'],
                axes['y']['min'], axes['y']['max'], axes['y']['step'], axes['y']['dir'],
                axes['z']['min'], axes['z']['max'], axes['z']['step'], axes['z']['dir'],
                params['priority'],
                params['plane_axis'], params['plane_value']
            )
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Generation Error", str(e))
            return
        self.points = pts
        self.route_result = None
        self.viewer.set_points(pts)
        self.statusBar().showMessage(f"Generated {len(pts)} points")
        logger.info(f"Generated {len(pts)} points")

    def optimize_route(self):
        if not self.points:
            QtWidgets.QMessageBox.warning(self, "No Points", "Load or generate points first.")
            return
        probe = self.control_panel.get_probe_params()
        opt = self.control_panel.get_optimization_params()
        if probe['type'] == 'single':
            self.run_task(optimize_single_probe,
                          args=(self.points, opt['start_xyz'], opt['closed_loop']),
                          callback=self.on_route_optimized)
        else:
            self.run_task(optimize_triple_probe,
                          args=(self.points, probe['spacing_axis'], probe['spacing_mm'],
                                opt['start_xyz'], opt['closed_loop']),
                          callback=self.on_route_optimized)

    def on_route_optimized(self, route: RouteResult):
        self.route_result = route
        self.viewer.set_route(route, self.points)
        self.statusBar().showMessage(f"Route optimized: {route.total_distance:.2f} mm")
        logger.info(f"Route optimized: {route.total_distance:.2f} mm, {len(route.tour)} stops")

    def visualize_points(self):
        self.viewer.set_points(self.points)
        self.viewer.clear_route()
        self.statusBar().showMessage("Visualized points")

    def animate_route(self):
        if not self.route_result:
            QtWidgets.QMessageBox.warning(self, "No Route", "Optimize a route first.")
            return
        QtWidgets.QMessageBox.information(self, "Animation", "Route line displayed. Use mouse to orbit.")

    def export_route(self):
        if not self.route_result:
            QtWidgets.QMessageBox.warning(self, "No Route", "Optimize a route first.")
            return
        fname, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export Route", "route.csv", "CSV files (*.csv)")
        if not fname:
            return
        try:
            self._write_route_csv(fname)
            self.statusBar().showMessage(f"Exported to {fname}")
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Export Error", str(e))

    def _write_route_csv(self, filename):
        import csv
        from datetime import datetime
        with open(filename, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f, delimiter=';')
            writer.writerow(["# FKFS Wind Tunnel Omni-Probe Route"])
            writer.writerow(["# Generated:", datetime.now().isoformat()])
            writer.writerow(["# Total Distance (mm):", f"{self.route_result.total_distance:.2f}"])
            writer.writerow(["# Stops:", len(self.route_result.tour)])
            writer.writerow(["# Probe Type:", self.route_result.probe_type])
            if self.route_result.probe_type == 'triple':
                writer.writerow(["# Spacing axis:", self.route_result.reference_axis])
                writer.writerow(["# Spacing (mm):", self.route_result.spacing_mm])
                writer.writerow(["# Groups:", self.route_result.num_groups])
                writer.writerow(["# Efficiency:", f"{self.route_result.measurement_efficiency:.1f}%"])
            writer.writerow([])
            writer.writerow(["StopIndex", "Probe", "X", "Y", "Z", "Note", "IsReference"])
            stop_idx = 1
            for group in self.route_result.ordered_measurements:
                for i, pt in enumerate(group):
                    probe_num = f"P{i+1}" if self.route_result.probe_type == 'triple' else "P1"
                    is_ref = "YES" if i == 0 else "NO"
                    note = f"Stop {stop_idx}" + (f" - P{i+1}" if self.route_result.probe_type == 'triple' else "")
                    writer.writerow([stop_idx, probe_num, f"{pt.x:.6f}", f"{pt.y:.6f}", f"{pt.z:.6f}", note, is_ref])
                stop_idx += 1

    def clear_points(self):
        if self.points and QtWidgets.QMessageBox.question(self, "Clear", f"Clear {len(self.points)} points?") == QtWidgets.QMessageBox.Yes:
            self.points = []
            self.route_result = None
            self.viewer.set_points([])
            self.viewer.clear_route()
            self.viewer.remove_block()
            self.statusBar().showMessage("Points cleared")

    def show_delete_block_dialog(self):
        if not self.points:
            QtWidgets.QMessageBox.information(self, "No Points", "No points to delete.")
            return
        dlg = DeleteBlockDialog(self)
        if dlg.exec_() == QtWidgets.QDialog.Accepted:
            bounds = dlg.get_bounds()
            if bounds:
                self.delete_points_in_block(bounds)

    def delete_points_in_block(self, bounds):
        xmin, xmax, ymin, ymax, zmin, zmax = bounds
        new_points = [p for p in self.points if not (xmin <= p.x <= xmax and ymin <= p.y <= ymax and zmin <= p.z <= zmax)]
        removed = len(self.points) - len(new_points)
        if removed == 0:
            QtWidgets.QMessageBox.information(self, "No Change", "No points inside the block.")
            return
        self.points = new_points
        self.route_result = None
        self.viewer.set_points(self.points)
        self.viewer.clear_route()
        self.viewer.set_block(bounds, visible=True)
        self.block_bounds = bounds
        self.statusBar().showMessage(f"Removed {removed} points.")
        logger.info(f"Deleted {removed} points in block {bounds}")

    def delete_point_by_index(self, idx):
        if idx < 0 or idx >= len(self.points):
            return
        pt = self.points[idx]
        reply = QtWidgets.QMessageBox.question(self, "Delete Point", f"Delete point ({pt.x:.2f}, {pt.y:.2f}, {pt.z:.2f})?")
        if reply == QtWidgets.QMessageBox.Yes:
            del self.points[idx]
            self.route_result = None
            self.viewer.set_points(self.points)
            self.viewer.clear_route()
            self.statusBar().showMessage(f"Deleted point. {len(self.points)} remaining.")

    def show_instructions(self):
        dlg = InstructionsDialog(self)
        dlg.exec_()