"""Unscored, live HTTP navigation check. Only the chosen public documentation page is fetched."""

import argparse
import json
import urllib.request
from pathlib import Path

from .clients import VENDOR, responses
from .meter import LUNA
from .sources import Text
from .subroute import metered_client

URLS = [
    "https://docs.python.org/3/library/fractions.html",
    "https://docs.python.org/3/library/random.html",
    "https://docs.python.org/3/library/statistics.html",
]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    question = "Which fractions.Fraction method returns the closest fraction with a bounded denominator?"
    with metered_client(VENDOR / "ledger.db", "pilot", "real-web-smoke", LUNA) as (
        base,
        calls,
    ):
        choice = responses(
            base,
            LUNA,
            question + "\n" + json.dumps(URLS),
            "Return only the exact URL to open.",
        ).strip(" `\n<>")
        if choice not in URLS:
            raise ValueError("Executor did not choose a listed first-party URL")
        with urllib.request.urlopen(choice, timeout=25) as res:
            raw = res.read(4_000_000)
            status = res.status
        html = Text()
        html.feed(raw.decode("utf-8"))
        page = " ".join(" ".join(html.parts).split())
        import re
        import hashlib

        passages = [
            page[max(0, m.start() - 90) : m.start() + 260]
            for m in re.finditer("denominator", page, re.I)
        ][:45]
        answer = responses(
            base,
            LUNA,
            question + "\n" + json.dumps(passages),
            "Return only the unqualified method name.",
        ).strip(" `\n")
        result = {
            "url": choice,
            "http_status": status,
            "body_sha256": hashlib.sha256(raw).hexdigest(),
            "answer": answer,
            "success": choice == URLS[0]
            and answer == "limit_denominator"
            and answer in page,
            "attempts": [c["tag"] for c in calls if "tag" in c],
            "scored": False,
        }
    a.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(result["success"], choice, answer)


if __name__ == "__main__":
    main()
