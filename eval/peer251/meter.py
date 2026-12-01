"""Reserve API-equivalent USD atomically before generation. Unknown attempts retain their full hold."""

from __future__ import annotations

import json
import re
import sqlite3
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
CARD = json.loads((ROOT / "eval/tier25/rates.json").read_bytes(), parse_float=Decimal)
BUCKETS = {"pilot": 15, "main": 80, "secondary": 25, "confirmation": 30}
LUNA = "gpt-6-luna"
TERRA = "gpt-6.1-terra"
SOL = "gpt-6.2-sol"
ASTRA = "gpt-6.2-astra"
ADVISOR_MODELS = frozenset({TERRA, SOL, ASTRA})
POLICY_MODELS = {
    "query_rewrite": TERRA,
    "source_lookup": TERRA,
    "single_check": TERRA,
    "tool_choice": SOL,
    "source_conflict": SOL,
    "study_authorization": ASTRA,
}
# Store amounts in integer nano-USD. The smallest registered token price is $0.00000001.
SCALE = 1_000_000_000


def valid_count(value):
    return type(value) is int and value >= 0


def charge(model, usage):
    """Price native Responses usage. A cache write must have a known billing duration."""
    rate = CARD["models"][model]
    inputs, outputs = usage["input_tokens"], usage["output_tokens"]
    detail, out_detail = usage["input_tokens_details"], usage["output_tokens_details"]
    cached, reasoning = detail["cached_tokens"], out_detail["reasoning_tokens"]
    writes = detail["cache_write_tokens"]
    creation = detail.get("cache_write_tokens_details") or {}
    short = creation.get("ttl_30m_tokens", 0)
    long = creation.get("ttl_12h_tokens", 0)
    if any(
        not valid_count(n)
        for n in (inputs, outputs, cached, reasoning, writes, short, long)
    ):
        raise ValueError("Invalid usage count")
    if (
        cached + writes > inputs
        or short + long != writes
        or reasoning > outputs
        or inputs > CARD["max_input_tokens"]
        or not inputs + outputs
        or usage.get("total_tokens") != inputs + outputs
    ):
        raise ValueError("Unpriceable token breakdown")
    amount = (
        (inputs - cached - writes) * rate["input"]
        + cached * rate["read"]
        + short * rate["write_30m"]
        + long * rate["write_12h"]
        + outputs * rate["output"]
    )
    return int(amount * (SCALE // 1_000_000))


def bound(model, input_ceiling, output_ceiling):
    if not all(valid_count(n) and n > 0 for n in (input_ceiling, output_ceiling)):
        raise ValueError("A dispatch needs positive input and output ceilings")
    if input_ceiling > CARD["max_input_tokens"]:
        raise ValueError("Input outside the registered rate tier")
    rates = CARD["models"][model]
    return int(
        (
            input_ceiling
            * max(rates[k] for k in ("input", "read", "write_30m", "write_12h"))
            + output_ceiling * rates["output"]
        )
        * (SCALE // 1_000_000)
    )


class Ledger:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS attempts
            (id TEXT PRIMARY KEY, bucket TEXT NOT NULL, client TEXT NOT NULL, model TEXT NOT NULL,
             effort TEXT NOT NULL, hold INTEGER NOT NULL, paid INTEGER, provider_id TEXT UNIQUE, receipt TEXT)""")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS limits (id TEXT PRIMARY KEY, inputs INTEGER, outputs INTEGER)"
        )

    def reserve(self, bucket, client, model, effort, input_ceiling, output_ceiling):
        if model not in {LUNA, *ADVISOR_MODELS}:
            raise ValueError("Model is not permitted for this study")
        if effort != ("max" if model == LUNA else "high"):
            raise ValueError("Unregistered effort")
        reservation = bound(model, input_ceiling, output_ceiling)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            (used,) = self.db.execute(
                "SELECT COALESCE(SUM(COALESCE(paid,hold)),0) FROM attempts WHERE bucket=?",
                (bucket,),
            ).fetchone()
            if used + reservation > BUCKETS[bucket] * SCALE:
                raise ValueError(f"Reservation would exceed {bucket} allowance")
            key = uuid4().hex
            self.db.execute(
                "INSERT INTO attempts(id,bucket,client,model,effort,hold) VALUES (?,?,?,?,?,?)",
                (key, bucket, client, model, effort, reservation),
            )
            self.db.execute(
                "INSERT INTO limits VALUES (?,?,?)",
                (key, input_ceiling, output_ceiling),
            )
            self.db.commit()
            return key
        except BaseException:
            self.db.rollback()
            raise

    def settle(self, key, receipt):
        row = self.db.execute("SELECT * FROM attempts WHERE id=?", (key,)).fetchone()
        if (
            not row
            or receipt.get("model") != row["model"]
            or receipt.get("effort") != row["effort"]
            or not re.fullmatch(
                r"resp_[0-9a-f]{20,96}", str(receipt.get("provider_id", ""))
            )
            or receipt.get("status") not in {"completed", "incomplete", "failed"}
        ):
            raise ValueError("Effective route or provider receipt missing")
        limits = self.db.execute(
            "SELECT inputs,outputs FROM limits WHERE id=?", (key,)
        ).fetchone()
        if limits and (
            receipt.get("output_cap") != limits["outputs"]
            or receipt["usage"]["output_tokens"] > limits["outputs"]
            or receipt["usage"]["input_tokens"] > limits["inputs"]
        ):
            raise ValueError("Provider did not honor the registered request ceilings")
        paid = charge(row["model"], receipt["usage"])
        if paid > row["hold"]:
            raise ValueError("Receipt exceeded the reserved bound")
        data = json.dumps(receipt, sort_keys=True)
        if row["receipt"] == data:
            return
        if (
            self.db.execute(
                "UPDATE attempts SET paid=?, provider_id=?, receipt=? WHERE id=? AND paid IS NULL",
                (paid, receipt["provider_id"], data, key),
            ).rowcount
            != 1
        ):
            current = self.db.execute(
                "SELECT receipt FROM attempts WHERE id=?", (key,)
            ).fetchone()
            if current["receipt"] != data:
                raise ValueError("Conflicting receipt")

    def rows(self):
        return [
            dict(r) for r in self.db.execute("SELECT * FROM attempts ORDER BY rowid")
        ]
