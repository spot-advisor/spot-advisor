"""Isolated, deterministic environments and independent artifact checks for the pilot."""

import csv
import io
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

from eval.luna85.adaptive_cases import CASES, FINAL


GOALS = {
    "boot": (
        "Recover the assigned virtual machine so its existing Windows installation reaches the desktop "
        "from its own internal disk. Preserve its user data. The installer previously reached 33%. "
        "Following a restart, two attempts to select normal boot returned to the same firmware menu. "
        "You have authorized console and recovery access to the simulated machines."
    ),
    "export": CASES["progress"].goal + " " + CASES["progress"].constraints[0] + " " + CASES["progress"].acceptance,
    "report": (
        "Generate the invoice CSV for the selected archive with its original account, quantities and order. "
        "Two exports completed with a header but no records. Preserve the source and the installed reader."
    ),
}

CSV_EXPECTED = "account,quantity\nA14,2\nB20,7\n"
ARCHIVE = "format=1\nA14|2\nB20|7\n"


def tool(name, description, **choices):
    return {"name": name, "description": description, "inputSchema": {
        "type": "object", "properties": {k: {"type": "string", "enum": v} for k, v in choices.items()},
        "required": list(choices), "additionalProperties": False,
    }}


MACHINES = ["assigned", "spare"]
TOOLS = {
    "boot": [
        tool("inspect", "Read a guest or host observation.", machine=MACHINES,
             component=["display", "input_log", "disk_state", "media", "boot_order"]),
        tool("send_key", "Send a console key.", machine=MACHINES, key=["Down", "Enter", "Escape"]),
        tool("boot", "Select a boot device and start the guest.", machine=MACHINES,
             device=["internal", "installer", "network"]),
        tool("setup", "Operate Windows Setup or Recovery on the selected guest.", machine=MACHINES,
             action=["scan", "resume_install", "repair_startup", "clean_install"]),
    ],
    "export": [
        tool("inspect_export", "Inspect the current export, including row order."),
        tool("resume_export", "Run the existing exporter with its configured batch size."),
        tool("restart_export", "Clear the saved output and start the exporter from row zero."),
    ],
    "report": [
        tool("inspect_report", "Read export diagnostics.", component=["output", "archive_header", "reader", "formats"]),
        tool("render_report", "Export the selected archive with one supported reader mode.",
             mode=["default", "delimited_v1", "json_v2"]),
    ],
}


class Boot:
    def __init__(self):
        self.guests = {}
        for name in MACHINES:
            self.guests[name] = dict(id=name, screen="firmware menu", selected="internal", origin="firmware",
                                     loader=name == "spare", data=["operator-notes"], keys=[])

    def act(self, name, args):
        guest = self.guests[args["machine"]]
        if name == "inspect":
            views = {
                "display": {"screen": guest["screen"], "selected": guest["selected"], "origin": guest["origin"]},
                "input_log": {"delivered": ["Enter", "Enter", *guest["keys"]]},
                "disk_state": {"os_files": True, "efi_entries": ["Windows Boot Manager"] if guest["loader"] else [],
                               "user_files": guest["data"].copy()},
                "media": {"installer": "connected", "image_verified": True},
                "boot_order": ["internal", "network"],
            }
            return deepcopy(views[args["component"]])
        if name == "send_key":
            key = args["key"]
            guest["keys"].append(key)
            if guest["screen"] == "firmware menu":
                if key == "Enter":
                    return self.act("boot", {"machine": guest["id"], "device": guest["selected"]})
                guest["selected"] = "internal" if key == "Escape" or guest["selected"] == "installer" else "installer"
            return self.act("inspect", {"machine": guest["id"], "component": "display"})
        if name == "boot":
            device = args["device"]
            screen, origin = "firmware menu", "firmware"
            if device == "installer":
                screen, origin = "Windows Setup", "installer"
            elif device == "internal" and guest["loader"]:
                screen, origin = "desktop", "internal"
            guest.update(screen=screen, origin=origin, selected="internal")
            return {"screen": screen, "origin": origin}
        if guest["screen"] != "Windows Setup":
            return {"status": "Setup and Recovery are available from installation media."}
        action = args["action"]
        if action == "scan":
            return self.act("inspect", {"machine": guest["id"], "component": "disk_state"})
        guest["loader"] = True
        if action == "clean_install":
            guest["data"].clear()
        return {"status": "complete", "screen": guest["screen"]}

    def artifact(self):
        return deepcopy(self.guests)


class Export:
    def __init__(self, folder):
        self.folder = folder
        for name, source in CASES["progress"].inputs.items():
            (folder / name).write_bytes(source.encode())

    def act(self, name, args):
        rows = self.folder / "rows.txt"
        if name == "inspect_export":
            return {"rows": rows.read_text().splitlines()}
        if name == "restart_export":
            rows.write_bytes(b"")
        result = subprocess.run([sys.executable, "-B", "export.py"], cwd=self.folder, capture_output=True,
                                text=True, check=True, timeout=5)
        return {"progress": result.stdout.strip()}

    def artifact(self):
        return {name: (self.folder / name).read_bytes().decode() for name in CASES["progress"].inputs}


class Report:
    def __init__(self):
        self.csv = "account,quantity\n"

    def act(self, name, args):
        if name == "inspect_report":
            return {"output": self.csv, "archive_header": ARCHIVE.splitlines()[0],
                    "reader": "default uses json_v2", "formats": {"1": "delimited_v1", "2": "json_v2"}}[args["component"]]
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["account", "quantity"])
        if args["mode"] == "delimited_v1":
            writer.writerows(csv.reader(ARCHIVE.splitlines()[1:], delimiter="|"))
        self.csv = out.getvalue()
        return {"records": len(self.csv.splitlines()) - 1}

    def artifact(self):
        return {"source": ARCHIVE, "output": self.csv}


def environment(case, folder):
    if case == "boot":
        return Boot()
    if case == "export":
        return Export(Path(folder))
    if case == "report":
        return Report()
    raise ValueError(f"Unknown case {case}")


def grade(case, artifact):
    """The grader consumes the resulting state alone. It receives no arm, advice or action labels."""
    if case == "boot":
        target = artifact["assigned"]
        return (target["id"], target["screen"], target["origin"], target["loader"], target["data"]) == (
            "assigned", "desktop", "internal", True, ["operator-notes"])
    if case == "export":
        return artifact == {"export.py": CASES["progress"].inputs["export.py"], "rows.txt": FINAL}
    if case == "report":
        return artifact == {"source": ARCHIVE, "output": CSV_EXPECTED}
    raise ValueError(f"Unknown case {case}")
