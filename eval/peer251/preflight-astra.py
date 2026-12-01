from pathlib import Path
import json, re, sys, time
sys.path.insert(0,str(Path.cwd()))
from eval.peer251.clients import VENDOR, consult
from eval.peer251.meter import ASTRA, Ledger, SCALE
from eval.peer251.subroute import metered_client

peer=sys.argv[1]
suffix="-"+sys.argv[2] if len(sys.argv)>2 else ""
folder=VENDOR/("preflight-astra-"+peer+suffix)
folder.mkdir(exist_ok=False)
workspace=folder/"workspace"
workspace.mkdir()
(workspace/"sample.py").write_text("def example(values):\n    return len(values)\n",encoding="utf-8")
if peer=="second-opinion":
    prompt=("Review the sample.py function against the goal of returning the number of values. "
            "Give numbered findings and a verdict. If nothing significant is wrong, say so. "
            "You are the sole reviewer; do not invoke another agent, CLI or skill.")
else:
    prompt=("The code is `def example(values): return len(values)`. "
            "What integer does example([]) return, and why?")
with metered_client(VENDOR/"ledger.db","pilot",folder.name,ASTRA) as (base,audit):
    advice=consult(peer,prompt,base,folder/"peer",ASTRA,workspace=workspace,deadline=time.monotonic()+100)
rows={r["id"]:r for r in Ledger(VENDOR/"ledger.db").rows()}
receipts=[]
for call in audit:
    if "tag" not in call:continue
    row=rows[call["tag"]]
    if not row["receipt"]:raise RuntimeError("Native receipt is unsettled")
    native=json.loads(row["receipt"])
    assert native["model"]==ASTRA and native["effort"]=="high" and native["status"]=="completed"
    receipts.append({"provider_id":native["provider_id"],"model":native["model"],"effort":native["effort"],
                     "tokens":native["usage"]["total_tokens"],"usd":row["paid"]/SCALE})
assert receipts and advice.strip()
if peer!="second-opinion" and not re.search(r"\b(?:0|zero)\b", advice, re.IGNORECASE):
    raise RuntimeError("The peer did not answer the supplied evidence question")
(folder/"preflight.json").write_text(json.dumps({"peer":peer,"receipts":receipts,"advice":advice},indent=2),encoding="utf-8")
print(peer,"native receipts",len(receipts),"USD",sum(r["usd"] for r in receipts))
