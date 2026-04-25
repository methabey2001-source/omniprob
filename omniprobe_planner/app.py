#!/usr/bin/env python3
"""Main entry point – launches GUI or CLI."""
import sys
import argparse

def main():
    parser = argparse.ArgumentParser(description="FKFS Wind Tunnel Omni-Probe Planner")
    parser.add_argument('--config', '-c', help='JSON configuration file for CLI mode')
    parser.add_argument('--output', '-o', default='route_output.csv', help='Output CSV file (CLI mode)')
    parser.add_argument('--verbose', '-v', action='store_true', help='Verbose output')
    args = parser.parse_args()

    if args.config:
        # CLI mode
        from cli.cli_handler import process_configuration
        try:
            process_configuration(args.config, args.output, args.verbose)
        except Exception as e:
            print(f"Error: {e}")
            sys.exit(1)
    else:
        # GUI mode
        from PyQt5 import QtCore, QtWidgets
        # Force desktop OpenGL (avoid Angle/DirectX issues)
        QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_UseDesktopOpenGL)
        from gui.main_window import MainWindow
        app = QtWidgets.QApplication(sys.argv)
        window = MainWindow()
        window.show()
        sys.exit(app.exec_())

if __name__ == '__main__':
    main()