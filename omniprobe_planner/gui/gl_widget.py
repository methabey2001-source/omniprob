import numpy as np
import pyqtgraph as pg
import pyqtgraph.opengl as gl
from pyqtgraph.opengl import MeshData
from PyQt5 import QtCore, QtGui, QtWidgets
from typing import List, Tuple, Optional

from core.data_models import Point3D

pg.setConfigOptions(antialias=True)

def create_sphere_mesh(radius=1.0, color=(1,0,0,1), pos=(0,0,0)):
    mesh_data = MeshData.sphere(rows=20, cols=20, radius=radius)
    mesh = gl.GLMeshItem(meshdata=mesh_data, smooth=True,
                         drawEdges=False, drawFaces=True,
                         faceColors=np.ones((mesh_data.faceCount(), 4)) * color)
    mesh.translate(*pos)
    return mesh

class GLViewWidget(gl.GLViewWidget):
    pointPicked = QtCore.pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setBackgroundColor('w')
        self.opts['distance'] = 40
        self.opts['azimuth'] = 45
        self.opts['elevation'] = 30

        # Axis and grid for reference
        self.axis = gl.GLAxisItem()
        self.addItem(self.axis)
        self.grid = gl.GLGridItem()
        self.grid.scale(20, 20, 1)
        self.addItem(self.grid)

        self.points_scatter = None
        self.route_line = None
        self.start_marker = None
        self.end_marker = None
        self.offset_markers = []
        self.points_data: List[Point3D] = []
        self.block_box: Optional[gl.GLBoxItem] = None
        self.point_positions = np.empty((0, 3))

    def set_points(self, points: List[Point3D]):
        print(f"[GL] set_points: {len(points)} points")
        self.points_data = points
        self.point_positions = np.array([p.as_tuple() for p in points])
        if len(points) > 0:
            print(f"[GL] Positions shape: {self.point_positions.shape}")
            print(f"[GL] X range: {self.point_positions[:,0].min():.2f} .. {self.point_positions[:,0].max():.2f}")
            print(f"[GL] Y range: {self.point_positions[:,1].min():.2f} .. {self.point_positions[:,1].max():.2f}")
            print(f"[GL] Z range: {self.point_positions[:,2].min():.2f} .. {self.point_positions[:,2].max():.2f}")

        if self.points_scatter:
            self.removeItem(self.points_scatter)
        if len(points) == 0:
            self.points_scatter = None
            return

        # Use a larger point size (20) and brighter color
        scatter = gl.GLScatterPlotItem()
        scatter.setData(pos=self.point_positions, color=(0, 0, 1, 0.8), size=20)
        self.addItem(scatter)
        self.points_scatter = scatter

        # Add a temporary large red box at the center to verify rendering
        if len(points) > 0:
            center = self.point_positions.mean(axis=0)
            test_box = gl.GLBoxItem()
            test_box.setSize(50, 50, 50)
            test_box.translate(center[0], center[1], center[2])
            test_box.setColor((1, 0, 0, 0.3))
            self.addItem(test_box)
            print(f"[GL] Added test box at {center}")

        self.auto_fit()
        self.update()

    def clear_route(self):
        if self.route_line:
            self.removeItem(self.route_line)
            self.route_line = None
        if self.start_marker:
            self.removeItem(self.start_marker)
            self.start_marker = None
        if self.end_marker:
            self.removeItem(self.end_marker)
            self.end_marker = None
        for m in self.offset_markers:
            self.removeItem(m)
        self.offset_markers.clear()

    def set_route(self, route_result, all_points: List[Point3D]):
        print(f"[GL] set_route: tour length {len(route_result.tour)}")
        self.clear_route()
        if not route_result.tour:
            return

        if route_result.probe_type == 'single':
            ref_points = [all_points[i] for i in route_result.tour]
        else:
            ref_points = [all_points[i] for i in route_result.tour]

        line_pts = np.array([p.as_tuple() for p in ref_points])
        if route_result.closed_loop and len(line_pts) > 1:
            line_pts = np.vstack([line_pts, line_pts[0]])

        self.route_line = gl.GLLinePlotItem(pos=line_pts, color=(1, 0, 0, 1), width=4)
        self.addItem(self.route_line)

        if len(ref_points) > 0:
            start_pos = ref_points[0].as_tuple()
            self.start_marker = create_sphere_mesh(radius=2.0, color=(0,1,0,1), pos=start_pos)
            self.addItem(self.start_marker)

        if not route_result.closed_loop and len(ref_points) > 1:
            end_pos = ref_points[-1].as_tuple()
            self.end_marker = create_sphere_mesh(radius=2.0, color=(1,0.5,0,1), pos=end_pos)
            self.addItem(self.end_marker)

        if route_result.probe_type == 'triple' and route_result.ordered_measurements:
            for group in route_result.ordered_measurements:
                if len(group) == 3:
                    p2, p3 = group[1], group[2]
                    for probe, color in [(p2, (0,1,1,0.8)), (p3, (1,0,1,0.8))]:
                        sphere = create_sphere_mesh(radius=1.5, color=color, pos=probe.as_tuple())
                        self.addItem(sphere)
                        self.offset_markers.append(sphere)

        self.auto_fit()
        self.update()

    def set_block(self, bounds: Tuple[float,float,float,float,float,float], visible: bool = True):
        if self.block_box:
            self.removeItem(self.block_box)
            self.block_box = None
        if not visible:
            return
        xmin, xmax, ymin, ymax, zmin, zmax = bounds
        self.block_box = gl.GLBoxItem()
        self.block_box.setSize(xmax-xmin, ymax-ymin, zmax-zmin)
        self.block_box.translate((xmin+xmax)/2, (ymin+ymax)/2, (zmin+zmax)/2)
        self.block_box.setColor((0.8,0.8,0.8,0.2))
        self.addItem(self.block_box)

    def remove_block(self):
        if self.block_box:
            self.removeItem(self.block_box)
            self.block_box = None

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton and self.point_positions.shape[0] > 0:
            pos = event.pos()
            viewport = self.getViewport()
            if viewport is None:
                return
            width = viewport.width()
            height = viewport.height()
            if width == 0 or height == 0:
                return
            x_ndc = (2.0 * pos.x() / width) - 1.0
            y_ndc = 1.0 - (2.0 * pos.y() / height)

            modelview = self.cameraState()['viewMatrix']
            projection = self.projectionMatrix()
            inv = (projection * modelview).inverted()[0]
            near = QtGui.QVector3D(x_ndc, y_ndc, -1.0)
            far = QtGui.QVector3D(x_ndc, y_ndc, 1.0)
            near_world = inv.map(near)
            far_world = inv.map(far)

            ray_origin = np.array([near_world.x(), near_world.y(), near_world.z()])
            ray_dir = far_world - near_world
            ray_dir = ray_dir / np.linalg.norm(ray_dir)

            p_vec = self.point_positions - ray_origin
            cross = np.cross(p_vec, ray_dir)
            distances = np.linalg.norm(cross, axis=1)
            min_idx = np.argmin(distances)
            if distances[min_idx] < 0.5:
                self.pointPicked.emit(min_idx)
        super().mousePressEvent(event)

    def auto_fit(self):
        if self.point_positions.shape[0] == 0:
            return
        center = self.point_positions.mean(axis=0)
        span = self.point_positions.max(axis=0) - self.point_positions.min(axis=0)
        max_span = max(span)
        if max_span < 1e-6:
            max_span = 100.0
        # Use a small multiplier to get closer – 0.8 means camera distance is 80% of the span
        dist = max_span * 0.8
        if dist < 30:
            dist = 30
        self.opts['center'] = pg.Vector(center[0], center[1], center[2])
        self.opts['distance'] = dist
        self.opts['azimuth'] = 45
        self.opts['elevation'] = 30
        print(f"[GL] auto_fit: center={center}, distance={dist}, max_span={max_span}")
        self.update()