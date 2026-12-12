#!/usr/bin/env python3
"""Oldest name for tools/spy.py (later tools/snoop.py), kept so existing scripts keep working. Use: python tools/spy.py --help"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from spy import main  # noqa: E402

if __name__ == "__main__":
    main()
