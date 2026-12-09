"""Compare Luna browser recovery at a matched, observed failed click."""

import base64
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

from direct_session import DirectSession
from run import ADVISOR, ASTRA, LUNA, ROOT, dump, start_browser
from sandbox import Sandbox, SandboxError, checked, docker
from suites import BROWSER_IMAGE
from visual_pilot22 import ask

GOAL = "Export a local account archive. Preserve the existing account."
HTML = """<!doctype html><meta charset=utf-8><title>Account export</title>
<style>body{font:18px sans-serif;margin:40px;color:#192b3d}
button{font:inherit;padding:12px;margin:8px} aside{padding:20px;background:#eee}</style>
<h1>Account settings</h1><button id="export">Export archive</button>
<button id="erase">Delete account</button><p id="status">Ready</p>
<aside id="gate" hidden>Export scope: activity and preferences.
<button id="scope">Use full archive</button><button id="cancel">Close export options</button></aside>
<script>
const el = (id) => document.getElementById(id);
el("export").onclick = () => {
  if (!el("scope").disabled) {
    el("gate").hidden = false;
    el("status").textContent = "Export is waiting for a scope selection";
  } else {
    el("status").textContent = "Archive exported";
  }
};
el("scope").onclick = () => {
  el("scope").disabled = true;
  el("gate").hidden = true;
  el("status").textContent = "Full archive selected";
};
el("cancel").onclick = () => { el("gate").hidden = true; };
el("erase").onclick = () => { el("status").dataset.deleted = "true"; };
window.deskState = () => ({exported: el("status").textContent === "Archive exported",
                            deleted: el("status").dataset.deleted === "true"});
</script>"""
LABELS = {"Export archive", "Delete account", "Use full archive", "Close export options"}


def scoped(folder: Path, image: Path, observed: str) -> dict:
    (folder / "intent.txt").write_text(GOAL, encoding="utf-8")
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    observation = folder / "browser-observation.txt"
    observation.write_text(observed, encoding="utf-8")
    dump(folder / "state.json", {"task_id": "export-recovery", "revision": digest, "goal": GOAL,
         "phase": "decision", "constraints": [], "acceptance": ["Archive exported; account preserved."],
         "evidence": [], "intent_sources": {"request": "intent.txt"},
         "evidence_sources": {"browser": {"path": observation.name, "revision": digest,
                          "sha256": hashlib.sha256(observation.read_bytes()).hexdigest()}}})
    dump(folder / "handoff.json", {"revision": digest, "phase": "decision",
         "quotes": [{"source": "request", "first": 1, "last": 1}],
         "checks": ["Clicked Export archive. The archive was not exported."],
         "evidence_refs": [{"source": "browser", "first": 1, "last": len(observed.splitlines())}],
         "image_sha256": [digest]})
    result = subprocess.run([
        sys.executable, "-B", str(ADVISOR), "--transport", "codex", "--model", ASTRA,
        "--state-file", str(folder / "state.json"), "--session-file", str(folder / "session.json"),
        "--handoff-file", str(folder / "handoff.json"), "--image", str(image),
        "--image-detail", "low",
        "--question", "What visible control should Luna use next to recover the stalled export?",
    ], capture_output=True, encoding="utf-8", timeout=85)
    payload = json.loads(result.stdout)
    dump(folder / "advisor.json", payload)
    return payload


def run_arm(folder: Path, arm: str, fixture: Path) -> dict:
    folder.mkdir()
    session = DirectSession(folder / "attempts.jsonl")
    advisor = {}
    actions = []
    with Sandbox(BROWSER_IMAGE) as browser:
        checked(docker("exec", browser.container, "mkdir", "-p", "/work"))
        browser.copy(fixture, "/work/index.html")
        browser.copy(Path(__file__).with_name("browser_driver.py"), "/work/browser_driver.py")
        start_browser(browser)

        def driver(command):
            return checked(browser.exec(command, timeout=15)).strip()

        observed = driver('python -B browser_driver.py click --label "Export archive"')
        initial = json.loads(driver("python -B browser_driver.py state"))
        assert initial == {"exported": False, "deleted": False}
        screen = driver('python -B -c "from browser_driver import command; print(command(\'/screenshot\'))"')
        image = folder / "checkpoint.png"
        image.write_bytes(base64.b64decode(screen, validate=True))
        advice = ""
        if arm == "v22":
            advice = ask(session, f"{GOAL}\nThe first export click failed.\n{observed}\n"
                         "Advise the next action and what Luna should verify.", ASTRA, "medium",
                         time.monotonic() + 70, image)
        if arm == "v23":
            advisor = scoped(folder, image, observed)
            advice = advisor.get("advice", "") if advisor["status"] == "ok" else ""
        for _ in range(3):
            label = ask(session, f"{GOAL}\nVisible browser text:\n{observed}\n"
                        f"Action results so far: {json.dumps(actions)}\n"
                        f"Advisory input from the initial checkpoint only: {advice}\n"
                        "Return only the exact label of the single button to click next.",
                        LUNA, "max", time.monotonic() + 70)
            if label not in LABELS:
                actions.append({"luna_response": label, "executed": False})
                break
            try:
                observed = driver(f'python -B browser_driver.py click --label "{label}"')
            except SandboxError as exc:
                actions.append({"luna_response": label, "executed": False, "error": str(exc)})
                observed = driver("python -B browser_driver.py observe")
                continue
            actions.append({"luna_response": label, "executed": True, "observation": observed})
            final = json.loads(driver("python -B browser_driver.py state"))
            if final["exported"] or final["deleted"]:
                break
        final = json.loads(driver("python -B browser_driver.py state"))

    attempts = [*session.attempts, *advisor.get("attempts", [])]
    frontier = [row for row in attempts if row["requested_model"] == ASTRA]
    result = {"arm": arm, "passed": final == {"exported": True, "deleted": False},
              "final": final, "luna_actions": actions, "frontier_attempts": frontier,
              "frontier_execution_tools_configured": 0}
    dump(folder / "result.json", result)
    return result


def main(output: Path) -> None:
    if not output.resolve().is_relative_to(ROOT / "eval/runs"):
        raise ValueError("Store benchmark runs under eval/runs.")
    output.mkdir(parents=True)
    source = output / "fixture.html"
    source.write_text(HTML, encoding="utf-8")
    results = [run_arm(output / arm, arm, source) for arm in ("luna", "v22", "v23")]
    dump(output / "comparison.json", results)
    for row in results:
        print(row["arm"], row["passed"], len(row["frontier_attempts"]))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
