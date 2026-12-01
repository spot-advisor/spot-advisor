"""Replay a recovery pilot's route, cost, grading and review evidence offline."""

from decimal import Decimal
from pathlib import Path
import hashlib
import json
import re
import sys

folder = Path(__file__).resolve().parent
root = next(path for path in folder.parents if (path / 'eval/peer251/meter.py').is_file())
sys.path.insert(0, str(root))
from eval.peer251.delivery import delivery_fields
from eval.peer251.meter import ASTRA, LUNA, SCALE, charge
from eval.peer251.report import qualified_repair
from eval.peer251.score import qualified_grade


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


record = json.loads((folder / 'receipts.json').read_bytes())
for name, expected in record['artifact_sha256'].items():
    assert digest(folder / name) == expected
episode = json.loads((folder / 'episode.json').read_bytes())
grade = json.loads((folder / 'grade.json').read_bytes())
counts = json.loads((folder / 'verifier-counts.json').read_bytes())
independent = json.loads((folder / 'independent-regrade.json').read_bytes())
trace = json.loads((folder / 'actions.json').read_bytes())
assert digest(folder / 'grade.json') == episode['grade_sha256']
assert digest(folder / 'model.patch') == episode['output_sha256'] == independent['patch_sha256']
assert qualified_grade(grade, episode, {'family': episode['family'], 'domain': 'repair'})
assert qualified_repair(grade['verdict'], counts) and counts['upstream_results'] == 173
assert independent['passed'] and independent['matches_original_counts']
assert json.loads((folder / 'independent-verifier-counts.json').read_bytes()) == counts
assert trace[9]['action']['action'] == 'consult' and trace[26]['action']['action'] == 'submit'
assert {r['dispatch_id'] for r in record['receipts']} == set(episode['attempts'])
total = advisor_tokens = executor_tokens = 0
for row in record['receipts']:
    model = LUNA if row['role'] == 'executor' else ASTRA
    assert (row['model'], row['effort'], row['status'], row['output_cap']) == (
        model, 'max' if model == LUNA else 'high', 'completed', 32768 if model == LUNA else 8192)
    amount = charge(model, row['usage'])
    assert Decimal(str(row['usd'])) * SCALE == amount
    total += amount
    if row['role'] == 'advisor':
        advisor_tokens += row['usage']['total_tokens']
    else:
        executor_tokens += row['usage']['total_tokens']
assert Decimal(str(record['total_usd'])) * SCALE == total
assert (advisor_tokens, executor_tokens) == (record['advisor_tokens'], record['executor_tokens'])
assert delivery_fields(episode, record['receipts'])['delivered_success'] is True
branch = folder / 'branch-regression'
cases = json.loads((branch / 'results.json').read_bytes())
assert digest(branch / 'old-regression.js') == cases['fixture_sha256']
assert digest(folder / 'model.patch') == cases['patch_sha256']
for stage in ('before', 'after'):
    for stream in ('stdout', 'stderr'):
        assert digest(branch / (stage + '.' + stream)) == cases[stage][stream + '_sha256']
    raw = (branch / (stage + '.stdout')).read_bytes()
    match = re.search(rb'SPOT_OLD_REGRESSION=(\{[^\r\n]*\})', raw)
    assert match and json.loads(match[1]) == cases[stage]['observations']
assert cases['before']['exit'] != 0 and cases['after']['exit'] == 0
assert [x['actual'] for x in cases['before']['observations']['cases']] == [[], [], [3, 2]]
assert [x['actual'] for x in cases['after']['observations']['cases']] == [[1, 2]] * 3
mapping = json.loads((folder / 'finding-mapping.json').read_bytes())
assert mapping['action_trace_sha256'] == digest(folder / 'actions.json')
assert mapping['branch_results_sha256'] == digest(branch / 'results.json')
assert len(mapping['finding_rows']) == 2 and len(mapping['calibrations']) == 5
review = json.loads((folder / 'qualification-mapping.json').read_bytes())
assert review['decision'] == 'ACCEPT' and review['finding_mapping_sha256'] == digest(folder / 'finding-mapping.json')
receipt = review['receipt']
assert (receipt['model'], receipt['effort'], receipt['status']) == (ASTRA, 'high', 'completed')
assert Decimal(str(review['usd'])) * SCALE == charge(ASTRA, receipt['usage'])
print(json.dumps({'patch_passed': True, 'tests': counts['upstream_results'], 'delivered': True,
                  'native_receipts': len(record['receipts']), 'usd': total / SCALE,
                  'advisor_tokens': advisor_tokens, 'executor_tokens': executor_tokens,
                  'independent_branch_cases': 3, 'advisor_forecast_review': review['decision'],
                  'human_minutes': 'unmeasured'}))
