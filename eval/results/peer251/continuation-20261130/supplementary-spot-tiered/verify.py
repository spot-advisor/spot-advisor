"""Replay one published pilot's artifact hashes, grader counts and native costs."""

from decimal import Decimal
from pathlib import Path
import hashlib
import json
import sys

folder = Path(__file__).resolve().parent
sys.path.insert(0, str(folder.parents[4]))
from eval.peer251.meter import LUNA, SOL, SCALE, charge
from eval.peer251.report import qualified_repair
from eval.peer251.score import qualified_grade

record = json.loads((folder / 'receipts.json').read_bytes())
for name, digest in record['artifact_sha256'].items():
    assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
episode = json.loads((folder / 'episode.json').read_bytes())
grade = json.loads((folder / 'grade.json').read_bytes())
counts = json.loads((folder / 'verifier-counts.json').read_bytes())
trace = json.loads((folder / 'actions.json').read_bytes())
assert hashlib.sha256((folder / 'grade.json').read_bytes()).hexdigest() == episode['grade_sha256']
assert hashlib.sha256((folder / 'model.patch').read_bytes()).hexdigest() == episode['output_sha256']
assert qualified_grade(grade, episode, {'family': episode['family'], 'domain': 'repair'})
assert qualified_repair(grade['verdict'], counts) and counts['upstream_results'] == 173
assert sum(row['action']['action'] == 'consult' for row in trace) == episode['opportunities'] == 1
assert {row['dispatch_id'] for row in record['receipts']} == set(episode['attempts'])
total = 0
for row in record['receipts']:
    model = LUNA if row['role'] == 'executor' else SOL
    assert (row['model'], row['effort'], row['status']) == (model, 'max' if model == LUNA else 'high', 'completed')
    amount = charge(model, row['usage'])
    assert Decimal(str(row['usd'])) * SCALE == amount
    total += amount
assert Decimal(str(record['total_usd'])) * SCALE == total
print(json.dumps({'success': episode['success'], 'tests': counts['upstream_results'],
                  'native_receipts': len(record['receipts']), 'usd': total / SCALE,
                  'human_minutes': 'unmeasured'}))
