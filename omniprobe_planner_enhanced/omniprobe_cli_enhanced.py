#!/usr/bin/env python3
"""
Enhanced Command Line Interface for Omni-Probe Planner
"""

import argparse
import sys
import os
import json
import csv
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation

# Add parent directory to path to import modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Setup logging
def setup_cli_logging():
    """Configure logging for CLI."""
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')
    os.makedirs(log_dir, exist_ok=True)
    
    log_file = os.path.join(log_dir, f'omniprobe_cli_{datetime.now().strftime("%Y%m%d")}.log')
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - CLI - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file, encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)

logger = setup_cli_logging()

try:
    from omniprobe_planner_enhanced import PointGenerator, EnhancedRouteOptimizer
    from omniprobe_planner_enhanced import parse_number_cell, parse_priority
    from omniprobe_planner_enhanced import NUMPY_AVAILABLE
except ImportError as e:
    logger.error(f"Could not import Omni-Probe modules: {e}")
    print("Error: Could not import required modules. Make sure omniprobe_planner_enhanced.py is in the same directory.")
    print(f"Import error: {e}")
    sys.exit(1)

class CLIProcessor:
    """Enhanced CLI processor with improved triple probe support."""
    
    def __init__(self):
        self.generator = PointGenerator()
        self.optimizer = EnhancedRouteOptimizer()
        logger.info("CLI Processor initialized")
    
    def validate_config(self, config):
        """Validate configuration file."""
        required_sections = ['axes', 'priority']
        for section in required_sections:
            if section not in config:
                raise ValueError(f"Missing required section: {section}")
        
        # Validate axes
        axes = config['axes']
        for axis in ['x', 'y', 'z']:
            if axis not in axes:
                raise ValueError(f"Missing axis configuration: {axis}")
            
            axis_config = axes[axis]
            for field in ['min', 'max', 'step']:
                if field not in axis_config:
                    raise ValueError(f"Missing {axis}.{field} in configuration")
                
                try:
                    Decimal(axis_config[field])
                except InvalidOperation:
                    raise ValueError(f"Invalid number for {axis}.{field}: {axis_config[field]}")
            
            # Check step size
            if Decimal(axis_config['step']) <= 0:
                raise ValueError(f"{axis}.step must be positive: {axis_config['step']}")
            
            # Validate min <= max
            min_val = Decimal(axis_config['min'])
            max_val = Decimal(axis_config['max'])
            if min_val > max_val:
                raise ValueError(
                    f"{axis}.min ({axis_config['min']}) cannot be greater than "
                    f"{axis}.max ({axis_config['max']}). Please check your values."
                )
        
        # Validate priority
        try:
            priority = parse_priority(config.get('priority', 'x>y>z'))
            if len(priority) != 3 or set(priority) != {'x', 'y', 'z'}:
                raise ValueError(f"Invalid priority: {config['priority']}")
        except Exception as e:
            raise ValueError(f"Priority parsing error: {e}")
        
        # Validate probe configuration if present
        probe = config.get('probe', {})
        if probe.get('type') == 'triple':
            spacing = probe.get('spacing', '50.0')
            spacing_axis = probe.get('spacing_axis', 'y')
            
            try:
                float(spacing)
            except ValueError:
                raise ValueError(f"Invalid spacing value: spacing={spacing}")
            
            if spacing_axis.lower() not in ['x', 'y', 'z']:
                raise ValueError(f"Invalid spacing axis: {spacing_axis}")
        
        logger.info("Configuration validation passed")
        return True
    
    def estimate_point_count(self, config):
        """Estimate number of points to be generated."""
        axes = config['axes']
        total = 1
        
        for axis in ['x', 'y', 'z']:
            axis_config = axes[axis]
            try:
                min_val = float(axis_config['min'])
                max_val = float(axis_config['max'])
                step = float(axis_config['step'])
                
                if step == 0:
                    return "Unknown (step is zero)"
                
                count = int((max_val - min_val) / step) + 1
                if count < 1:
                    count = 1
                total *= count
            except:
                return "Unknown"
        
        return total
    
    def process_configuration(self, config_file, output_file, verbose=False):
        """Process configuration file in batch mode with enhanced features."""
        logger.info(f"Processing configuration: {config_file}")
        
        try:
            # Load configuration
            with open(config_file, 'r') as f:
                config = json.load(f)
            
            # Validate configuration
            self.validate_config(config)
            
            # Extract parameters
            axes = config.get('axes', {})
            priority = parse_priority(config.get('priority', 'x>y>z'))
            
            # Estimate point count
            estimated_points = self.estimate_point_count(config)
            logger.info(f"Estimated points to generate: {estimated_points:,}")
            
            if verbose:
                print(f"Configuration loaded from: {config_file}")
                print(f"Estimated points: {estimated_points:,}")
                print(f"Priority order: {' > '.join(priority)}")
                print(f"Distance metric: Manhattan (grid-based)")
            
            # Generate points
            logger.info("Generating points...")
            if verbose:
                print("Generating points...")
            
            generate_start = datetime.now()
            
            if NUMPY_AVAILABLE:
                points = self.generator.generate_grid_points_numpy(
                    Decimal(axes['x']['min']), Decimal(axes['x']['max']), 
                    Decimal(axes['x']['step']), axes['x'].get('inc', True), axes['x'].get('dir', 'asc'),
                    Decimal(axes['y']['min']), Decimal(axes['y']['max']), 
                    Decimal(axes['y']['step']), axes['y'].get('inc', True), axes['y'].get('dir', 'asc'),
                    Decimal(axes['z']['min']), Decimal(axes['z']['max']), 
                    Decimal(axes['z']['step']), axes['z'].get('inc', True), axes['z'].get('dir', 'asc'),
                    priority
                )
            else:
                points = self.generator.generate_grid_points_python(
                    Decimal(axes['x']['min']), Decimal(axes['x']['max']), 
                    Decimal(axes['x']['step']), axes['x'].get('inc', True), axes['x'].get('dir', 'asc'),
                    Decimal(axes['y']['min']), Decimal(axes['y']['max']), 
                    Decimal(axes['y']['step']), axes['y'].get('inc', True), axes['y'].get('dir', 'asc'),
                    Decimal(axes['z']['min']), Decimal(axes['z']['max']), 
                    Decimal(axes['z']['step']), axes['z'].get('inc', True), axes['z'].get('dir', 'asc'),
                    priority
                )
            
            generate_time = (datetime.now() - generate_start).total_seconds()
            
            # Add None IDs
            points_with_ids = [(x, y, z, None) for x, y, z in points]
            
            actual_points = len(points_with_ids)
            logger.info(f"Generated {actual_points:,} points in {generate_time:.2f}s")
            
            if verbose:
                print(f"✓ Generated {actual_points:,} points in {generate_time:.2f}s")
            
            if actual_points == 0:
                raise ValueError("No points generated. Check your configuration parameters.")
            
            # Optimize route
            logger.info("Optimizing route...")
            if verbose:
                print("Optimizing route...")
            
            probe_type = config.get('probe', {}).get('type', 'single')
            optimization_config = config.get('optimization', {})
            
            optimize_start = datetime.now()
            
            if probe_type == 'single':
                route = self.optimizer.optimize_route_single(
                    points=points_with_ids,
                    closed_loop=optimization_config.get('closed_loop', False)
                )
            else:
                probe_config = config.get('probe', {})
                route = self.optimizer.optimize_route_triple(
                    points=points_with_ids,
                    axis=probe_config.get('spacing_axis', 'y').lower(),
                    spacing_mm=float(probe_config.get('spacing', '50.0')),
                    closed_loop=optimization_config.get('closed_loop', False)
                )
            
            optimize_time = (datetime.now() - optimize_start).total_seconds()
            
            logger.info(f"Route optimized in {optimize_time:.2f}s")
            if verbose:
                print(f"✓ Route optimized in {optimize_time:.2f}s")
            
            # Export to CSV
            logger.info(f"Exporting to: {output_file}")
            if verbose:
                print(f"Exporting to: {output_file}")
            
            export_start = datetime.now()
            
            with open(output_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f, delimiter=';')
                
                # Write enhanced header
                writer.writerow(["# ==========================================="])
                writer.writerow(["# FKFS Wind Tunnel - Omni-Probe Route (CLI)"])
                writer.writerow(["# ==========================================="])
                writer.writerow(["# Generated: ", datetime.now().isoformat()])
                writer.writerow(["# Configuration: ", config_file])
                writer.writerow(["# Total Points: ", f"{actual_points:,}"])
                writer.writerow(["# Distance Metric: ", "Manhattan (grid-based)"])
                writer.writerow(["# Total Distance: ", f"{route['total_distance']:.2f} mm"])
                writer.writerow(["# Measurement Stops: ", len(route['tour'])])
                writer.writerow(["# Probe Type: ", "Triple" if probe_type == "triple" else "Single"])
                writer.writerow(["# Closed Loop: ", "Yes" if route.get('closed_loop', False) else "No"])
                
                if probe_type == "triple":
                    probe_config = config.get('probe', {})
                    writer.writerow(["# Triple Probe Configuration:"])
                    writer.writerow(["# - Spacing: ", f"{probe_config.get('spacing', '50.0')} mm"])
                    writer.writerow(["# - Reference Axis: ", probe_config.get('spacing_axis', 'y')])
                    writer.writerow(["# - Number of Groups: ", route.get('num_groups', 'N/A')])
                    writer.writerow(["# - Measurement Efficiency: ", route.get('measurement_efficiency', 'N/A')])
                    writer.writerow(["# - Note: ", "3 simultaneous measurements per stop"])
                
                writer.writerow(["# Generation Time: ", f"{generate_time:.2f}s"])
                writer.writerow(["# Optimization Time: ", f"{optimize_time:.2f}s"])
                writer.writerow(["# ==========================================="])
                writer.writerow([])
                writer.writerow(["StopIndex", "Probe", "X", "Y", "Z", "Note", "IsReference"])
                
                # Write data
                stop_idx = 1
                for group in route['ordered_measurements']:
                    for i, point in enumerate(group):
                        if probe_type == "triple":
                            probe_num = f"P{i+1}"
                            is_ref = "YES" if i == 0 else "NO"
                            
                            if i == 0:
                                note = f"Triple-probe group {stop_idx} - Reference (P1)"
                            elif i == 1:
                                note = f"Triple-probe group {stop_idx} - Middle (P2, +{config.get('probe', {}).get('spacing', '50.0')}mm)"
                            else:
                                note = f"Triple-probe group {stop_idx} - Far (P3, +{2*float(config.get('probe', {}).get('spacing', '50.0'))}mm)"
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
            
            export_time = (datetime.now() - export_start).total_seconds()
            total_time = generate_time + optimize_time + export_time
            
            # Validate export
            file_size = os.path.getsize(output_file)
            
            logger.info(f"Export completed in {export_time:.2f}s, file size: {file_size:,} bytes")
            
            # Print summary
            print("\n" + "="*60)
            print("PROCESSING COMPLETE")
            print("="*60)
            print(f"Configuration:      {config_file}")
            print(f"Output File:        {output_file}")
            print(f"Points Generated:   {actual_points:,}")
            print(f"Route Distance:     {route['total_distance']:.2f} mm (Manhattan)")
            print(f"Measurement Stops:  {len(route['tour'])}")
            print(f"Probe Type:         {'Triple' if probe_type == 'triple' else 'Single'}")
            print(f"Closed Loop:        {'Yes' if route.get('closed_loop', False) else 'No'}")
            
            if probe_type == "triple":
                print(f"Probe Groups:       {route.get('num_groups', 'N/A')}")
                print(f"Measurement Eff.:   {route.get('measurement_efficiency', 'N/A')}")
                print(f"Spacing:            {config.get('probe', {}).get('spacing', '50.0')} mm")
                print(f"Spacing Axis:       {config.get('probe', {}).get('spacing_axis', 'y')}")
            
            print(f"File Size:          {file_size:,} bytes")
            print(f"Total Time:         {total_time:.2f}s")
            print("="*60)
            
            if probe_type == "triple":
                print("\nTRIPLE PROBE INFORMATION:")
                print("• 3 probes measure simultaneously at each stop")
                print("• Reference probe (P1) is smallest coordinate along spacing axis")
                print("• P2 and P3 are fixed offsets from P1")
                print("• Measurement efficiency shows how many points can be measured")
                print("• Verify clearance from vehicle position (typically Y=0 mm)")
                print("="*60)
            
            return True
            
        except Exception as e:
            logger.error(f"Processing failed: {e}", exc_info=True)
            raise
    
    def generate_sample_config(self, output_file='sample_config_enhanced.json'):
        """Generate a comprehensive sample configuration file."""
        sample_config = {
            "version": "2.0",
            "description": "Sample configuration for Enhanced Omni-Probe Planner CLI",
            "created": datetime.now().isoformat(),
            "axes": {
                "x": {
                    "min": "0",
                    "max": "500",
                    "step": "50",
                    "inc": True,
                    "dir": "asc",
                    "description": "X-axis (width) parameters"
                },
                "y": {
                    "min": "-200",
                    "max": "200",
                    "step": "50",
                    "inc": True,
                    "dir": "asc",
                    "description": "Y-axis (height) parameters - vehicle at Y=0"
                },
                "z": {
                    "min": "0",
                    "max": "300",
                    "step": "50",
                    "inc": True,
                    "dir": "asc",
                    "description": "Z-axis (depth) parameters"
                }
            },
            "priority": "x>y>z",
            "priority_description": "Order of point generation: x first, then y, then z",
            "probe": {
                "type": "triple",
                "type_description": "Options: 'single' or 'triple'",
                "spacing_axis": "y",
                "spacing_axis_description": "Axis along which probes are spaced (x, y, or z)",
                "spacing": "50.0",
                "spacing_description": "Distance between probes in mm"
            },
            "vehicle": {
                "y_position": "0.0",
                "description": "Y-coordinate of vehicle position for safety checks"
            },
            "optimization": {
                "distance_metric": "manhattan",
                "note": "Only Manhattan distance (grid-based) is used",
                "closed_loop": False,
                "closed_loop_description": "Whether to return to start point"
            },
            "notes": [
                "For FKFS wind tunnel: Vehicle is typically at Y=0 mm",
                "Leftmost probe (smallest coordinate) is used as reference (P1)",
                "For triple probe: 3 simultaneous measurements per stop",
                "Always verify clearance from vehicle position",
                "Adjust spacing based on actual probe setup"
            ]
        }
        
        try:
            with open(output_file, 'w') as f:
                json.dump(sample_config, f, indent=2, default=str)
            
            logger.info(f"Sample configuration saved to: {output_file}")
            return output_file
            
        except Exception as e:
            logger.error(f"Failed to generate sample config: {e}")
            raise

def main():
    parser = argparse.ArgumentParser(
        description="Enhanced Omni-Probe Planner CLI for batch processing",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s -c config.json -o route.csv
  %(prog)s -c config.json -o route.csv --verbose
  %(prog)s --generate-config
  %(prog)s --generate-config --output my_config.json

Triple Probe Information:
  • 3 probes measure simultaneously at each stop
  • Reference probe (P1) is smallest coordinate along spacing axis
  • P2 and P3 are fixed offsets from P1
  • Only Manhattan distance (grid-based) is used

Safety Notes:
  • For triple probe setups, leftmost probe is the reference (P1)
  • Vehicle position is typically at Y=0 mm in FKFS wind tunnel
  • Always verify clearance from vehicle position
        """
    )
    
    parser.add_argument(
        '--config', '-c',
        help='JSON configuration file (required unless --generate-config is used)'
    )
    parser.add_argument(
        '--output', '-o',
        default='route_output.csv',
        help='Output CSV file (default: route_output.csv)'
    )
    parser.add_argument(
        '--generate-config',
        action='store_true',
        help='Generate a sample configuration file'
    )
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Enable verbose output'
    )
    parser.add_argument(
        '--validate-only',
        action='store_true',
        help='Only validate configuration without processing'
    )
    
    args = parser.parse_args()
    
    # Check for required arguments
    if not args.generate_config and not args.config:
        parser.error("Either --config or --generate-config is required")
    
    processor = CLIProcessor()
    
    try:
        if args.generate_config:
            output_file = args.output if args.output != 'route_output.csv' else 'sample_config_enhanced.json'
            config_file = processor.generate_sample_config(output_file)
            
            print(f"\nSample configuration generated: {config_file}")
            print("\nNext steps:")
            print(f"1. Edit {config_file} with your parameters")
            print(f"2. Run: python {os.path.basename(__file__)} -c {config_file} -o my_route.csv")
            
            if args.verbose:
                print(f"\nConfiguration saved to: {config_file}")
            
            return
        
        # Validate configuration if requested
        if args.validate_only:
            with open(args.config, 'r') as f:
                config = json.load(f)
            
            processor.validate_config(config)
            estimated_points = processor.estimate_point_count(config)
            
            print("✓ Configuration is valid")
            print(f"Estimated points: {estimated_points:,}")
            print(f"Probe type: {config.get('probe', {}).get('type', 'single')}")
            print(f"Distance metric: Manhattan (grid-based)")
            return
        
        # Process configuration
        success = processor.process_configuration(args.config, args.output, args.verbose)
        
        if success:
            logger.info("Processing completed successfully")
            sys.exit(0)
        else:
            logger.error("Processing completed with errors")
            sys.exit(1)
            
    except FileNotFoundError as e:
        print(f"Error: File not found - {e}")
        logger.error(f"File not found: {e}")
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON in configuration file - {e}")
        logger.error(f"JSON decode error: {e}")
        sys.exit(1)
    except ValueError as e:
        print(f"Error: Invalid configuration - {e}")
        logger.error(f"Configuration error: {e}")
        sys.exit(1)
    except PermissionError as e:
        print(f"Error: Permission denied - {e}")
        logger.error(f"Permission error: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"Error: Unexpected error - {e}")
        logger.error(f"Unexpected error: {e}", exc_info=True)
        sys.exit(1)

if __name__ == "__main__":
    main()