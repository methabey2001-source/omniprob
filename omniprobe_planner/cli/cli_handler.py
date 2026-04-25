"""Command‑line interface for batch processing."""
import sys
import json
import csv
from datetime import datetime
from typing import Dict, Any

from core.point_generator import generate_grid_points, load_points_from_csv
from core.route_optimizer import optimize_single_probe, optimize_triple_probe
from utils.logger import get_logger

logger = get_logger(__name__)


def process_configuration(config_file: str, output_file: str, verbose: bool = False):
    with open(config_file, 'r') as f:
        config = json.load(f)

    if 'axes' not in config or 'priority' not in config:
        raise ValueError("Config must contain 'axes' and 'priority'")

    if 'csv_file' in config:
        points = load_points_from_csv(config['csv_file'], config.get('delimiter', ';'))
    else:
        axes = config['axes']
        plane = config.get('plane', {})
        plane_axis = plane.get('axis')
        plane_value = plane.get('value')
        points = generate_grid_points(
            axes['x']['min'], axes['x']['max'], axes['x']['step'], axes['x'].get('dir', 'asc'),
            axes['y']['min'], axes['y']['max'], axes['y']['step'], axes['y'].get('dir', 'asc'),
            axes['z']['min'], axes['z']['max'], axes['z']['step'], axes['z'].get('dir', 'asc'),
            config['priority'].split('>'),
            plane_axis, plane_value
        )

    probe = config.get('probe', {'type': 'single'})
    opt = config.get('optimization', {})
    closed_loop = opt.get('closed_loop', False)
    start_xyz = tuple(opt.get('start', [])) if 'start' in opt else None

    if probe['type'] == 'single':
        route = optimize_single_probe(points, start_xyz, closed_loop)
    else:
        route = optimize_triple_probe(points, probe['spacing_axis'], probe['spacing_mm'],
                                      start_xyz, closed_loop)

    with open(output_file, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f, delimiter=';')
        writer.writerow(["# FKFS Wind Tunnel Omni-Probe Route (CLI)"])
        writer.writerow(["# Generated:", datetime.now().isoformat()])
        writer.writerow(["# Total Distance (mm):", f"{route.total_distance:.2f}"])
        writer.writerow(["# Stops:", len(route.tour)])
        writer.writerow(["# Probe Type:", route.probe_type])
        if route.probe_type == 'triple':
            writer.writerow(["# Spacing axis:", route.reference_axis])
            writer.writerow(["# Spacing (mm):", route.spacing_mm])
            writer.writerow(["# Groups:", route.num_groups])
            writer.writerow(["# Efficiency:", f"{route.measurement_efficiency:.1f}%"])
        writer.writerow([])
        writer.writerow(["StopIndex", "Probe", "X", "Y", "Z", "Note", "IsReference"])
        stop_idx = 1
        for group in route.ordered_measurements:
            for i, pt in enumerate(group):
                probe_num = f"P{i+1}" if route.probe_type == 'triple' else "P1"
                is_ref = "YES" if i == 0 else "NO"
                note = f"Stop {stop_idx}" + (f" - P{i+1}" if route.probe_type == 'triple' else "")
                writer.writerow([stop_idx, probe_num, f"{pt.x:.6f}", f"{pt.y:.6f}", f"{pt.z:.6f}", note, is_ref])
            stop_idx += 1

    if verbose:
        print(f"Route written to {output_file}")
        print(f"Total distance: {route.total_distance:.2f} mm, {len(route.tour)} stops")
    logger.info(f"CLI processing completed: {output_file}")