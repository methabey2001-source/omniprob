"""
FKFS Wind Tunnel - Omni-Probe Planner (Production)
==================================================
Single-screen application for omni-probe measurement planning
Supports both single and triple omni-probe configurations
Optimized for 2000+ points with efficient route planning
"""

import sys
import os
import csv
import json
import re
import time
import math
import threading
import queue
import pickle
import hashlib
import functools
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation, getcontext
from typing import Dict, List, Optional, Tuple, Any
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

# GUI Imports
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

# Optional performance libraries
NUMPY_AVAILABLE = False
SCIPY_AVAILABLE = False
MATPLOTLIB_AVAILABLE = False

try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    pass

try:
    from scipy.spatial.distance import cdist
    SCIPY_AVAILABLE = True
except ImportError:
    pass

try:
    import matplotlib
    matplotlib.use('TkAgg')
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d import Axes3D
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
    from matplotlib.animation import FuncAnimation
    MATPLOTLIB_AVAILABLE = True
except ImportError:
    pass

# Configure Decimal precision
getcontext().prec = 28

# ---------------------------------------------------------------------------
# Logging Configuration
# ---------------------------------------------------------------------------

def setup_logging():
    """Configure logging for the application."""
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')
    os.makedirs(log_dir, exist_ok=True)
    
    log_file = os.path.join(log_dir, f'omniprobe_{datetime.now().strftime("%Y%m%d")}.log')
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file, encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)

logger = setup_logging()

# ---------------------------------------------------------------------------
# Performance Utilities
# ---------------------------------------------------------------------------

@contextmanager
def measure_time(description=""):
    """Context manager to measure execution time."""
    start = time.time()
    yield
    end = time.time()
    elapsed = end - start
    if description:
        logger.info(f"{description}: {elapsed:.3f}s")

class LRUCache:
    """Least Recently Used cache with size limit."""
    
    def __init__(self, maxsize=128):
        self.maxsize = maxsize
        self.cache = {}
        self.order = []
        self.hits = 0
        self.misses = 0
        self.lock = threading.RLock()
    
    def __call__(self, func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            try:
                key_data = (func.__name__, args[1:], sorted(kwargs.items()))
                key = hashlib.md5(pickle.dumps(key_data)).hexdigest()
            except Exception as e:
                logger.warning(f"Cache key generation failed: {e}")
                return func(*args, **kwargs)
            
            with self.lock:
                if key in self.cache:
                    self.order.remove(key)
                    self.order.append(key)
                    self.hits += 1
                    return self.cache[key]
            
            result = func(*args, **kwargs)
            
            with self.lock:
                self.misses += 1
                self.cache[key] = result
                self.order.append(key)
                
                if len(self.cache) > self.maxsize:
                    oldest = self.order.pop(0)
                    del self.cache[oldest]
            
            return result
        return wrapper
    
    def clear(self):
        """Clear the cache."""
        with self.lock:
            self.cache.clear()
            self.order.clear()
            self.hits = 0
            self.misses = 0
    
    def stats(self):
        """Get cache statistics."""
        with self.lock:
            total = self.hits + self.misses
            hit_rate = (self.hits / total * 100) if total > 0 else 0
            return {
                'size': len(self.cache),
                'maxsize': self.maxsize,
                'hits': self.hits,
                'misses': self.misses,
                'hit_rate': f"{hit_rate:.1f}%"
            }

def memoize_lru(maxsize=128):
    """Memoization decorator with LRU eviction."""
    return LRUCache(maxsize)

# ---------------------------------------------------------------------------
# Core Utilities
# ---------------------------------------------------------------------------

def parse_number_cell(s: str, prefer_comma: Optional[bool] = None) -> Optional[Decimal]:
    """Parse CSV cell into Decimal, robust to EU/German formats."""
    if s is None:
        return None
    s = s.strip()
    if s == '' or s.lower() in {'nan', 'null', 'none'}:
        return None
    
    # Handle negative signs
    s = s.replace('\u2212', '-').replace('\u2013', '-')
    
    # Extract the first number pattern
    m = re.search(r"[\-\+]?\d+(?:[.,]\d+)?(?:[eE][\+\-]?\d+)?", s)
    if m:
        s = m.group(0)
    
    if prefer_comma is None:
        comma_count = s.count(',')
        dot_count = s.count('.')
        if comma_count == 1 and dot_count == 0:
            prefer_comma = True
        elif dot_count == 1 and comma_count == 0:
            prefer_comma = False
        elif comma_count >= 1 and dot_count >= 1:
            prefer_comma = True
        else:
            prefer_comma = False
    
    try:
        if prefer_comma:
            if s.count('.') >= 1 and s.count(',') == 1:
                s = s.replace('.', '').replace(',', '.')
            elif s.count(',') == 1:
                s = s.replace(',', '.')
            return Decimal(s)
        else:
            if s.count(',') == 1 and s.count('.') == 0:
                return Decimal(s.replace(',', '.'))
            s = s.replace(',', '')
            return Decimal(s)
    except InvalidOperation:
        s2 = re.sub(r"[^\d\.\-]", '', s)
        try:
            return Decimal(s2) if s2 else None
        except InvalidOperation:
            logger.warning(f"Failed to parse number: {s}")
            return None

def manhattan_distance(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    """Calculate Manhattan (grid) distance between two points."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])

def parse_priority(s: str) -> List[str]:
    """Parse priority string like 'x>y>z' into ['x','y','z'] order."""
    s = s.strip().lower().replace(" ", "")
    if ">" in s:
        parts = s.split(">")
    elif "," in s:
        parts = s.split(",")
    elif len(s) == 3:
        parts = list(s)
    else:
        parts = ["x", "y", "z"]
    
    valid_axes = {"x", "y", "z"}
    if len(parts) != 3 or set(parts) != valid_axes:
        raise ValueError(f"Priority must be a permutation of x,y,z. Got: {parts}")
    return parts

# ---------------------------------------------------------------------------
# Point Generation Engine
# ---------------------------------------------------------------------------

class PointGenerator:
    """Efficient point generation with plane constraint support."""
    
    @staticmethod
    def generate_grid_points(
        x_min: Decimal, x_max: Decimal, x_step: Decimal, x_dir: str,
        y_min: Decimal, y_max: Decimal, y_step: Decimal, y_dir: str,
        z_min: Decimal, z_max: Decimal, z_step: Decimal, z_dir: str,
        priority: List[str],
        plane_axis: Optional[str] = None,
        plane_value: Optional[Decimal] = None
    ) -> List[Tuple[Decimal, Decimal, Decimal]]:
        """Generate grid points with optional plane constraint."""
        
        def frange(start: Decimal, stop: Decimal, step: Decimal, direction: str) -> List[Decimal]:
            """Generate range inclusive of endpoints."""
            if step == 0:
                raise ValueError("Step cannot be zero")
            
            values = []
            if direction == "asc":
                current = start
                while current <= stop:
                    values.append(current)
                    current += step
            else:  # desc
                current = start
                while current >= stop:
                    values.append(current)
                    current -= step
            return values
        
        # Apply plane constraint if specified
        if plane_axis == 'x' and plane_value is not None:
            x_seq = [plane_value]
            x_step_dir = Decimal('0')
        else:
            x_step_dir = x_step if x_dir == "asc" else -x_step
            x_seq = frange(x_min, x_max, x_step_dir, x_dir)
        
        if plane_axis == 'y' and plane_value is not None:
            y_seq = [plane_value]
            y_step_dir = Decimal('0')
        else:
            y_step_dir = y_step if y_dir == "asc" else -y_step
            y_seq = frange(y_min, y_max, y_step_dir, y_dir)
        
        if plane_axis == 'z' and plane_value is not None:
            z_seq = [plane_value]
            z_step_dir = Decimal('0')
        else:
            z_step_dir = z_step if z_dir == "asc" else -z_step
            z_seq = frange(z_min, z_max, z_step_dir, z_dir)
        
        # Generate points based on priority
        axes = {"x": x_seq, "y": y_seq, "z": z_seq}
        a0, a1, a2 = priority
        
        points = []
        for v0 in axes[a0]:
            for v1 in axes[a1]:
                for v2 in axes[a2]:
                    coords = {a0: v0, a1: v1, a2: v2}
                    points.append((coords["x"], coords["y"], coords["z"]))
        
        return points

# ---------------------------------------------------------------------------
# Enhanced Route Optimization Engine
# ---------------------------------------------------------------------------

class EnhancedRouteOptimizer:
    """Enhanced route planner with improved triple probe support.
    
    Triple Probe Concept: Three probes mounted together measure simultaneously.
    - Reference probe (typically P1) defines the measurement stop
    - Two additional probes (P2, P3) measure simultaneously at fixed offsets
    - Spacing defines distance between probes along specified axis
    - Only Manhattan distance used (grid-based movement in wind tunnel)
    """
    
    def __init__(self):
        self.cache = LRUCache(maxsize=256)
        logger.info("EnhancedRouteOptimizer initialized with Manhattan-only distance")
    
    @memoize_lru(maxsize=256)
    def optimize_route_single(
        self,
        points: List[Tuple[Decimal, Decimal, Decimal, Optional[str]]],
        start_xyz: Optional[Tuple[float, float, float]] = None,
        closed_loop: bool = False
    ) -> Dict[str, Any]:
        """Optimize route for single probe setup using Manhattan distance."""
        logger.info(f"Optimizing single probe route for {len(points)} points")
        
        with measure_time("Single probe optimization"):
            # Convert points to float tuples
            nodes = [(float(p[0]), float(p[1]), float(p[2])) for p in points]
            
            if not nodes:
                raise ValueError("No points to optimize")
            
            # Determine starting point
            if start_xyz and nodes:
                start_idx = min(range(len(nodes)), 
                              key=lambda i: manhattan_distance(nodes[i], start_xyz))
            else:
                start_idx = 0
            
            # Apply optimization using Manhattan distance
            tour = self.nearest_neighbor_manhattan(nodes, start_idx)
            tour = self.two_opt_optimize_manhattan(nodes, tour)
            
            # Calculate total distance (Manhattan)
            total_dist = 0.0
            for i in range(len(tour) - 1):
                total_dist += manhattan_distance(nodes[tour[i]], nodes[tour[i+1]])
            
            if closed_loop and len(tour) > 1:
                total_dist += manhattan_distance(nodes[tour[-1]], nodes[tour[0]])
            
            # Prepare ordered measurements
            ordered = [[points[i]] for i in tour]
            
            result = {
                "nodes": nodes,
                "tour": tour,
                "ordered_measurements": ordered,
                "total_distance": total_dist,
                "closed_loop": closed_loop,
                "num_points": len(points),
                "distance_metric": "manhattan",
                "probe_type": "single"
            }
            
            logger.info(f"Single probe route optimized: {total_dist:.2f} mm, {len(tour)} stops")
            return result
    
    @memoize_lru(maxsize=256)
    def optimize_route_triple(
        self,
        points: List[Tuple[Decimal, Decimal, Decimal, Optional[str]]],
        axis: str = 'y',
        spacing_mm: float = 50.0,
        start_xyz: Optional[Tuple[float, float, float]] = None,
        closed_loop: bool = False
    ) -> Dict[str, Any]:
        """Optimize route for triple omni-probe setup with simultaneous measurements.
        
        Triple Probe Design:
        - Three probes mounted together, moving as one unit
        - At each stop, all three probes measure different points simultaneously
        - Reference probe (P1) defines the measurement position
        - P2 and P3 are offset by fixed distances along specified axis
        - Only route the reference probe, others follow with fixed offsets
        
        Args:
            points: List of (x, y, z, id) tuples for reference probe positions
            axis: Axis along which probes are spaced ('x', 'y', or 'z')
            spacing_mm: Distance between adjacent probes in mm
            start_xyz: Optional starting position
            closed_loop: Whether to return to starting point
        """
        logger.info(f"Optimizing triple probe route for {len(points)} points")
        logger.info(f"Probe spacing: {spacing_mm}mm along {axis}-axis")
        
        with measure_time("Triple probe optimization"):
            if not points:
                raise ValueError("No points provided for optimization")
            
            # Group points into triple-probe measurement positions
            measurement_groups = self.group_measurement_positions(
                points, axis, spacing_mm
            )
            
            if not measurement_groups:
                raise ValueError(
                    f"No valid triple-probe measurement positions found.\n"
                    f"Check spacing ({spacing_mm}mm) settings.\n"
                    f"Points must allow formation of groups of 3 along {axis}-axis."
                )
            
            logger.info(f"Formed {len(measurement_groups)} measurement positions from {len(points)} points")
            
            # Extract reference points (P1 positions) for route optimization
            axis_map = {'x': 0, 'y': 1, 'z': 2}
            axis_idx = axis_map[axis.lower()]
            
            ref_points = []  # Positions of reference probe (P1)
            probe_offsets = []  # Offsets for P2 and P3 from P1
            valid_groups = []  # Complete measurement groups [[P1, P2, P3], ...]
            
            for group in measurement_groups:
                if len(group) != 3:
                    logger.warning(f"Skipping invalid group size: {len(group)}")
                    continue
                
                # Sort group by axis coordinate to ensure P1 is reference (smallest coordinate)
                sorted_group = sorted(group, key=lambda p: float(p[axis_idx]))
                
                # P1 is the reference probe (leftmost/smallest coordinate)
                p1 = sorted_group[0]
                p2 = sorted_group[1]
                p3 = sorted_group[2]
                
                # Calculate offsets for P2 and P3 from P1
                offset_p2 = (
                    float(p2[0]) - float(p1[0]),
                    float(p2[1]) - float(p1[1]),
                    float(p2[2]) - float(p1[2])
                )
                offset_p3 = (
                    float(p3[0]) - float(p1[0]),
                    float(p3[1]) - float(p1[1]),
                    float(p3[2]) - float(p1[2])
                )
                
                # Store reference point and offsets
                ref_points.append((float(p1[0]), float(p1[1]), float(p1[2])))
                probe_offsets.append([offset_p2, offset_p3])
                valid_groups.append(sorted_group)
            
            if not ref_points:
                raise ValueError("No valid reference points found for route optimization")
            
            # Optimize route for reference probe positions using Manhattan distance
            if start_xyz and ref_points:
                start_idx = min(range(len(ref_points)), 
                              key=lambda i: manhattan_distance(ref_points[i], start_xyz))
            else:
                start_idx = 0
            
            # Use Manhattan-based optimization
            tour = self.nearest_neighbor_manhattan(ref_points, start_idx)
            tour = self.two_opt_optimize_manhattan(ref_points, tour)
            
            # Calculate total Manhattan distance for reference probe route
            total_dist = 0.0
            for i in range(len(tour) - 1):
                total_dist += manhattan_distance(ref_points[tour[i]], ref_points[tour[i+1]])
            
            if closed_loop and len(tour) > 1:
                total_dist += manhattan_distance(ref_points[tour[-1]], ref_points[tour[0]])
            
            # Prepare ordered measurements in tour order
            ordered_measurements = [valid_groups[i] for i in tour]
            
            # Calculate efficiency
            total_points = len(points)
            measured_points = len(valid_groups) * 3
            ungrouped_points = total_points - measured_points
            efficiency = (measured_points / total_points * 100) if total_points > 0 else 0
            
            result = {
                "nodes": ref_points,
                "tour": tour,
                "ordered_measurements": ordered_measurements,
                "total_distance": total_dist,
                "closed_loop": closed_loop,
                "probe_offsets": probe_offsets,
                "reference_axis": axis,
                "spacing_mm": spacing_mm,
                "num_groups": len(valid_groups),
                "distance_metric": "manhattan",
                "probe_type": "triple",
                "total_points": total_points,
                "measured_points": measured_points,
                "ungrouped_points": ungrouped_points,
                "measurement_efficiency": f"{efficiency:.1f}%",
                "notes": "Triple probe: 3 simultaneous measurements per stop. P1 is reference (smallest coordinate)."
            }
            
            logger.info(f"Triple probe route optimized: {total_dist:.2f} mm, {len(tour)} stops")
            logger.info(f"Measurement efficiency: {result['measurement_efficiency']} ({measured_points}/{total_points} points)")
            
            return result
    
    def group_measurement_positions(
        self,
        points: List[Tuple[Decimal, Decimal, Decimal, Optional[str]]],
        axis: str,
        spacing_mm: float
    ) -> List[List[Tuple[Decimal, Decimal, Decimal, Optional[str]]]]:
        """Group points into triple-probe measurement positions.
        
        For each measurement position, we need 3 points that are spaced
        along the specified axis with the given spacing (within a small epsilon).
        
        Strategy:
        1. Sort all points by the spacing axis
        2. For each potential reference point (P1), look for P2 and P3
        3. P2 should be at ~spacing, P3 at ~2*spacing from P1
        4. Mark used points to avoid reusing
        """
        EPS = 1e-9  # Small tolerance for floating point comparisons
        
        if len(points) < 3:
            return []
        
        axis_map = {'x': 0, 'y': 1, 'z': 2}
        axis_idx = axis_map[axis.lower()]
        
        # Sort points by the spacing axis
        sorted_points = sorted(points, key=lambda p: float(p[axis_idx]))
        
        used = [False] * len(sorted_points)
        groups = []
        
        for i in range(len(sorted_points)):
            if used[i]:
                continue
            
            p1 = sorted_points[i]
            p1_val = float(p1[axis_idx])
            
            # Find candidates for P2 and P3
            p2_candidates = []
            p3_candidates = []
            
            for j in range(i + 1, len(sorted_points)):
                if used[j]:
                    continue
                
                point_j = sorted_points[j]
                point_val = float(point_j[axis_idx])
                distance = point_val - p1_val
                
                # Check if this point could be P2 or P3 (within epsilon)
                if abs(distance - spacing_mm) <= EPS:
                    p2_candidates.append((j, point_j, distance))
                elif abs(distance - 2 * spacing_mm) <= EPS:
                    p3_candidates.append((j, point_j, distance))
                
                # Stop searching if we're beyond reasonable range
                if distance > 2 * spacing_mm + EPS:
                    break
            
            # Try to form a group with the closest matches
            if p2_candidates and p3_candidates:
                # Sort candidates by how close they are to ideal spacing
                p2_candidates.sort(key=lambda x: abs(x[2] - spacing_mm))
                p3_candidates.sort(key=lambda x: abs(x[2] - 2 * spacing_mm))
                
                # Take the best matches
                best_p2_idx, best_p2, p2_dist = p2_candidates[0]
                best_p3_idx, best_p3, p3_dist = p3_candidates[0]
                
                # Check that points are in correct order along axis
                if (float(p1[axis_idx]) < float(best_p2[axis_idx]) < float(best_p3[axis_idx]) and
                    abs(p2_dist - spacing_mm) <= EPS and
                    abs(p3_dist - 2 * spacing_mm) <= EPS):
                    
                    # Create group
                    group = [p1, best_p2, best_p3]
                    groups.append(group)
                    
                    # Mark points as used
                    used[i] = True
                    used[best_p2_idx] = True
                    used[best_p3_idx] = True
        
        return groups
    
    def nearest_neighbor_manhattan(self, nodes: List[Tuple[float, float, float]], start_idx: int = 0):
        """Nearest neighbor algorithm using Manhattan distance."""
        n = len(nodes)
        visited = [False] * n
        tour = [start_idx]
        visited[start_idx] = True
        
        for _ in range(n - 1):
            current = tour[-1]
            min_dist = float('inf')
            next_idx = -1
            
            # Find nearest unvisited neighbor using Manhattan distance
            for j in range(n):
                if not visited[j]:
                    dist = manhattan_distance(nodes[current], nodes[j])
                    if dist < min_dist:
                        min_dist = dist
                        next_idx = j
            
            if next_idx != -1:
                tour.append(next_idx)
                visited[next_idx] = True
        
        return tour
    
    def two_opt_optimize_manhattan(self, nodes: List[Tuple[float, float, float]], tour: List[int], max_iter: int = 100):
        """2-opt optimization using Manhattan distance."""
        best_tour = tour[:]
        best_length = self.tour_length_manhattan(nodes, best_tour)
        improved = True
        iteration = 0
        
        while improved and iteration < max_iter:
            improved = False
            iteration += 1
            
            for i in range(1, len(best_tour) - 2):
                for k in range(i + 1, len(best_tour)):
                    if k - i <= 1:
                        continue
                    
                    # Try swapping edges (i-1,i) and (k-1,k) with (i-1,k-1) and (i,k)
                    new_tour = best_tour[:i] + best_tour[i:k][::-1] + best_tour[k:]
                    new_length = self.tour_length_manhattan(nodes, new_tour)
                    
                    if new_length < best_length:
                        best_tour = new_tour
                        best_length = new_length
                        improved = True
                        break
                
                if improved:
                    break
        
        return best_tour
    
    def tour_length_manhattan(self, nodes: List[Tuple[float, float, float]], tour: List[int]) -> float:
        """Calculate Manhattan length of a tour."""
        total = 0.0
        for i in range(len(tour) - 1):
            total += manhattan_distance(nodes[tour[i]], nodes[tour[i+1]])
        return total

# ---------------------------------------------------------------------------
# Thread Management
# ---------------------------------------------------------------------------

class AsyncTaskManager:
    """Manages background tasks to keep GUI responsive."""
    
    def __init__(self, gui):
        self.gui = gui
        self.thread_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="TaskWorker")
        self.task_queue = queue.Queue()
        self.is_running = True
        self.worker_thread = threading.Thread(target=self._worker, daemon=True, name="TaskManager")
        self.worker_thread.start()
        
    def _worker(self):
        """Worker thread to process tasks from queue."""
        while self.is_running:
            try:
                task_func, callback = self.task_queue.get(timeout=0.1)
                try:
                    result = task_func()
                    if self.gui.winfo_exists():
                        self.gui.after(0, lambda: callback(result, None))
                except Exception as e:
                    logger.error(f"Task failed: {e}")
                    if self.gui.winfo_exists():
                        self.gui.after(0, lambda: callback(None, e))
                finally:
                    self.task_queue.task_done()
            except queue.Empty:
                continue
            except Exception as e:
                logger.error(f"Task worker error: {e}")
    
    def run_task(self, task_func, callback):
        """Run a task in background thread."""
        self.task_queue.put((task_func, callback))
    
    def is_busy(self):
        """Check if tasks are pending."""
        return self.task_queue.qsize() > 0
    
    def shutdown(self):
        """Shutdown the task manager."""
        self.is_running = False
        self.thread_pool.shutdown(wait=False)
        if self.worker_thread.is_alive():
            self.worker_thread.join(timeout=1.0)

# ---------------------------------------------------------------------------
# Visualization Manager
# ---------------------------------------------------------------------------

class VisualizationManager:
    """Manages 3D visualization and animations."""
    
    def __init__(self, gui):
        self.gui = gui
        self.animation = None
        self.animation_running = False
        self.block_bounds = None          # (xmin,xmax,ymin,ymax,zmin,zmax)
        self.block_artists = []            # store drawn block elements
        self.show_block = True              # toggle block visibility
        
        if MATPLOTLIB_AVAILABLE:
            self._setup_matplotlib()
        else:
            self.canvas_fallback = tk.Canvas(gui.viz_frame, bg='white', highlightthickness=0)
            self.canvas_fallback.pack(fill=tk.BOTH, expand=True)
            self._show_matplotlib_warning()
    
    def _setup_matplotlib(self):
        """Setup matplotlib visualization."""
        try:
            self.figure = plt.Figure(figsize=(8, 6), dpi=100)
            self.ax = self.figure.add_subplot(111, projection='3d')
            
            # Set initial view
            self.ax.set_xlabel('X (mm)')
            self.ax.set_ylabel('Y (mm)')
            self.ax.set_zlabel('Z (mm)')
            self.ax.set_title('Omni-Probe Measurement Route')
            self.ax.grid(True, alpha=0.3)
            
            # Create canvas
            self.canvas = FigureCanvasTkAgg(self.figure, self.gui.viz_frame)
            self.canvas_widget = self.canvas.get_tk_widget()
            self.canvas_widget.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
            
            # Add toolbar
            self.toolbar = NavigationToolbar2Tk(self.canvas, self.gui.viz_frame)
            self.toolbar.update()
            
            # Animation objects
            self.probe_dot = None
            self.route_line = None
            self.points_scatter = None
            
            logger.info("Matplotlib visualization setup complete")
            
        except Exception as e:
            logger.error(f"Matplotlib setup failed: {e}")
            self.canvas_fallback = tk.Canvas(self.gui.viz_frame, bg='white', highlightthickness=0)
            self.canvas_fallback.pack(fill=tk.BOTH, expand=True)
            self._show_matplotlib_warning()
    
    def _show_matplotlib_warning(self):
        """Show matplotlib warning message."""
        if hasattr(self, 'canvas_fallback'):
            self.canvas_fallback.delete("all")
            self.canvas_fallback.create_text(400, 200, 
                text="Matplotlib not available.\n\n"
                     "Please install for 3D visualization:\n"
                     "pip install matplotlib\n"
                     "pip install numpy\n\n"
                     "Then restart the application.",
                font=('Arial', 12), fill='gray', justify=tk.CENTER)
    
    def set_block(self, bounds):
        """Store block boundaries for drawing."""
        self.block_bounds = bounds

    def clear_block(self):
        """Remove block from memory and delete drawn artists."""
        self.block_bounds = None
        for artist in self.block_artists:
            try:
                artist.remove()
            except:
                pass
        self.block_artists.clear()

    def set_show_block(self, show):
        """Set whether block should be drawn."""
        self.show_block = show

    def _draw_block(self):
        """Draw a wireframe cube with a translucent face if block_bounds is set and show_block is True."""
        if not self.block_bounds or not MATPLOTLIB_AVAILABLE or not self.show_block:
            return
        xmin, xmax, ymin, ymax, zmin, zmax = self.block_bounds

        # Define the 8 corners of the cube
        corners = [
            (xmin, ymin, zmin), (xmax, ymin, zmin),
            (xmax, ymax, zmin), (xmin, ymax, zmin),
            (xmin, ymin, zmax), (xmax, ymin, zmax),
            (xmax, ymax, zmax), (xmin, ymax, zmax)
        ]

        # Define the 12 edges as pairs of corner indices
        edges = [
            (0,1), (1,2), (2,3), (3,0),  # bottom face
            (4,5), (5,6), (6,7), (7,4),  # top face
            (0,4), (1,5), (2,6), (3,7)   # vertical edges
        ]

        # Draw edges (white dashed lines)
        for start, end in edges:
            xs = [corners[start][0], corners[end][0]]
            ys = [corners[start][1], corners[end][1]]
            zs = [corners[start][2], corners[end][2]]
            line, = self.ax.plot(xs, ys, zs, color='white', linestyle='--', linewidth=2)
            self.block_artists.append(line)

        # Draw a translucent white face on the bottom to make it more visible
        bottom_face = [
            [corners[0], corners[1], corners[2], corners[3]]
        ]
        poly = Poly3DCollection(bottom_face, alpha=0.3, color='lightgray', label='Deleted Block')
        self.ax.add_collection3d(poly)
        self.block_artists.append(poly)

    def visualize_points(self, points):
        """Visualize measurement points."""
        if not MATPLOTLIB_AVAILABLE or not points:
            return
        
        self.clear_plot()
        
        # Extract coordinates
        xs = [float(p[0]) for p in points]
        ys = [float(p[1]) for p in points]
        zs = [float(p[2]) for p in points]
        
        # Plot points
        self.points_scatter = self.ax.scatter(xs, ys, zs, c='blue', marker='.', 
                                             s=20, alpha=0.6, label=f'Points ({len(points)})')
        
        # Set axis limits with padding
        if xs and ys and zs:
            x_min, x_max = min(xs), max(xs)
            y_min, y_max = min(ys), max(ys)
            z_min, z_max = min(zs), max(zs)
            
            padding = 10
            self.ax.set_xlim(x_min - padding, x_max + padding)
            self.ax.set_ylim(y_min - padding, y_max + padding)
            self.ax.set_zlim(z_min - padding, z_max + padding)
        
        self.ax.set_title(f'Measurement Points ({len(points)})')
        self.ax.legend()
        self._draw_block()  # draw block if present and show_block is True
        self.canvas.draw()
    
    def visualize_route(self, points, route_data, probe_type):
        """Visualize optimized route."""
        if not MATPLOTLIB_AVAILABLE or not route_data:
            return
        
        self.clear_plot()
        
        # Plot all points in background
        if points:
            xs = [float(p[0]) for p in points]
            ys = [float(p[1]) for p in points]
            zs = [float(p[2]) for p in points]
            self.ax.scatter(xs, ys, zs, c='lightgray', marker='.', 
                          s=10, alpha=0.2, label=f'All Points ({len(points)})')
        
        # Get route coordinates
        nodes = route_data['nodes']
        tour = route_data['tour']
        
        route_x = [nodes[i][0] for i in tour]
        route_y = [nodes[i][1] for i in tour]
        route_z = [nodes[i][2] for i in tour]
        
        # Add return to start for closed loop
        if route_data['closed_loop'] and len(route_x) > 1:
            route_x.append(route_x[0])
            route_y.append(route_y[0])
            route_z.append(route_z[0])
        
        # Plot route line
        self.route_line, = self.ax.plot(route_x, route_y, route_z, 'r-', 
                                       linewidth=2, label='Optimized Route')
        
        # Plot route points
        self.ax.scatter(route_x, route_y, route_z, c='red', marker='o', 
                       s=50, label='Measurement Stops')
        
        # Highlight start and end
        if route_x:
            self.ax.scatter([route_x[0]], [route_y[0]], [route_z[0]], 
                          c='green', marker='^', s=100, label='Start')
            
            if not route_data['closed_loop'] and len(route_x) > 1:
                self.ax.scatter([route_x[-1]], [route_y[-1]], [route_z[-1]], 
                              c='orange', marker='s', s=100, label='End')
        
        # For triple probe, show offset probes
        if probe_type == "triple" and 'probe_offsets' in route_data:
            self._visualize_triple_probe(route_data)
        
        # Set title and legend
        distance = route_data['total_distance']
        title = f'Omni-Probe Route: {distance:.2f} mm ({probe_type.title()} Probe)'
        self.ax.set_title(title)
        self.ax.legend(loc='upper left', fontsize=9)
        
        # Set view
        self.ax.view_init(elev=30, azim=45)
        self._draw_block()  # draw block if present and show_block is True
        self.canvas.draw()
    
    def _visualize_triple_probe(self, route_data):
        """Visualize triple probe configuration."""
        nodes = route_data['nodes']
        tour = route_data['tour']
        probe_offsets = route_data['probe_offsets']
        
        # Plot reference probes (first in each group)
        ref_x = [nodes[i][0] for i in tour]
        ref_y = [nodes[i][1] for i in tour]
        ref_z = [nodes[i][2] for i in tour]
        
        self.ax.scatter(ref_x, ref_y, ref_z, c='red', marker='o', 
                       s=80, label='Reference Probe (P1)')
        
        # Plot offset probes
        offset_colors = ['cyan', 'magenta']
        offset_labels = ['Offset Probe (P2)', 'Offset Probe (P3)']
        
        for i, idx in enumerate(tour):
            if i < len(probe_offsets):
                ref_point = nodes[idx]
                offsets = probe_offsets[i]
                
                for j, offset in enumerate(offsets):
                    if j < 2:  # Only two offset probes
                        offset_point = (
                            ref_point[0] + offset[0],
                            ref_point[1] + offset[1],
                            ref_point[2] + offset[2]
                        )
                        
                        self.ax.scatter([offset_point[0]], [offset_point[1]], [offset_point[2]], 
                                      c=offset_colors[j], marker='o', s=60, alpha=0.7,
                                      label=offset_labels[j] if i == 0 else "")
    
    def animate_route(self, route_data, probe_type):
        """Animate probe movement along route."""
        if not MATPLOTLIB_AVAILABLE or not route_data or self.animation_running:
            return
        
        self.stop_animation()
        
        nodes = route_data['nodes']
        tour = route_data['tour']
        
        if len(tour) < 2:
            return
        
        # Prepare animation data
        route_x = [nodes[i][0] for i in tour]
        route_y = [nodes[i][1] for i in tour]
        route_z = [nodes[i][2] for i in tour]
        
        # Add probe dot
        self.probe_dot, = self.ax.plot([route_x[0]], [route_y[0]], [route_z[0]], 
                                      'go', markersize=10, label='Probe')
        
        # Update legend
        handles, labels = self.ax.get_legend_handles_labels()
        by_label = dict(zip(labels, handles))
        self.ax.legend(by_label.values(), by_label.keys(), loc='upper left', fontsize=9)
        
        # Animation function
        def update(frame):
            idx = frame % len(route_x)
            self.probe_dot.set_data([route_x[idx]], [route_y[idx]])
            self.probe_dot.set_3d_properties([route_z[idx]])
            return self.probe_dot,
        
        # Create animation
        self.animation = FuncAnimation(
            self.figure, update, frames=len(route_x), 
            interval=200, blit=True, repeat=True
        )
        
        self.animation_running = True
        self.canvas.draw()
    
    def stop_animation(self):
        """Stop running animation."""
        if self.animation:
            self.animation.event_source.stop()
            self.animation = None
            self.animation_running = False
        
        if self.probe_dot:
            self.probe_dot.remove()
            self.probe_dot = None
    
    def clear_plot(self):
        """Clear the current plot."""
        if MATPLOTLIB_AVAILABLE:
            self.stop_animation()
            self.ax.clear()
            self.ax.set_xlabel('X (mm)')
            self.ax.set_ylabel('Y (mm)')
            self.ax.set_zlabel('Z (mm)')
            self.ax.set_title('Omni-Probe Measurement Route')
            self.ax.grid(True, alpha=0.3)
            self.ax.view_init(elev=30, azim=45)
            # Clear block artists and bounds
            self.clear_block()
    
    def redraw(self):
        """Redraw the canvas."""
        if MATPLOTLIB_AVAILABLE:
            self.canvas.draw()

# ---------------------------------------------------------------------------
# Export Manager
# ---------------------------------------------------------------------------

class ExportManager:
    """Manages CSV exports with robust error handling."""
    
    @staticmethod
    def export_route_to_csv(route_data, filename, probe_type, spacing_mm=0, spacing_axis=""):
        """Export route to CSV with comprehensive error handling."""
        try:
            # Create backup if file exists
            backup_file = None
            if os.path.exists(filename):
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                backup_file = f"{filename}.backup_{timestamp}"
                try:
                    import shutil
                    shutil.copy2(filename, backup_file)
                    logger.info(f"Created backup: {backup_file}")
                except Exception as e:
                    logger.warning(f"Failed to create backup: {e}")
            
            # Write CSV
            with open(filename, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f, delimiter=';')
                
                # Write header
                ExportManager._write_csv_header(writer, route_data, probe_type, spacing_mm, spacing_axis)
                
                # Write data
                ExportManager._write_route_data(writer, route_data, probe_type, spacing_mm, spacing_axis)
            
            logger.info(f"Route exported successfully to {filename}")
            return True, backup_file
            
        except Exception as e:
            logger.error(f"Export failed: {e}")
            # Clean up on error
            if 'backup_file' in locals() and backup_file and os.path.exists(backup_file):
                try:
                    os.remove(backup_file)
                except Exception as cleanup_error:
                    logger.warning(f"Failed to clean up backup: {cleanup_error}")
            raise
    
    @staticmethod
    def _write_csv_header(writer, route_data, probe_type, spacing_mm, spacing_axis):
        """Write comprehensive CSV header."""
        writer.writerow(["# ==========================================="])
        writer.writerow(["# FKFS Wind Tunnel - Omni-Probe Route"])
        writer.writerow(["# ==========================================="])
        writer.writerow(["# Generated: ", datetime.now().isoformat()])
        writer.writerow(["# Distance Metric: ", "Manhattan (grid-based)"])
        writer.writerow(["# Total Distance: ", f"{route_data['total_distance']:.2f} mm"])
        writer.writerow(["# Measurement Stops: ", len(route_data['tour'])])
        writer.writerow(["# Probe Type: ", "Triple" if probe_type == "triple" else "Single"])
        writer.writerow(["# Closed Loop: ", "Yes" if route_data.get('closed_loop', False) else "No"])
        
        if probe_type == "triple":
            writer.writerow(["# Triple Probe Configuration:"])
            writer.writerow(["# - Spacing: ", f"{spacing_mm} mm"])
            writer.writerow(["# - Axis: ", spacing_axis])
            writer.writerow(["# - Number of Groups: ", route_data.get('num_groups', 'N/A')])
            writer.writerow(["# - Measurement Efficiency: ", route_data.get('measurement_efficiency', 'N/A')])
            writer.writerow(["# - Note: ", "3 simultaneous measurements per stop"])
        
        writer.writerow(["# ==========================================="])
        writer.writerow([])
        writer.writerow(["StopIndex", "Probe", "X", "Y", "Z", "Note", "IsReference"])
    
    @staticmethod
    def _write_route_data(writer, route_data, probe_type, spacing_mm, spacing_axis):
        """Write route data to CSV."""
        stop_idx = 1
        
        for group in route_data['ordered_measurements']:
            for i, point in enumerate(group):
                if probe_type == "triple":
                    probe_num = f"P{i+1}"
                    is_ref = "YES" if i == 0 else "NO"
                    
                    if i == 0:
                        note = f"Triple-probe group {stop_idx} - Reference (P1)"
                    elif i == 1:
                        note = f"Triple-probe group {stop_idx} - Middle (P2, +{spacing_mm}mm)"
                    else:
                        note = f"Triple-probe group {stop_idx} - Far (P3, +{2*spacing_mm}mm)"
                else:
                    probe_num = "P1"
                    is_ref = "YES"
                    note = f"Single probe stop {stop_idx}"
                
                writer.writerow([
                    stop_idx,
                    probe_num,
                    f"{float(point[0]):.6f}",
                    f"{float(point[1]):.6f}",
                    f"{float(point[2]):.6f}",
                    note,
                    is_ref
                ])
            
            stop_idx += 1

# ---------------------------------------------------------------------------
# Main Application
# ---------------------------------------------------------------------------

class OmniProbePlanner(tk.Tk):
    """Main application window."""
    
    def __init__(self):
        super().__init__()
        
        self.title("FKFS Wind Tunnel - Omni-Probe Planner")
        self.geometry("1400x900")
        self.minsize(1200, 700)
        
        # Configure styles
        self._configure_styles()
        
        # Initialize components
        self.generator = PointGenerator()
        self.optimizer = EnhancedRouteOptimizer()
        self.task_manager = AsyncTaskManager(self)
        self.export_manager = ExportManager()
        
        # Application state
        self.points = []
        self.current_route = None
        self.csv_path = tk.StringVar()
        self.last_block_bounds = None   # for preview
        self.show_block_var = tk.BooleanVar(value=True)  # toggle block visibility
        
        # Build UI
        self._build_ui()
        
        # Bind window events
        self.protocol("WM_DELETE_WINDOW", self._on_closing)
        
        logger.info("Application initialized")
    
    def _configure_styles(self):
        """Configure ttk styles."""
        style = ttk.Style()
        available_themes = style.theme_names()
        
        for theme in ['clam', 'alt', 'default']:
            if theme in available_themes:
                style.theme_use(theme)
                break
        
        # Custom styles
        style.configure('Title.TLabel', font=('Segoe UI', 14, 'bold'))
        style.configure('Section.TLabelframe.Label', font=('Segoe UI', 10, 'bold'))
        style.configure('Compact.TButton', padding=4)
        style.configure('Compact.TEntry', padding=3)
        style.configure('Status.TLabel', font=('Segoe UI', 9))
    
    def _build_ui(self):
        """Build the complete UI."""
        # Main container
        main_container = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        main_container.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        
        # Left panel - Controls
        left_panel = ttk.Frame(main_container)
        main_container.add(left_panel, weight=1)
        
        # Right panel - Visualization
        right_panel = ttk.Frame(main_container)
        main_container.add(right_panel, weight=2)
        
        # Build panels
        self._build_left_panel(left_panel)
        self._build_right_panel(right_panel)
        
        # Status bar
        self._build_status_bar()
        
        # Instructions button
        ttk.Button(self, text="Instructions", command=self.show_instructions,
                  width=12).pack(side=tk.RIGHT, padx=10, pady=5)
    
    def _build_left_panel(self, parent):
        """Build control panel."""
        # Create scrollable frame
        canvas = tk.Canvas(parent, highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=scrollable_frame, anchor=tk.NW)
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # Title
        ttk.Label(scrollable_frame, text="Omni-Probe Planner", 
                 style='Title.TLabel').pack(pady=(0, 15), padx=10)
        
        # Step 1: Data Source
        self._build_data_source_section(scrollable_frame)
        
        # Step 2: Probe Configuration
        self._build_probe_config_section(scrollable_frame)
        
        # NEW: Edit Points section (with toggle)
        self._build_edit_section(scrollable_frame)
        
        # Step 3: Route Optimization
        self._build_optimization_section(scrollable_frame)
        
        # Step 4: Actions
        self._build_actions_section(scrollable_frame)
    
    def _build_data_source_section(self, parent):
        """Build data source section."""
        frame = ttk.LabelFrame(parent, text="1. Data Source", padding=15)
        frame.pack(fill=tk.X, padx=10, pady=5)
        
        # Source selection
        source_frame = ttk.Frame(frame)
        source_frame.pack(fill=tk.X, pady=(0, 10))
        
        self.source_var = tk.StringVar(value="csv")
        
        # CSV Option
        csv_radio = ttk.Radiobutton(source_frame, text="Load from CSV", 
                                   variable=self.source_var, value="csv",
                                   command=self._on_source_changed)
        csv_radio.grid(row=0, column=0, sticky=tk.W, padx=(0, 20))
        
        # Generate Option
        gen_radio = ttk.Radiobutton(source_frame, text="Generate Points", 
                                   variable=self.source_var, value="generate",
                                   command=self._on_source_changed)
        gen_radio.grid(row=0, column=1, sticky=tk.W)
        
        # CSV File Input (initially visible)
        csv_frame = ttk.Frame(frame)
        csv_frame.pack(fill=tk.X, pady=5)
        
        # File selection row
        file_row = ttk.Frame(csv_frame)
        file_row.pack(fill=tk.X, pady=(0, 10))
        
        ttk.Label(file_row, text="CSV File:").pack(side=tk.LEFT, padx=(0, 5))
        
        entry_frame = ttk.Frame(file_row)
        entry_frame.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        ttk.Entry(entry_frame, textvariable=self.csv_path).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        
        ttk.Button(entry_frame, text="Browse...", command=self._browse_csv,
                  width=10).pack(side=tk.LEFT)
        
        # CSV Settings
        settings_row = ttk.Frame(csv_frame)
        settings_row.pack(fill=tk.X, pady=(0, 10))
        
        ttk.Label(settings_row, text="Delimiter:").pack(side=tk.LEFT, padx=(0, 5))
        self.delim_var = tk.StringVar(value=";")
        ttk.Combobox(settings_row, textvariable=self.delim_var,
                    values=[",", ";", "\t", "|"], width=5).pack(side=tk.LEFT, padx=(0, 20))
        
        ttk.Label(settings_row, text="Units:").pack(side=tk.LEFT, padx=(0, 5))
        self.units_var = tk.StringVar(value="mm")
        ttk.Combobox(settings_row, textvariable=self.units_var,
                    values=["mm", "cm", "m"], width=5).pack(side=tk.LEFT)
        
        # Load button
        ttk.Button(csv_frame, text="Load CSV", command=self.load_csv,
                  width=15).pack()
        
        # Point Generation (initially hidden)
        gen_frame = ttk.Frame(frame)
        
        # Plane constraint
        plane_row = ttk.Frame(gen_frame)
        plane_row.pack(fill=tk.X, pady=(0, 10))
        
        ttk.Label(plane_row, text="Plane Constraint:").pack(side=tk.LEFT, padx=(0, 5))
        self.plane_axis_var = tk.StringVar(value="none")
        plane_combo = ttk.Combobox(plane_row, textvariable=self.plane_axis_var,
                                  values=["none", "X=const", "Y=const", "Z=const"],
                                  width=12, state="readonly")
        plane_combo.pack(side=tk.LEFT, padx=(0, 5))
        
        ttk.Label(plane_row, text="Value:").pack(side=tk.LEFT, padx=(0, 5))
        self.plane_value_var = tk.StringVar(value="0")
        ttk.Entry(plane_row, textvariable=self.plane_value_var, width=10).pack(side=tk.LEFT)
        
        # Axis configuration table
        table_frame = ttk.Frame(gen_frame)
        table_frame.pack(fill=tk.X, pady=(0, 10))
        
        # Headers
        headers = ["Axis", "Min", "Max", "Step", "Direction"]
        for col, text in enumerate(headers):
            ttk.Label(table_frame, text=text, font=('Segoe UI', 9, 'bold')).grid(
                row=0, column=col, padx=2, pady=2, sticky=tk.W
            )
        
        # Axis rows
        self.axis_vars = {}
        axes = ['x', 'y', 'z']
        
        for i, axis in enumerate(axes, 1):
            # Axis label
            ttk.Label(table_frame, text=axis.upper()).grid(row=i, column=0, padx=2, pady=2)
            
            # Min
            min_var = tk.StringVar(value="0")
            ttk.Entry(table_frame, textvariable=min_var, width=10).grid(row=i, column=1, padx=2, pady=2)
            
            # Max
            max_var = tk.StringVar(value="100")
            ttk.Entry(table_frame, textvariable=max_var, width=10).grid(row=i, column=2, padx=2, pady=2)
            
            # Step
            step_var = tk.StringVar(value="10")
            ttk.Entry(table_frame, textvariable=step_var, width=10).grid(row=i, column=3, padx=2, pady=2)
            
            # Direction
            dir_var = tk.StringVar(value="asc")
            ttk.Combobox(table_frame, textvariable=dir_var,
                        values=["asc", "desc"], width=8, state="readonly").grid(row=i, column=4, padx=2, pady=2)
            
            self.axis_vars[axis] = {
                'min': min_var,
                'max': max_var,
                'step': step_var,
                'dir': dir_var
            }
        
        # Priority
        priority_row = ttk.Frame(gen_frame)
        priority_row.pack(fill=tk.X, pady=(0, 10))
        
        ttk.Label(priority_row, text="Scan Priority:").pack(side=tk.LEFT, padx=(0, 5))
        self.priority_var = tk.StringVar(value="x>y>z")
        ttk.Combobox(priority_row, textvariable=self.priority_var,
                    values=["x>y>z", "y>z>x", "z>x>y", "x>z>y", "y>x>z", "z>y>x"],
                    width=10).pack(side=tk.LEFT)
        
        # Generate button
        ttk.Button(gen_frame, text="Generate Points", command=self.generate_points,
                  width=15).pack()
        
        # Store frames
        self.csv_frame = csv_frame
        self.gen_frame = gen_frame
        
        # Show CSV frame initially
        csv_frame.pack(fill=tk.X)
        gen_frame.pack_forget()
    
    def _build_probe_config_section(self, parent):
        """Build probe configuration section."""
        frame = ttk.LabelFrame(parent, text="2. Probe Configuration", padding=15)
        frame.pack(fill=tk.X, padx=10, pady=5)
        
        # Probe type
        type_row = ttk.Frame(frame)
        type_row.pack(fill=tk.X, pady=(0, 10))
        
        ttk.Label(type_row, text="Probe Type:").pack(side=tk.LEFT, padx=(0, 10))
        self.probe_type_var = tk.StringVar(value="Single Omni-Probe")
        self.probe_type_combo = ttk.Combobox(type_row, textvariable=self.probe_type_var,
                                           values=["Single Omni-Probe", "Triple Omni-Probe"],
                                           state="readonly", width=25)
        self.probe_type_combo.pack(side=tk.LEFT)
        self.probe_type_combo.bind('<<ComboboxSelected>>', self._on_probe_type_changed)
        
        # Triple probe parameters (initially hidden)
        triple_frame = ttk.Frame(frame)
        
        # Spacing axis
        axis_row = ttk.Frame(triple_frame)
        axis_row.pack(fill=tk.X, pady=5)
        
        ttk.Label(axis_row, text="Spacing Axis:").pack(side=tk.LEFT, padx=(0, 5))
        self.spacing_axis_var = tk.StringVar(value="y")
        ttk.Combobox(axis_row, textvariable=self.spacing_axis_var,
                    values=["x", "y", "z"], width=8, state="readonly").pack(side=tk.LEFT, padx=(0, 20))
        
        ttk.Label(axis_row, text="Spacing (mm):").pack(side=tk.LEFT, padx=(0, 5))
        self.spacing_var = tk.StringVar(value="50.0")
        ttk.Entry(axis_row, textvariable=self.spacing_var, width=10).pack(side=tk.LEFT)
        
        # Triple probe info
        info_label = ttk.Label(triple_frame, 
                              text="Note: 3 probes measure simultaneously. Reference probe (P1) is smallest coordinate.",
                              font=('Segoe UI', 9, 'italic'))
        info_label.pack(fill=tk.X, pady=(5, 0))
        
        self.triple_frame = triple_frame
        triple_frame.pack_forget()
    
    def _build_edit_section(self, parent):
        """Build a small section for editing points (delete block and toggle)."""
        frame = ttk.LabelFrame(parent, text="Edit Points", padding=15)
        frame.pack(fill=tk.X, padx=10, pady=5)

        # Delete block button
        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill=tk.X, pady=(0, 5))
        ttk.Button(btn_frame, text="Delete Block of Points…",
                   command=self.delete_block_dialog,
                   width=20).pack()

        # Toggle block visibility
        toggle_frame = ttk.Frame(frame)
        toggle_frame.pack(fill=tk.X)
        ttk.Checkbutton(toggle_frame, text="Show deleted block",
                        variable=self.show_block_var,
                        command=self.toggle_block_visibility).pack(anchor=tk.W)

    def toggle_block_visibility(self):
        """Toggle the visibility of the deleted block overlay."""
        self.viz_manager.set_show_block(self.show_block_var.get())
        if self.points:
            self.viz_manager.visualize_points(self.points)  # redraw with new visibility
        else:
            self.viz_manager.redraw()
    
    def _build_optimization_section(self, parent):
        """Build optimization section (Manhattan distance only)."""
        frame = ttk.LabelFrame(parent, text="3. Route Optimization", padding=15)
        frame.pack(fill=tk.X, padx=10, pady=5)
        
        # Distance metric info (Manhattan only)
        metric_frame = ttk.Frame(frame)
        metric_frame.pack(fill=tk.X, pady=(0, 10))
        
        ttk.Label(metric_frame, text="Distance Metric:").pack(side=tk.LEFT, padx=(0, 10))
        ttk.Label(metric_frame, text="Manhattan (grid-based)", 
                  font=('Segoe UI', 9, 'bold')).pack(side=tk.LEFT)
        
        # Start point
        start_frame = ttk.LabelFrame(frame, text="Start Point (optional)", padding=10)
        start_frame.pack(fill=tk.X, pady=(0, 10))
        
        coord_frame = ttk.Frame(start_frame)
        coord_frame.pack()
        
        ttk.Label(coord_frame, text="X:").pack(side=tk.LEFT, padx=(0, 2))
        self.start_x_var = tk.StringVar()
        ttk.Entry(coord_frame, textvariable=self.start_x_var, width=8).pack(side=tk.LEFT, padx=(0, 10))
        
        ttk.Label(coord_frame, text="Y:").pack(side=tk.LEFT, padx=(0, 2))
        self.start_y_var = tk.StringVar()
        ttk.Entry(coord_frame, textvariable=self.start_y_var, width=8).pack(side=tk.LEFT, padx=(0, 10))
        
        ttk.Label(coord_frame, text="Z:").pack(side=tk.LEFT, padx=(0, 2))
        self.start_z_var = tk.StringVar()
        ttk.Entry(coord_frame, textvariable=self.start_z_var, width=8).pack(side=tk.LEFT)
        
        # Options
        options_frame = ttk.Frame(frame)
        options_frame.pack(fill=tk.X, pady=(0, 10))
        
        self.closed_loop_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(options_frame, text="Closed Loop", 
                       variable=self.closed_loop_var).pack(side=tk.LEFT, padx=(0, 20))
        
        # Optimize button
        ttk.Button(frame, text="Optimize Route", command=self.optimize_route,
                  width=15).pack()
    
    def _build_actions_section(self, parent):
        """Build actions section."""
        frame = ttk.LabelFrame(parent, text="4. Actions", padding=15)
        frame.pack(fill=tk.X, padx=10, pady=5)
        
        # Action buttons in grid
        buttons = [
            ("Visualize Points", self.visualize_points),
            ("Animate Route", self.animate_route),
            ("Export Route", self.export_route),
            ("Clear Points", self.clear_points),
            ("Reset View", self.reset_view),
            ("Show Statistics", self.show_statistics),
        ]
        
        for i, (text, command) in enumerate(buttons):
            row = i // 3
            col = i % 3
            
            if col == 0:
                btn_frame = ttk.Frame(frame)
                btn_frame.grid(row=row, column=0, sticky=tk.W, padx=(0, 5), pady=2)
            elif col == 1:
                btn_frame = ttk.Frame(frame)
                btn_frame.grid(row=row, column=1, sticky=tk.W, padx=(0, 5), pady=2)
            else:
                btn_frame = ttk.Frame(frame)
                btn_frame.grid(row=row, column=2, sticky=tk.W, pady=2)
            
            ttk.Button(btn_frame, text=text, command=command, width=15).pack()
    
    def _build_right_panel(self, parent):
        """Build visualization panel."""
        # Title
        title_frame = ttk.Frame(parent)
        title_frame.pack(fill=tk.X, padx=10, pady=5)
        ttk.Label(title_frame, text="Visualization", 
                 style='Title.TLabel').pack()
        
        # Visualization container
        self.viz_frame = ttk.Frame(parent)
        self.viz_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        # Initialize visualization manager
        self.viz_manager = VisualizationManager(self)
        
        # Statistics display
        self._build_statistics_panel(parent)
    
    def _build_statistics_panel(self, parent):
        """Build statistics panel."""
        frame = ttk.LabelFrame(parent, text="Statistics", padding=10)
        frame.pack(fill=tk.X, padx=10, pady=5)
        
        text_frame = ttk.Frame(frame)
        text_frame.pack(fill=tk.BOTH, expand=True)
        
        self.stats_text = tk.Text(text_frame, height=8, width=50, 
                                 font=('Consolas', 9), wrap=tk.WORD)
        scrollbar = ttk.Scrollbar(text_frame, command=self.stats_text.yview)
        self.stats_text.configure(yscrollcommand=scrollbar.set)
        
        self.stats_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.stats_text.insert(tk.END, "Ready. Load or generate points to begin.")
        self.stats_text.config(state=tk.DISABLED)
    
    def _build_status_bar(self):
        """Build status bar."""
        self.status_frame = ttk.Frame(self, relief=tk.SUNKEN)
        self.status_frame.pack(fill=tk.X, side=tk.BOTTOM, padx=2, pady=2)
        
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(self.status_frame, textvariable=self.status_var, 
                 anchor=tk.W).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        
        self.point_counter = ttk.Label(self.status_frame, text="Points: 0")
        self.point_counter.pack(side=tk.RIGHT, padx=10)
        
        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(self.status_frame, 
                                           variable=self.progress_var,
                                           mode='determinate', length=150)
        self.progress_bar.pack(side=tk.RIGHT, padx=5, pady=2)
    
    def _on_source_changed(self):
        """Handle source selection change."""
        if self.source_var.get() == "csv":
            self.gen_frame.pack_forget()
            self.csv_frame.pack(fill=tk.X)
        else:
            self.csv_frame.pack_forget()
            self.gen_frame.pack(fill=tk.X)
    
    def _on_probe_type_changed(self, event=None):
        """Handle probe type change."""
        if self.probe_type_var.get() == "Triple Omni-Probe":
            self.triple_frame.pack(fill=tk.X, pady=5)
        else:
            self.triple_frame.pack_forget()
    
    def _browse_csv(self):
        """Browse for CSV file."""
        filename = filedialog.askopenfilename(
            title="Select CSV File",
            filetypes=[("CSV files", "*.csv"), ("Text files", "*.txt"), ("All files", "*.*")]
        )
        if filename:
            self.csv_path.set(filename)
            logger.info(f"Selected CSV file: {filename}")
    
    def _disable_buttons(self, disable: bool):
        """Disable or enable control buttons."""
        state = tk.DISABLED if disable else tk.NORMAL
        
        for widget in self.winfo_children():
            try:
                if isinstance(widget, ttk.Button):
                    widget.configure(state=state)
            except:
                pass
    
    def _update_progress(self, value: int, message: str = ""):
        """Update progress bar and status."""
        self.progress_var.set(value)
        if message:
            self.status_var.set(message)
        self.update_idletasks()
    
    def _update_statistics(self):
        """Update statistics display."""
        if not self.points:
            self.stats_text.config(state=tk.NORMAL)
            self.stats_text.delete(1.0, tk.END)
            self.stats_text.insert(tk.END, "No points loaded.")
            self.stats_text.config(state=tk.DISABLED)
            return
        
        xs = [float(p[0]) for p in self.points]
        ys = [float(p[1]) for p in self.points]
        zs = [float(p[2]) for p in self.points]
        
        stats = [
            f"POINT STATISTICS:",
            f"Total Points: {len(self.points):,}",
            f"X: {min(xs):.1f} to {max(xs):.1f} ({max(xs)-min(xs):.1f})",
            f"Y: {min(ys):.1f} to {max(ys):.1f} ({max(ys)-min(ys):.1f})",
            f"Z: {min(zs):.1f} to {max(zs):.1f} ({max(zs)-min(zs):.1f})"
        ]
        
        if self.current_route:
            stats.extend([
                "",
                "ROUTE STATISTICS:",
                f"Distance: {self.current_route['total_distance']:.2f} mm",
                f"Stops: {len(self.current_route['tour'])}",
                f"Probe Type: {self.probe_type_var.get()}",
                f"Closed Loop: {'Yes' if self.current_route.get('closed_loop', False) else 'No'}"
            ])
            
            if self.probe_type_var.get() == "Triple Omni-Probe":
                stats.append(f"Groups: {self.current_route.get('num_groups', 'N/A')}")
                stats.append(f"Efficiency: {self.current_route.get('measurement_efficiency', 'N/A')}")
        
        self.stats_text.config(state=tk.NORMAL)
        self.stats_text.delete(1.0, tk.END)
        self.stats_text.insert(tk.END, "\n".join(stats))
        self.stats_text.config(state=tk.DISABLED)
    
    # -----------------------------------------------------------------------
    # Delete Block of Points Feature
    # -----------------------------------------------------------------------
    def delete_block_dialog(self):
        """Open a modal dialog to enter block boundaries, preview, and delete points inside."""
        if not self.points:
            messagebox.showinfo("No Points", "There are no points to delete.")
            return

        dialog = tk.Toplevel(self)
        dialog.title("Delete Points in Block")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)

        main_frame = ttk.Frame(dialog, padding=15)
        main_frame.pack()

        # Create entry fields for min/max of each axis
        entries = {}
        axes = ['X', 'Y', 'Z']
        row = 0
        for axis in axes:
            ttk.Label(main_frame, text=f"{axis} min:").grid(row=row, column=0, sticky=tk.W, pady=2)
            min_var = tk.StringVar()
            entry_min = ttk.Entry(main_frame, textvariable=min_var, width=10)
            entry_min.grid(row=row, column=1, padx=5, pady=2)

            ttk.Label(main_frame, text=f"{axis} max:").grid(row=row, column=2, sticky=tk.W, pady=2)
            max_var = tk.StringVar()
            entry_max = ttk.Entry(main_frame, textvariable=max_var, width=10)
            entry_max.grid(row=row, column=3, padx=5, pady=2)

            entries[axis.lower()] = (min_var, max_var)
            row += 1

        # Button frame
        btn_frame = ttk.Frame(main_frame)
        btn_frame.grid(row=row, column=0, columnspan=4, pady=(10, 0))

        def get_values():
            """Parse and validate entries, return (xmin,xmax,ymin,ymax,zmin,zmax) or raise."""
            xmin = float(entries['x'][0].get().strip())
            xmax = float(entries['x'][1].get().strip())
            ymin = float(entries['y'][0].get().strip())
            ymax = float(entries['y'][1].get().strip())
            zmin = float(entries['z'][0].get().strip())
            zmax = float(entries['z'][1].get().strip())

            if xmin > xmax:
                raise ValueError("X_min cannot be greater than X_max")
            if ymin > ymax:
                raise ValueError("Y_min cannot be greater than Y_max")
            if zmin > zmax:
                raise ValueError("Z_min cannot be greater than Z_max")

            return xmin, xmax, ymin, ymax, zmin, zmax

        def preview():
            """Show block on the graph without deleting."""
            try:
                bounds = get_values()
            except ValueError as e:
                messagebox.showerror("Invalid Input", str(e), parent=dialog)
                return
            except Exception as e:
                messagebox.showerror("Error", f"Unexpected error: {e}", parent=dialog)
                return

            # Store block in viz manager and redraw
            self.viz_manager.set_block(bounds)
            # Ensure block visibility respects the toggle
            self.viz_manager.set_show_block(self.show_block_var.get())
            if self.points:
                self.viz_manager.visualize_points(self.points)  # redraw with block overlay

        def on_ok():
            try:
                bounds = get_values()
                self._apply_block_filter(*bounds, block_bounds=bounds)   # pass bounds
                dialog.destroy()
            except ValueError as e:
                messagebox.showerror("Invalid Input", str(e), parent=dialog)
            except Exception as e:
                messagebox.showerror("Error", f"Unexpected error: {e}", parent=dialog)

        def on_cancel():
            # Remove block from visualization
            self.viz_manager.clear_block()
            if self.points:
                self.viz_manager.visualize_points(self.points)  # redraw without block
            dialog.destroy()

        ttk.Button(btn_frame, text="Preview", command=preview, width=10).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="OK", command=on_ok, width=10).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Cancel", command=on_cancel, width=10).pack(side=tk.LEFT, padx=5)

        # Center the dialog
        dialog.update_idletasks()
        width = dialog.winfo_width()
        height = dialog.winfo_height()
        x = (dialog.winfo_screenwidth() // 2) - (width // 2)
        y = (dialog.winfo_screenheight() // 2) - (height // 2)
        dialog.geometry(f'+{x}+{y}')

    def _apply_block_filter(self, xmin, xmax, ymin, ymax, zmin, zmax, block_bounds=None):
        """
        Remove points inside the inclusive 3D block.
        If block_bounds is provided, they will be set in the visualisation manager
        after clearing and before redrawing.
        """
        original_count = len(self.points)
        new_points = [
            p for p in self.points
            if not (xmin <= float(p[0]) <= xmax and
                    ymin <= float(p[1]) <= ymax and
                    zmin <= float(p[2]) <= zmax)
        ]
        removed = original_count - len(new_points)

        if removed == 0:
            messagebox.showinfo("No Change", "No points were inside the specified block.")
            return

        self.points = new_points
        self.current_route = None

        self.point_counter.config(text=f"Points: {len(self.points):,}")
        self._update_statistics()
        self.status_var.set(f"Removed {removed} point(s) inside block.")

        # Clear plot and redraw with (optional) block
        self.viz_manager.clear_plot()
        if block_bounds is not None:
            self.viz_manager.set_block(block_bounds)
            self.viz_manager.set_show_block(self.show_block_var.get())
        if self.points:
            self.viz_manager.visualize_points(self.points)
        else:
            self.viz_manager.redraw()
            messagebox.showinfo("All Points Removed", "All points have been deleted.")

        logger.info(f"Deleted {removed} points inside block [{xmin},{xmax}]×[{ymin},{ymax}]×[{zmin},{zmax}]")
    
    def load_csv(self):
        """Load points from CSV."""
        if not self.csv_path.get():
            messagebox.showwarning("No File", "Please select a CSV file first.")
            return
        
        if self.task_manager.is_busy():
            messagebox.showwarning("Task Running", "Please wait for current task to complete.")
            return
        
        self._update_progress(0, "Loading CSV...")
        self._disable_buttons(True)
        
        def load_task():
            points = []
            prefer_comma = (self.delim_var.get() == ';')
            file_path = self.csv_path.get()
            
            try:
                with open(file_path, "r", newline="", encoding='utf-8-sig') as f:
                    sample = f.read(1024)
                    f.seek(0)
                    
                    # Detect delimiter
                    try:
                        import csv
                        dialect = csv.Sniffer().sniff(sample, delimiters=',;|\t')
                        delimiter = dialect.delimiter
                    except:
                        delimiter = self.delim_var.get()
                    
                    reader = csv.reader(f, delimiter=delimiter)
                    
                    # Skip header
                    try:
                        header = next(reader)
                    except StopIteration:
                        raise ValueError("Empty CSV file")
                    
                    # Check for ID column
                    has_id = any(h.strip().upper() == 'ID' for h in header[:4])
                    
                    # Read rows
                    for row in reader:
                        if len(row) < 3:
                            continue
                        
                        try:
                            if has_id and len(row) >= 4:
                                pid = row[0].strip()
                                x = parse_number_cell(row[1], prefer_comma=prefer_comma)
                                y = parse_number_cell(row[2], prefer_comma=prefer_comma)
                                z = parse_number_cell(row[3], prefer_comma=prefer_comma)
                            else:
                                pid = None
                                x = parse_number_cell(row[0], prefer_comma=prefer_comma)
                                y = parse_number_cell(row[1], prefer_comma=prefer_comma)
                                z = parse_number_cell(row[2], prefer_comma=prefer_comma)
                            
                            if x is not None and y is not None and z is not None:
                                points.append((x, y, z, pid))
                        
                        except Exception:
                            continue
                
                # Remove duplicates
                unique_points = []
                seen = set()
                for p in points:
                    key = (f"{float(p[0]):.6f}", f"{float(p[1]):.6f}", f"{float(p[2]):.6f}")
                    if key not in seen:
                        seen.add(key)
                        unique_points.append(p)
                
                logger.info(f"Loaded {len(unique_points)} unique points from CSV")
                return unique_points
                
            except Exception as e:
                logger.error(f"CSV load failed: {e}")
                raise
        
        def on_complete(result, error):
            self._disable_buttons(False)
            
            if error:
                self._update_progress(0, f"Error: {error}")
                messagebox.showerror("Load Error", f"Failed to load CSV:\n\n{str(error)}")
            else:
                self.points = result
                point_count = len(self.points)
                self.point_counter.config(text=f"Points: {point_count:,}")
                self._update_progress(100, f"Loaded {point_count:,} points")
                self._update_statistics()
                
                # Clear any previous block overlay
                self.viz_manager.clear_block()
                
                # Auto-visualize if reasonable number of points
                if point_count <= 2000:
                    self.viz_manager.visualize_points(self.points)
                
                messagebox.showinfo("Success", f"Loaded {point_count:,} points from CSV")
        
        self.task_manager.run_task(load_task, on_complete)
    
    def generate_points(self):
        """Generate new points."""
        try:
            # Validate inputs
            for axis in ['x', 'y', 'z']:
                vars = self.axis_vars[axis]
                for field in ['min', 'max', 'step']:
                    value = vars[field].get().strip()
                    if not value:
                        raise ValueError(f"{axis.upper()}-{field} is required")
                    try:
                        Decimal(value)
                    except InvalidOperation:
                        raise ValueError(f"{axis.upper()}-{field}: Invalid number")
                
                if Decimal(vars['step'].get()) == 0:
                    raise ValueError(f"{axis.upper()}-step: Step cannot be zero")
            
            # Parse values
            x_min = Decimal(self.axis_vars['x']['min'].get())
            x_max = Decimal(self.axis_vars['x']['max'].get())
            x_step = Decimal(self.axis_vars['x']['step'].get())
            x_dir = self.axis_vars['x']['dir'].get()
            
            y_min = Decimal(self.axis_vars['y']['min'].get())
            y_max = Decimal(self.axis_vars['y']['max'].get())
            y_step = Decimal(self.axis_vars['y']['step'].get())
            y_dir = self.axis_vars['y']['dir'].get()
            
            z_min = Decimal(self.axis_vars['z']['min'].get())
            z_max = Decimal(self.axis_vars['z']['max'].get())
            z_step = Decimal(self.axis_vars['z']['step'].get())
            z_dir = self.axis_vars['z']['dir'].get()
            
            # Validate min <= max
            if x_min > x_max:
                raise ValueError(f"X-axis minimum ({x_min}) cannot be greater than maximum ({x_max}).")
            if y_min > y_max:
                raise ValueError(f"Y-axis minimum ({y_min}) cannot be greater than maximum ({y_max}).")
            if z_min > z_max:
                raise ValueError(f"Z-axis minimum ({z_min}) cannot be greater than maximum ({z_max}).")
            
            priority = parse_priority(self.priority_var.get())
            
            # Parse plane constraint
            plane_axis = None
            plane_value = None
            plane_str = self.plane_axis_var.get()
            
            if plane_str != "none":
                axis_map = {"X=const": 'x', "Y=const": 'y', "Z=const": 'z'}
                plane_axis = axis_map.get(plane_str)
                try:
                    plane_value = Decimal(self.plane_value_var.get())
                except InvalidOperation:
                    raise ValueError("Plane value must be a valid number")
            
            # Estimate number of points
            try:
                if plane_axis == 'x':
                    x_count = 1
                    y_count = max(1, int((float(y_max) - float(y_min)) / float(y_step)) + 1)
                    z_count = max(1, int((float(z_max) - float(z_min)) / float(z_step)) + 1)
                elif plane_axis == 'y':
                    x_count = max(1, int((float(x_max) - float(x_min)) / float(x_step)) + 1)
                    y_count = 1
                    z_count = max(1, int((float(z_max) - float(z_min)) / float(z_step)) + 1)
                elif plane_axis == 'z':
                    x_count = max(1, int((float(x_max) - float(x_min)) / float(x_step)) + 1)
                    y_count = max(1, int((float(y_max) - float(y_min)) / float(y_step)) + 1)
                    z_count = 1
                else:
                    x_count = max(1, int((float(x_max) - float(x_min)) / float(x_step)) + 1)
                    y_count = max(1, int((float(y_max) - float(y_min)) / float(y_step)) + 1)
                    z_count = max(1, int((float(z_max) - float(z_min)) / float(z_step)) + 1)
                
                total_estimate = x_count * y_count * z_count
            except:
                total_estimate = 1000
            
            # Warn about large generation
            if total_estimate > 10000:
                if not messagebox.askyesno(
                    "Large Generation",
                    f"This will generate approximately {total_estimate:,} points.\n"
                    "This may take a while and use significant memory.\n\n"
                    "Continue?"
                ):
                    return
            
            self._update_progress(0, "Generating points...")
            self._disable_buttons(True)
            
            def generate_task():
                points_tuples = self.generator.generate_grid_points(
                    x_min, x_max, x_step, x_dir,
                    y_min, y_max, y_step, y_dir,
                    z_min, z_max, z_step, z_dir,
                    priority, plane_axis, plane_value
                )
                return [(x, y, z, None) for x, y, z in points_tuples]
            
            def on_complete(result, error):
                self._disable_buttons(False)
                
                if error:
                    self._update_progress(0, f"Error: {error}")
                    messagebox.showerror("Generation Error", str(error))
                else:
                    self.points = result
                    point_count = len(self.points)
                    self.point_counter.config(text=f"Points: {point_count:,}")
                    self._update_progress(100, f"Generated {point_count:,} points")
                    self._update_statistics()
                    
                    # Clear any previous block overlay
                    self.viz_manager.clear_block()
                    
                    # Auto-visualize if reasonable
                    if point_count <= 2000:
                        self.viz_manager.visualize_points(self.points)
                    
                    # Ask to save
                    if point_count > 0 and messagebox.askyesno("Save Points", 
                                         f"Generated {point_count:,} points.\nSave to CSV file?"):
                        self._save_generated_points()
            
            self.task_manager.run_task(generate_task, on_complete)
            
        except Exception as e:
            self._update_progress(0, f"Error: {e}")
            messagebox.showerror("Generation Error", str(e))
    
    def optimize_route(self):
        """Optimize measurement route."""
        if not self.points:
            messagebox.showwarning("No Points", "Please load or generate points first.")
            return
        
        if self.task_manager.is_busy():
            messagebox.showwarning("Task Running", "Please wait for current task to complete.")
            return
        
        # Prepare optimization parameters
        start_xyz = None
        if (self.start_x_var.get() and self.start_y_var.get() and self.start_z_var.get()):
            try:
                start_xyz = (
                    float(self.start_x_var.get()),
                    float(self.start_y_var.get()),
                    float(self.start_z_var.get())
                )
            except ValueError:
                start_xyz = None
        
        probe_type = "single" if self.probe_type_var.get() == "Single Omni-Probe" else "triple"
        closed_loop = self.closed_loop_var.get()
        
        self._update_progress(0, "Optimizing route...")
        self._disable_buttons(True)
        
        def optimization_task():
            if probe_type == "single":
                return self.optimizer.optimize_route_single(
                    points=self.points,
                    start_xyz=start_xyz,
                    closed_loop=closed_loop
                )
            else:
                return self.optimizer.optimize_route_triple(
                    points=self.points,
                    axis=self.spacing_axis_var.get().lower(),
                    spacing_mm=float(self.spacing_var.get()),
                    start_xyz=start_xyz,
                    closed_loop=closed_loop
                )
        
        def on_complete(result, error):
            self._disable_buttons(False)
            
            if error:
                self._update_progress(0, f"Optimization error: {error}")
                messagebox.showerror("Optimization Error", str(error))
            else:
                self.current_route = result
                self._update_progress(100, f"Route optimized. Distance: {self.current_route['total_distance']:.2f} mm")
                self._update_statistics()
                
                # Visualize route (block will be drawn if present and visible)
                self.viz_manager.visualize_route(self.points, self.current_route, probe_type)
                
                # Show success message with triple probe details if applicable
                if probe_type == "triple":
                    messagebox.showinfo(
                        "Optimization Complete",
                        f"Triple probe route optimized successfully!\n\n"
                        f"Total distance: {self.current_route['total_distance']:.2f} mm\n"
                        f"Measurement stops: {len(self.current_route['tour'])}\n"
                        f"Probe groups: {self.current_route.get('num_groups', 'N/A')}\n"
                        f"Measurement efficiency: {self.current_route.get('measurement_efficiency', 'N/A')}\n\n"
                        f"Note: Each stop measures 3 points simultaneously.\n"
                        f"P1 is reference (smallest {self.spacing_axis_var.get().lower()}-coordinate)."
                    )
                else:
                    messagebox.showinfo(
                        "Optimization Complete",
                        f"Route optimized successfully!\n"
                        f"Total distance: {self.current_route['total_distance']:.2f} mm\n"
                        f"Measurement stops: {len(self.current_route['tour'])}\n"
                        f"Probe type: Single"
                    )
        
        self.task_manager.run_task(optimization_task, on_complete)
    
    def visualize_points(self):
        """Visualize points."""
        if not self.points:
            messagebox.showinfo("No Points", "No points to visualize.")
            return
        
        if len(self.points) > 10000 and not messagebox.askyesno(
            "Large Visualization",
            f"Visualizing {len(self.points):,} points may be slow.\nShow simplified view?"
        ):
            return
        
        self.viz_manager.visualize_points(self.points)
    
    def animate_route(self):
        """Animate route."""
        if not self.current_route:
            messagebox.showwarning("No Route", "Please optimize a route first.")
            return
        
        probe_type = "single" if self.probe_type_var.get() == "Single Omni-Probe" else "triple"
        self.viz_manager.animate_route(self.current_route, probe_type)
    
    def export_route(self):
        """Export route to CSV."""
        if not self.current_route:
            messagebox.showwarning("No Route", "Please optimize a route first.")
            return
        
        default_filename = f"omniprobe_route_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        
        filename = filedialog.asksaveasfilename(
            title="Save Route CSV",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile=default_filename
        )
        
        if not filename:
            return
        
        try:
            self._update_progress(0, "Exporting route...")
            
            probe_type = "single" if self.probe_type_var.get() == "Single Omni-Probe" else "triple"
            spacing_mm = float(self.spacing_var.get()) if probe_type == "triple" else 0
            spacing_axis = self.spacing_axis_var.get() if probe_type == "triple" else ""
            
            success, backup_file = self.export_manager.export_route_to_csv(
                self.current_route, filename, probe_type, spacing_mm, spacing_axis
            )
            
            if success:
                self._update_progress(100, f"Route exported to {filename}")
                
                message = f"Route exported successfully!\n\nFile: {filename}"
                if backup_file:
                    message += f"\n\nBackup saved as:\n{backup_file}"
                
                messagebox.showinfo("Export Complete", message)
            
        except PermissionError as e:
            self._update_progress(0, "Export failed: Permission denied")
            messagebox.showerror("Export Error", f"Cannot write to file:\n{filename}\n\nError: {e}")
        except Exception as e:
            self._update_progress(0, f"Export error: {e}")
            messagebox.showerror("Export Error", f"Failed to export route:\n\n{str(e)[:200]}")
    
    def _save_generated_points(self):
        """Save generated points to CSV."""
        filename = filedialog.asksaveasfilename(
            title="Save Generated Points",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile="generated_points.csv"
        )
        
        if not filename:
            return
        
        try:
            with open(filename, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f, delimiter=self.delim_var.get())
                
                # Write header with plane info
                plane_info = ""
                if self.plane_axis_var.get() != "none":
                    plane_info = f", Plane: {self.plane_axis_var.get()}={self.plane_value_var.get()}"
                
                writer.writerow(["X", "Y", "Z", f"Units={self.units_var.get()}{plane_info}", 
                               "Generated", datetime.now().isoformat()])
                
                # Write points
                for x, y, z, _ in self.points:
                    writer.writerow([str(x), str(y), str(z), "", ""])
            
            self.csv_path.set(filename)
            messagebox.showinfo("Success", f"Points saved to:\n{filename}")
            
        except Exception as e:
            messagebox.showerror("Save Error", str(e))
    
    def clear_points(self):
        """Clear all loaded points."""
        if not self.points:
            return
        
        if messagebox.askyesno("Clear Points", f"Clear {len(self.points):,} points?"):
            self.points = []
            self.current_route = None
            self.point_counter.config(text="Points: 0")
            self._update_statistics()
            self.status_var.set("All points cleared.")
            
            # Clear block overlay
            self.viz_manager.clear_block()
            self.viz_manager.clear_plot()
            self.viz_manager.redraw()
            
            logger.info("Points cleared")
    
    def reset_view(self):
        """Reset visualization view."""
        self.viz_manager.clear_plot()
        if self.points:
            self.viz_manager.visualize_points(self.points)
        self.status_var.set("View reset")
    
    def show_statistics(self):
        """Show detailed statistics."""
        if not self.points:
            messagebox.showinfo("Statistics", "No points loaded.")
            return
        
        xs = [float(p[0]) for p in self.points]
        ys = [float(p[1]) for p in self.points]
        zs = [float(p[2]) for p in self.points]
        
        stats_text = f"""=== POINT STATISTICS ===
Total Points: {len(self.points):,}

X-Axis:
  Min: {min(xs):.2f} mm
  Max: {max(xs):.2f} mm
  Range: {max(xs)-min(xs):.2f} mm
  Mean: {sum(xs)/len(xs):.2f} mm
  Std Dev: {np.std(xs) if NUMPY_AVAILABLE else 'N/A':.2f} mm

Y-Axis:
  Min: {min(ys):.2f} mm
  Max: {max(ys):.2f} mm
  Range: {max(ys)-min(ys):.2f} mm
  Mean: {sum(ys)/len(ys):.2f} mm
  Std Dev: {np.std(ys) if NUMPY_AVAILABLE else 'N/A':.2f} mm

Z-Axis:
  Min: {min(zs):.2f} mm
  Max: {max(zs):.2f} mm
  Range: {max(zs)-min(zs):.2f} mm
  Mean: {sum(zs)/len(zs):.2f} mm
  Std Dev: {np.std(zs) if NUMPY_AVAILABLE else 'N/A':.2f} mm"""
        
        if self.current_route:
            stats_text += f"""

=== ROUTE STATISTICS ===
Total Distance: {self.current_route['total_distance']:.2f} mm
Measurement Stops: {len(self.current_route['tour'])}
Distance Metric: {self.current_route.get('distance_metric', 'manhattan')}
Closed Loop: {'Yes' if self.current_route['closed_loop'] else 'No'}
Probe Type: {self.probe_type_var.get()}"""
            
            if self.probe_type_var.get() == "Triple Omni-Probe":
                stats_text += f"""
Spacing: {self.spacing_var.get()} mm
Reference Axis: {self.spacing_axis_var.get()}
Number of Groups: {self.current_route.get('num_groups', 'N/A')}
Measurement Efficiency: {self.current_route.get('measurement_efficiency', 'N/A')}"""
        
        messagebox.showinfo("Detailed Statistics", stats_text)
    
    def show_instructions(self):
        """Show instructions dialog."""
        instructions = """FKFS Wind Tunnel - Omni-Probe Planner Instructions
=======================================================

1. DATA SOURCE
   ------------
   • CSV Upload: Load existing measurement points from CSV file.
     - Format: X,Y,Z or ID,X,Y,Z (optional ID column)
     - Supports EU/US number formats (comma or period decimal)
     - Select appropriate delimiter (comma, semicolon, tab, pipe)
   
   • Generate Points: Create new measurement grid.
     - Define Min, Max, and Step for X, Y, Z axes
     - Select scan priority (order of axis traversal)
     - Plane constraint: Generate points on single plane (X, Y, or Z constant)

2. PROBE CONFIGURATION
   --------------------
   • Single Omni-Probe: Single probe measurements
   • Triple Omni-Probe: Three probes with fixed spacing
     - Specify spacing axis (X, Y, or Z)
     - Set spacing distance
     - First probe (P1) acts as reference for route planning
     - P2 and P3 measure simultaneously with fixed offsets
     - Reference probe is smallest coordinate along spacing axis

3. EDIT POINTS
   ------------
   • Delete Block of Points: Remove all points inside a user‑defined 3D box.
     - Enter min and max for each axis.
     - Use Preview to see the block overlaid on the current points (white dashed box).
     - Click OK to permanently delete points inside the block.
     - The block remains visible after deletion.
   • Show deleted block: Toggle the visibility of the block overlay.

4. ROUTE OPTIMIZATION
   -------------------
   • Distance Metric: Manhattan (grid-based movement only)
   • Start Point: Optional starting coordinates
   • Closed Loop: Return to start point after last measurement
   • Optimization uses efficient nearest-neighbor + 2-opt algorithms

5. TRIPLE PROBE SPECIFICS
   -----------------------
   • 3 probes measure simultaneously at each stop
   • Only reference probe (P1) position is optimized in route
   • P2 and P3 positions are fixed offsets from P1
   • Points must be spaced appropriately along specified axis
   • Measurement efficiency shows how many points can be measured

6. VISUALIZATION
   --------------
   • Blue points: All measurement locations
   • Red route: Optimized measurement path
   • Green triangle: Start point
   • Orange square: End point (open loop only)
   • Cyan/Magenta dots: Offset probes (triple probe only)
   • White dashed box: Deleted block (if any and shown)
   • Animation: Show probe movement along route

7. EXPORT
   -------
   • Save optimized route to CSV file
   • Includes comprehensive header information
   • Creates backup of existing files
   • CSV includes all 3 probe positions for triple probe setup

8. KEY FEATURES
   -------------
   • Efficient handling of 2000+ points
   • Thread-safe background processing
   • Real-time progress updates
   • Detailed statistics display
   • Matplotlib 3D visualization (if available)
   • Triple probe: 3x faster measurements with simultaneous probing
   • Block deletion with preview and toggle

System Requirements:
   • Python 3.7+
   • Recommended: NumPy, Matplotlib
   • Install: pip install numpy matplotlib

Note: For large point sets (>10,000), visualization may be simplified
for performance. Use plane constraints for 2D measurements."""
        
        dialog = tk.Toplevel(self)
        dialog.title("Instructions")
        dialog.geometry("700x600")
        dialog.transient(self)
        dialog.grab_set()
        
        text_widget = scrolledtext.ScrolledText(dialog, wrap=tk.WORD, 
                                               font=('Consolas', 10),
                                               width=80, height=30)
        text_widget.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        text_widget.insert(tk.END, instructions)
        text_widget.config(state=tk.DISABLED)
        
        ttk.Button(dialog, text="Close", command=dialog.destroy).pack(pady=10)
    
    def cleanup(self):
        """Clean up resources."""
        logger.info("Cleaning up resources...")
        
        if hasattr(self, 'viz_manager'):
            self.viz_manager.stop_animation()
        
        if hasattr(self, 'task_manager'):
            self.task_manager.shutdown()
        
        logger.info("Cleanup complete")
    
    def _on_closing(self):
        """Handle application closing."""
        self.cleanup()
        
        if messagebox.askokcancel("Quit", "Do you want to quit?"):
            self.destroy()
            sys.exit(0)

# ---------------------------------------------------------------------------
# Application Entry Point
# ---------------------------------------------------------------------------

def main():
    """Main entry point."""
    try:
        logger.info("Starting Omni-Probe Planner...")
        
        # Check for optional dependencies
        deps = []
        if not NUMPY_AVAILABLE:
            deps.append("numpy")
        if not MATPLOTLIB_AVAILABLE:
            deps.append("matplotlib")
        
        if deps:
            logger.warning(f"Optional dependencies missing: {', '.join(deps)}")
            print(f"\nOptional dependencies missing: {', '.join(deps)}")
            print("Install with: pip install " + " ".join(deps))
            print("Visualization and advanced features may be limited.\n")
        
        app = OmniProbePlanner()
        app.mainloop()
        
    except Exception as e:
        logger.critical(f"Application failed: {e}", exc_info=True)
        messagebox.showerror("Fatal Error", 
                           f"Application failed to start:\n{str(e)}\n\n"
                           f"See logs for details.")
        sys.exit(1)

if __name__ == "__main__":
    main()