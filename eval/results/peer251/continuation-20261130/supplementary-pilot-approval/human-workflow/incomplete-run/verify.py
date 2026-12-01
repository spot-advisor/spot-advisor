"""Replay the saved incomplete pilot without making a model request."""

from decimal import Decimal
from pathlib import Path
import hashlib
import json
import sys

folder = Path(__file__).resolve().parent
sys.path.insert(0, str(folder.parents[6]))
from eval.peer251.delivery import delivery_fields
from eval.peer251.meter import ASTRA, LUNA, SCALE, charge
from eval.peer251.report import qualified_repair

record = json.loads((folder / 'receipts.json').read_bytes())
for name, digest in record['artifact_sha256'].items():
    assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
episode = json.loads((folder / 'episode.json').read_bytes())
grade = json.loads((folder / 'grade.json').read_bytes())
counts = json.loads((folder / 'verifier-counts.json').read_bytes())
assert hashlib.sha256((folder / 'grade.json').read_bytes()).hexdigest() == episode['grade_sha256']
assert hashlib.sha256((folder / 'model.patch').read_bytes()).hexdigest() == episode['output_sha256']
assert qualified_repair(grade['verdict'], counts) and counts['upstream_results'] == 173
assert {row['dispatch_id'] for row in record['receipts']} == set(episode['attempts'])
total = 0
for row in record['receipts']:
    model = LUNA if row['role'] == 'executor' else ASTRA
    assert row['model'] == model and row['effort'] == ('max' if model == LUNA else 'high')
    amount = charge(model, row['usage'])
    assert Decimal(str(row['usd'])) * SCALE == amount
    total += amount
assert Decimal(str(record['total_usd'])) * SCALE == total
incomplete = [row for row in record['receipts'] if row['status'] == 'incomplete']
assert len(incomplete) == 1 and incomplete[0]['output_cap'] == incomplete[0]['usage']['output_tokens'] == 8192
outcome = delivery_fields({**episode, 'patch_passed': grade['success']}, record['receipts'])
assert outcome['patch_passed'] and outcome['terminal_status'] == 'incomplete'
assert outcome['submitted'] is False and outcome['delivered_success'] is False
print(json.dumps({'patch_tests': counts['upstream_results'], 'terminal': outcome['terminal_status'],
                  'submitted': outcome['submitted'], 'delivered_success': outcome['delivered_success'],
                  'native_receipts': len(record['receipts']), 'usd': total / SCALE}))
