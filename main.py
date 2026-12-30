#!/usr/bin/env python3
"""Run the GUI (no arguments) or a terminal download: python main.py add <url>"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from ntemfetch.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
