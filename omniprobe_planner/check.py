import sys
print("Python executable:", sys.executable)
print("Python version:", sys.version)
print("Module search paths:")
for p in sys.path:
    print(f"  {p}")

try:
    import PyQt5
    print("\n✓ PyQt5 is installed at:", PyQt5.__path__)
except ImportError as e:
    print(f"\n✗ PyQt5 not found: {e}")