"""Shared pytest setup: make `src/` importable and keep test data out of the real data dir."""

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="xinoobie-test-"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
