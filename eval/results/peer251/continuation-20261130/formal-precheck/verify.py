"""Check public main-roster evidence without opening the sealed holdout."""

from collections import Counter
from pathlib import Path
import hashlib
import json

folder = Path(__file__).resolve().parent
root = next(path for path in folder.parents if (path / 'eval/peer251/meter.py').is_file())


def digest(data):
    return hashlib.sha256(data).hexdigest()


manifest = json.loads((folder / 'manifest.json').read_bytes())
for name, expected in manifest['artifacts'].items():
    assert digest((folder / name).read_bytes()) == expected
packet_raw = (folder / 'main-precheck-packet.json').read_bytes()
packet = json.loads(packet_raw)
assert digest(packet_raw) == manifest['packet_sha256']
assert packet['integrity_scope']['formal_collection_authorized'] is False
assert 'design' not in packet['collection']
roster = json.loads((folder / 'main-roster.json').read_bytes())
assert digest((folder / 'main-roster.json').read_bytes()) == packet['files'][packet['collection']['roster']]
assert len(roster) == len({r['id'] for r in roster}) == 144
families = {r['family'] for r in roster}
assert len(families) == 48 and {r['split'] for r in roster} == {'main'}
assert all({r['arm'] for r in roster if r['family'] == family} == {'solo', 'spot', 'oracle'} for family in families)
registration = json.loads((folder / 'registration.json').read_bytes())
main = json.loads((root / 'eval/results/peer251/main-assignment.json').read_bytes())
assert Counter(r['domain'] for r in main) == {'lookup': 24, 'repair': 24}
assert {r['family'] for r in main} == families
assert digest((root / 'eval/results/peer251/main-assignment.json').read_bytes()) == registration['splits']['main']
check = json.loads((folder / 'main-precheck.json').read_bytes())
assert check['confirmation_commitment_sha256'] == registration['splits']['confirmation']
assert check['confirmation_contents_opened'] is False and check['confirmation_uniqueness'] == 'unverified until main seal'
for name, expected in registration['files'].items():
    assert digest((root / name).read_bytes().replace(b'\r\n', b'\n')) == expected
config = json.loads((folder / 'model-config.json').read_bytes())
assert (config['executor'], config['executor_effort'], config['executor_output_ceiling']) == ('gpt-6-luna', 'max', 32768)
assert (config['fixed_advisor'], config['advisor_effort']) == ('gpt-6.2-astra', 'high')
assert {r['arm'] for r in config['peer_calibrations']} == {'spot', 'oracle', 'pal', 'history', 'second-opinion'}
for row in config['peer_calibrations']:
    assert row['tests'] == 12 and {r['model'] for r in row['native']} == {'gpt-6-luna', 'gpt-6.2-astra'}
    assert all(r['effort'] == ('max' if r['model'] == 'gpt-6-luna' else 'high') for r in row['native'])
plan_review = json.loads((folder.parent / 'formal-plan-review.json').read_bytes())
integrity_review = json.loads((folder.parent / 'formal-integrity-review.json').read_bytes())
assert plan_review['decision'] == 'NEEDS_EVIDENCE' and integrity_review['decision'] == 'REWORK'
assert integrity_review['main_precheck_packet_sha256'] == manifest['packet_sha256']
print(json.dumps({'main_families': len(families), 'main_cells': len(roster),
                  'confirmation_design': 'unverified', 'formal_collection_authorized': False}))
