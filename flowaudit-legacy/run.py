"""Usage: python run.py INPUT_DIR OUTPUT_DIR"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flowaudit.audit import run  # noqa: E402

run(sys.argv[1], sys.argv[2])
