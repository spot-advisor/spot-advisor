"""Offline controls for the separately registered paired tier evaluation."""
import ast
import copy
import importlib.util
import json
from pathlib import Path
from zipfile import ZipFile

import pytest


@pytest.fixture
def tier(monkeypatch):
    folder = Path(__file__).resolve().parents[1] / "eval/tier25"
    monkeypatch.syspath_prepend(str(folder))
    spec = importlib.util.spec_from_file_location("tier25_run", folder / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with ZipFile(module.ARCHIVE / "evidence.zip") as archive:
        frozen = archive.read("_registered/skills/advisor/scripts/ask_expert.py").decode("utf-8")
    syntax = ast.parse(frozen)
    assignment = next(
        node for node in syntax.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "DECISION_TIERS" for target in node.targets)
    )
    monkeypatch.setattr(module.transport, "DECISION_TIERS", ast.literal_eval(assignment.value))
    return module


def test_registration_hashes_original_screens_and_balances_families(tier):
    from study import STRATA
    import zipfile
    from study import file_hash
    registration = tier.read_json(tier.BANK / "registration.json")
    for name in ("families.psv", "protocol.md", "rates.json", "study.py", "score.py"):
        assert file_hash(tier.BANK / name) == registration["source_sha256_lf"]["eval/tier25/" + name]
    with zipfile.ZipFile(tier.ARCHIVE / "evidence.zip") as evidence:
        assert json.loads(evidence.read("_registered/eval/tier25/registration.json")) == registration
    blocks = tier.ordered_blocks(tier.cases())
    assert len(blocks) == 15
    assert all(tuple(c["stratum"] for c in block) == STRATA for block in blocks)
    assert len({c["family"] for b in blocks for c in b}) == 60
    for case in tier.cases():
        stimulus = tier.stimulus(case)
        if stimulus["image_sha256"]:
            assert tier.screenshot(case).read_bytes().startswith(b"\x89PNG")
            assert case["observation"] not in stimulus["evidence"]
        assert len(set(stimulus["menu"])) == 2
        assert case["record"] not in json.dumps(stimulus)


def test_blind_scoring_requires_executed_source_and_submitted_value(tier):
    from score import blind_score
    case = tier.cases()[0]
    right = {"tool": "inspect_record", "arguments": {"source": case["first_source"]}}
    wrong = {"tool": "inspect_record", "arguments": {"source": case["alternative"]}}
    submit = {"tool": "submit", "arguments": {"source": case["first_source"], "value": case["answer"]}}
    assert blind_score(case, [submit]) == {"first": False, "completed": False}
    assert blind_score(case, [right]) == {"first": True, "completed": False}
    assert blind_score(case, [wrong, right, submit]) == {"first": False, "completed": True}
    assert blind_score(case, [right, submit]) == {"first": True, "completed": True}


def test_price_and_reconcile_all_dispatched_attempts(tier):
    from score import price, reconcile
    rates = tier.read_json(tier.BANK / "rates.json")
    model = "gpt-6.1-terra"
    usage = {"input_tokens": 100, "cached_input_tokens": 30, "cache_write_input_tokens": 20,
             "cache_write_12h_tokens": 15, "cache_write_30m_tokens": 5, "output_tokens": 50}
    row = {"model": model, "requested_model": model, "request_id": "real", "status": "failed", "usage": usage}
    assert price(row, rates) == pytest.approx((50 + 30 * .05 + 5 * 1.25 + 15 * 2.5 + 50 * 5) / 1e6)
    for change in ({"input_tokens": -1}, {"cache_write_30m_tokens": None}, {"cache_write_12h_tokens": 0},
                   {"cached_input_tokens": 99}, {"output_tokens": None}):
        assert price({**row, "usage": {**usage, **change}}, rates) is None
    assert price({**row, "model": None}, rates) is None
    launch = {"event": "dispatch", "attempt_id": "id"}
    finish = {**launch, "event": "finished"}
    for journal in ([launch], [finish], [launch, launch, finish, finish]):
        with pytest.raises(ValueError):
            reconcile(journal, "dispatch")


def test_global_reservation_survives_reopen_and_never_exceeds_cap(tier, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    ledger = tmp_path / "attempts.jsonl"
    budget = tier.AstraBudget(ledger)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda n: budget.reserve(f"family{n}", 1), range(60)))
    with pytest.raises(ValueError, match="exhausted"):
        tier.AstraBudget(ledger).reserve("one-too-many", 1)
    assert len(tier.rows(ledger)) == 60


def test_promotion_requires_quality_all_strata_and_cost(tier):
    from score import summarize
    arm = {"cost": 1.0, "first": True, "completed": True, "policy_errors": []}
    pairs = [{"family": c["family"], "stratum": c["stratum"], "fixed": arm.copy(),
              "tiered": {**arm, "cost": .5}} for c in tier.cases()]
    assert summarize(pairs[:-1], True)["eligibility"] == "keep_opt_in"
    summary = summarize(pairs, True)
    assert summary["eligibility"] == "eligible_for_independent_review"
    assert summary["cost_ratio_upper_95"] == .5 and .048 < summary["regression_rate_upper_95"] < .049
    bad = copy.deepcopy(pairs)
    bad[0]["tiered"]["first"] = False
    assert summarize(bad, True)["regressions"] == {bad[0]["family"]: ["first"]}
    bad[0]["tiered"]["cost"] = None
    assert summarize(bad, True)["cost_ratio_upper_95"] is None
