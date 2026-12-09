from pathlib import Path
import sys
from types import ModuleType

from eval_imports import import_eval_module


def test_eval_import_uses_its_run_and_restores_the_existing_cache(monkeypatch):
    eval_dir = Path(__file__).resolve().parents[1] / "eval"
    cached_run = ModuleType("run")
    monkeypatch.setitem(sys.modules, "run", cached_run)

    imported_run = import_eval_module("run", eval_dir)

    assert Path(imported_run.__file__).resolve() == (eval_dir / "run.py").resolve()
    assert imported_run is not cached_run
    assert sys.modules["run"] is cached_run
