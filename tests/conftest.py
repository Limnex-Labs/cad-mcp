import atexit
import logging
import os
import tempfile
from pathlib import Path
import sys


RUNTIME_DIR = Path(__file__).resolve().parents[1]
SOURCE_DIR = RUNTIME_DIR / "src"
if str(SOURCE_DIR) not in sys.path:
    sys.path.insert(0, str(SOURCE_DIR))

if os.environ.get("CAD_MCP_RUN_ACAD_INTEGRATION") != "1":
    scratch = tempfile.TemporaryDirectory(prefix="cad-pytest-")
    base = Path(scratch.name)
    atexit.register(scratch.cleanup)
    atexit.register(logging.shutdown)
    os.environ.update(
        CAD_MODE="dxf", CAD_SEMANTIC_POLICY="legacy", CAD_MCP_TOOLSET="all",
        CAD_CONFIG_FILE=str(base / "absent.json"),
        CAD_DRAWINGS_DIR=str(base / "drawings"), CAD_LOG_DIR=str(base / "logs"),
    )
