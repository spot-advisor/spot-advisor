"""Load flat legacy eval modules without reusing another eval suite's `run`."""

from importlib import import_module
from pathlib import Path
import sys


_MISSING = object()


def import_eval_module(name: str, eval_dir: Path):
    """Import a legacy top-level eval module with its sibling ``run.py``."""
    eval_dir = Path(eval_dir).resolve()
    original_path = list(sys.path)
    original_run = sys.modules.pop("run", _MISSING)
    sys.path.insert(0, str(eval_dir))
    try:
        return import_module(name)
    finally:
        sys.path[:] = original_path
        if original_run is _MISSING:
            sys.modules.pop("run", None)
        else:
            sys.modules["run"] = original_run
