import sys
import os
# Ensure the tracker package is importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tracker.cli import main
main()
