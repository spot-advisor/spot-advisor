"""Fast local regressions for issue #13 through the installed command adapter."""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval/balanced25"))
from qa_cases import CASES, negative_control, run_case


@pytest.mark.parametrize("case", CASES)
def test_candidate(tmp_path, case):
    assert run_case(tmp_path, case)["events"]


def test_rc3_negative_control(tmp_path):
    assert negative_control(tmp_path)["fixture_dispatches"] == 3
