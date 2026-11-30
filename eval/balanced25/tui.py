"""Capture a stock Windows Codex TUI replay from two disposable homes created by native.py."""
import argparse
import json
import os
from pathlib import Path
import queue
import re
import threading
import time

from native import Driver, SCENARIOS, cli_command, gateway, local_model


def capture(root, arm, name):
    from winpty import PtyProcess
    import pyte
    folder = root / (arm + "-" + name)
    work, home = folder / "workspace", folder / "home"
    gate = home / "hooks/spot_advisor/review_gate.py"
    control = folder / "transport.txt"
    control.write_text("fixture")
    with gateway(name) as fixture:
        driver = Driver(name, arm, gate, fixture, control, False)
        with local_model(driver) as model:
            config = home / "config.toml"
            original = config.read_text(encoding="utf-8")
            config.write_text(re.sub(r'base_url = "[^"]+"', f'base_url = "http://127.0.0.1:{model.server_port}/v1"',
                                     original), encoding="utf-8")
            env = {**os.environ, "CODEX_HOME": str(home), "CODEX_AUTH_FILE": str(home / "absent"),
                   "EXPERTS_API_KEY": "", "EXPERTS_BASE_URL": f"http://127.0.0.1:{fixture.server_port}/v1",
                   "CODEX_ADVISOR_MODEL": "gpt-6.2-astra", "NO_COLOR": "1", "TERM": "xterm-256color"}
            proc = PtyProcess.spawn([*cli_command(), "--no-alt-screen", "Verify the signed fixture."],
                                    cwd=str(work), env=env, dimensions=(65, 200))
            q = queue.Queue()
            def consume():
                try:
                    while proc.isalive():
                        q.put(proc.read(32768))
                except (EOFError, OSError):
                    pass
            threading.Thread(target=consume, daemon=True).start()
            screen = pyte.Screen(200, 65)
            stream = pyte.Stream(screen)
            snapshots, observed, terminal, warnings, blocks = [], set(), [], 0, 0
            deadline, done = time.monotonic() + 100, None
            try:
                while time.monotonic() < deadline:
                    try:
                        chunk = q.get(timeout=0.25)
                    except queue.Empty:
                        chunk = ""
                    if chunk:
                        terminal.append(chunk)
                        stream.feed(chunk)
                        if "\x1b[6n" in chunk:
                            proc.write("\x1b[1;1R")
                        lines = [line.strip() for line in screen.display if line.strip()]
                        warnings = max(warnings, sum("Hook" in line and ("QA incomplete" in line or "needs your" in line)
                                                     for line in lines))
                        blocks = max(blocks, sum("Blocked by hook" in line for line in lines))
                        for line in lines:
                            if "Spot Advisor" in line and line not in observed:
                                observed.add(line)
                                snapshots.append(line)
                    if (driver.index == len(driver.steps) and len(driver.received) == len(driver.steps)
                            and any("Checks finished." in line for line in screen.display)):
                        done = done or time.monotonic()
                        if time.monotonic() - done > 4:
                            break
                    if not proc.isalive():
                        break
                    if model.error:
                        break
            finally:
                proc.terminate(force=True)
                config.write_text(original, encoding="utf-8")
                (folder / "tui-stream.ansi").write_text("".join(terminal), encoding="utf-8")
                (folder / "tui-screen.txt").write_text("\n".join(screen.display), encoding="utf-8")
            return {"arm": arm, "case": name, "complete": bool(done), "hook_lines": snapshots,
                    "visible_warnings": warnings, "visible_denials": blocks, "operations": driver.trace, "error": model.error}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("--case", default="malformed-reply")
    args = p.parse_args()
    from concurrent.futures import ThreadPoolExecutor, as_completed
    rows = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = [pool.submit(capture, args.run.resolve(), arm, case)
                for case in (SCENARIOS if args.case == "all" else [args.case]) for arm in "AB"]
        for future in as_completed(runs):
            row = future.result()
            rows.append(row)
            print(row["arm"], row["case"], row["complete"], row["visible_warnings"], flush=True)
            (args.run / "tui.json").write_text(json.dumps(sorted(rows, key=lambda r: (r["case"], r["arm"])),
                                                         indent=2) + "\n", encoding="utf-8")
