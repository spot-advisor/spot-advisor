from pathlib import Path
import json
import re
import sys

sys.path.insert(0, str(Path.cwd()))
from eval.peer251.clients import VENDOR, responses
from eval.peer251.meter import Ledger, LUNA
from eval.peer251.subroute import metered_client

folder = VENDOR / 'preflight-luna-executor'
folder.mkdir(exist_ok=False)
with metered_client(VENDOR / 'ledger.db', 'pilot', folder.name, LUNA) as (base, audit):
    answer = responses(base, LUNA, 'What is len([])?', 'Give the answer and a short check.')
ledger = Ledger(VENDOR / 'ledger.db')
rows = {row['id']: row for row in ledger.rows()}
ledger.db.close()
selected = [rows[call['tag']] for call in audit if 'tag' in call]
assert selected and re.search(r'\b(?:0|zero)\b', answer, re.IGNORECASE)
for row in selected:
    receipt = json.loads(row['receipt'])
    assert row['paid'] is not None and (receipt['model'], receipt['effort'], receipt['status']) == (LUNA, 'max', 'completed')
(folder / 'preflight.json').write_text(json.dumps({'answer': answer, 'dispatches': [r['id'] for r in selected]}, indent=2), encoding='utf-8')
print('luna native receipts', len(selected))
