"""Double-click to open Mission Control (or use the Desktop shortcut)."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mission_control.app import main

main()
