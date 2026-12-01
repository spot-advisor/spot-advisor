"""Rebuild the routing manuscript from archived observations, without inference."""
import argparse
from collections import Counter
from decimal import Decimal
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.peer251 import quick_report
from eval.tier25 import audit as routing

PAPER = ROOT / "paper/manuscript251"
TIER = routing.DEFAULT
PEER = quick_report.DEFAULT
EPOCH = 1796083200
COMMAND = "python -B eval/build_manuscript251.py --output eval/runs/paper251"
TITLE = "When Cheaper Advice Changes the First Action: A Paired Study of Advisor Routing for Tool-Using Agents"
AUTHOR = "Stan Chen"
NAMES = {"spot": "Spot Advisor", "oracle": "Oracle", "pal": "PAL", "history": "Full history",
         "second-opinion": "Second Opinion (review counterpart)", "astra-only": "Astra alone"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes(), parse_float=Decimal)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def routing_results():
    checked = routing.audit(TIER)
    report = read(TIER / "report.json")
    pairs = report["pairs"]
    require(len(pairs) == checked["paired"] == report["paired"] and
            len({p["family"] for p in pairs}) == len(pairs), "Paired counts disagree")
    require(report["cost_ratio_upper_95"] is None and report["regressions"] == {"berth": ["first"]}
            and report["eligibility"] == "keep_opt_in" and len(pairs) + len(report["unstarted"]) == report["planned"],
            "The stopping disposition differs from the manuscript")
    data = {}
    for arm in ("fixed", "tiered"):
        counts = checked["totals"][arm]
        cost = sum(p[arm]["cost"].quantize(Decimal("0.000000001")) for p in pairs)
        require(cost == report["totals"][arm]["total_api_equivalent_usd"] and
                counts["first"] == report["totals"][arm]["first_correct"] and
                counts["verified"] == report["totals"][arm]["verified"], "Aggregate differs from paired replay")
        data[arm] = {**counts, "usd": str(cost), "per_verified": f"{cost / counts['verified']:.6f}"}
    return report, checked, data


def compile_pdf(folder, source):
    name = "pdflatex"
    flags = ["-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode", "main.tex"]
    env = {**os.environ, "SOURCE_DATE_EPOCH": str(EPOCH), "FORCE_SOURCE_DATE": "1", "TZ": "UTC"}
    if shutil.which(name):
        for _ in range(2):
            subprocess.run([name, *flags], cwd=folder, env=env, check=True, stdout=sys.stderr, timeout=120)
    else:
        image = os.environ.get("SPOT_PDFLATEX_IMAGE", "spot-advisor-eval-pdflatex:1")
        # Only our generated, two-file source archive enters the offline container.
        shell = ("tar xzf - && " + " && ".join(["pdflatex " + " ".join(flags) + " >&2"] * 2)
                 + " && cat main.pdf")
        run = subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", "--pull", "never",
                              "-e", "SOURCE_DATE_EPOCH=" + str(EPOCH), "-e", "FORCE_SOURCE_DATE=1",
                              "-e", "TZ=UTC", "-w", "/tmp/paper", image, "sh", "-ec", shell],
                             input=source, capture_output=True, timeout=180)
        if run.returncode:
            raise ValueError(run.stderr.decode(errors="replace")[-2600:])
        require(run.stdout.startswith(b"%PDF-"), "Compiler returned no PDF")
        (folder / "main.pdf").write_bytes(run.stdout)


def build(output):
    report, checked, arms = routing_results()
    peer = quick_report.readme_view(PEER)
    rows = peer["rows"]
    solo = next(r for r in quick_report.build(PEER)["rows"] if r["arm"] == "solo")
    require([r["arm"] for r in rows] == list(NAMES) and
            all(r["success"] and r["tests_passed"] == 12 for r in rows),
            "Repair outcomes differ from the manuscript")
    strata = Counter(p["stratum"] for p in report["pairs"])
    require(len(strata) == 4 and set(strata.values()) == {5}, "Stratum counts differ")
    fixed, tiered = arms["fixed"], arms["tiered"]
    reduction = 100 * (1 - Decimal(tiered["usd"]) / Decimal(fixed["usd"]))
    n = checked["paired"]
    abstract = (f"Routing a one-turn consultation to a cheaper model can change the tool call an executor makes. "
                f"We revisit a preregistered comparison of fixed and tiered advice on bounded source-selection tasks. "
                f"A zero-regression stopping rule ended collection after {n} of {report['planned']} matched families. "
                f"The first tool action retrieved the decisive source in {fixed['first']} fixed-route episodes and "
                f"{tiered['first']} tiered episodes. Each arm completed {fixed['verified']} tasks. "
                f"The tiered arm consumed {reduction:.2f}% fewer API-equivalent dollars on the observed pairs. "
                "In the discordant episode the executor named the right record but supplied a key the tool rejected. "
                "A separate upstream repair illustrates how rankings by total dollars and frontier tokens can differ. "
                "Early stopping limits inference about other tasks.")
    macros = {"PaperTitle": TITLE, "PaperAuthor": AUTHOR, "PaperAbstract": abstract.replace("%", r"\%"),
              "Pairs": n, "Receipts": checked["unique_provider_receipts"], "Unstarted": len(report["unstarted"]),
              "SoloCost": f"{solo['total_usd']:.7f}", "Reduction": f"{reduction:.2f}"}
    data = [rf"\newcommand{{\{key}}}{{{v}}}" for key, v in macros.items()]
    def table_macro(name, records):
        data.append(r"\newcommand{\%s}{%s}" % (name, (" " + r"\\" + "\n").join(" & ".join(r) for r in records)))
    table_macro("RoutingRows", [[label, f"{a['first']}/{n}", f"{a['verified']}/{n}",
                                 f"{Decimal(a['usd']):.7f}", a["per_verified"]]
                                for label, a in [("Fixed Astra", fixed), ("Tiered", tiered)]])
    table_macro("RepairRows", [[NAMES[r["arm"]], f"{r['total_usd']:.7f}", f"{r['frontier_tokens']:,}",
                                f"{r['tests_passed']}/12"] for r in rows])
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "main.tex").write_bytes((PAPER / "main.tex").read_bytes().replace(b"\r\n", b"\n"))
        (folder / "values.tex").write_bytes(("\n".join(data) + "\n").encode())
        tar = io.BytesIO()
        with tarfile.open(fileobj=tar, mode="w") as archive:
            for name in ("main.tex", "values.tex"):
                content = (folder / name).read_bytes()
                entry = tarfile.TarInfo(name)
                entry.size = len(content)
                archive.addfile(entry, io.BytesIO(content))
        source = gzip.compress(tar.getvalue(), mtime=0)
        compile_pdf(folder, source)
        shutil.copyfile(folder / "main.pdf", output / "paper.pdf")
    (output / "source.tar.gz").write_bytes(source)
    (output / "arxiv-metadata.txt").write_bytes(
        f"Title: {TITLE}\nAuthor: {AUTHOR}\nSuggested primary category: cs.AI\nSuggested cross-list: cs.SE\n\n{abstract}\n".encode())
    evidence = {
        "routing": [TIER / "evidence.zip", TIER / "report.json"],
        "repair": [PEER / "pilot.json", PEER.parent / "quick-evidence/fresh-container-regrade.json",
                   PEER.parent / "astra-only/native-receipts.json", PEER.parent / "astra-only/regrade.json"],
        "action_binding": [ROOT / "eval/results/spot25-action-binding-smoke/receipts.json"],
    }
    manifest = {"command": COMMAND, "title": TITLE, "model_calls": 0, "routing_pairs": n,
                "receipts": checked["unique_provider_receipts"], "repair_rows": len(rows),
                "routing_totals": arms, "routing_cost_upper_95": checked["cost_ratio_upper_95"],
                "claims": {"abstract_and_table_1": "routing", "table_2_and_sensitivity": "repair",
                           "engineering_followup": "action_binding"},
                "inputs": {k: {p.relative_to(ROOT).as_posix(): sha(p) for p in paths}
                           for k, paths in evidence.items()},
                "artifacts": {name: sha(output / name) for name in ("paper.pdf", "source.tar.gz", "arxiv-metadata.txt")}}
    (output / "manifest.json").write_bytes((json.dumps(manifest, indent=2) + "\n").encode())
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.output), indent=2))
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Paper build failed: {error}\n")
