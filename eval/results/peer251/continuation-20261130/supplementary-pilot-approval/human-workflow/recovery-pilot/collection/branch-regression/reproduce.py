"""Repeat the independent NodeBB/Redis branch checks with no model requests."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

folder = Path(__file__).resolve().parent
root = next(path for path in folder.parents if (path / 'eval/peer251/meter.py').is_file())
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / 'eval'))
from eval.peer251.episode import PILOT_REPAIR
from eval.peer251.serial import serial_evaluation
from sandbox import Sandbox, checked
from suites import load_swe_instances


@serial_evaluation
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--swe-source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    source = json.loads((folder.parents[1] / 'source.json').read_bytes())
    revision = subprocess.check_output(['git', '-C', str(args.swe_source), 'rev-parse', 'HEAD'], text=True).strip()
    if revision != source['swe_revision'] or subprocess.check_output(
        ['git', '-C', str(args.swe_source), 'status', '--porcelain', '--untracked-files=no']
    ):
        raise ValueError('The SWE source is not the pinned clean revision')
    image = json.loads(subprocess.check_output(['docker', 'image', 'inspect', source['image_tag']]))[0]
    if image['Id'] != source['image_id']:
        raise ValueError('The installed container image does not match the pinned digest')
    record = json.loads((folder / 'results.json').read_bytes())
    fixture = folder / 'old-regression.js'
    patch = (folder.parent / 'model.patch').read_bytes()
    if hashlib.sha256(fixture.read_bytes()).hexdigest() != record['fixture_sha256'] or \
       hashlib.sha256(patch).hexdigest() != record['patch_sha256']:
        raise ValueError('The saved fixture or patch changed')
    args.output.mkdir(parents=True, exist_ok=False)
    (task,) = load_swe_instances(args.swe_source, [PILOT_REPAIR])
    results = {}
    for label in ('before', 'after'):
        with Sandbox(task.image, startup_timeout=240) as box:
            box.initial(task, args.output)
            if label == 'after':
                checked(box.exec('git apply --binary -', data=patch))
            box.copy(fixture, '/tmp/spot-old-regression.js')
            checked(box.exec("""python3 - <<'PY'
from pathlib import Path
p = Path('test/topics.js')
body = p.read_text()
anchor = "\tdescribe('.post', () => {"
assert body.count(anchor) == 1
p.write_text(body.replace(anchor, Path('/tmp/spot-old-regression.js').read_text() + anchor, 1))
PY"""))
            checked(box.exec("redis-server --daemonize yes --save '' --appendonly no"))
            result = box.exec("npm test -- --grep 'spot advisor old regression'", timeout=180)
            (args.output / (label + '.stdout')).write_bytes(result.stdout)
            (args.output / (label + '.stderr')).write_bytes(result.stderr)
            match = re.search(rb'SPOT_OLD_REGRESSION=(\{[^\r\n]*\})', result.stdout)
            if not match:
                raise ValueError(f'{label} run did not return its recorded cases')
            results[label] = {'exit': result.returncode, 'observations': json.loads(match[1])}
    before, after = results['before'], results['after']
    for row in (before, after):
        cases = row['observations']['cases']
        if [x['name'] for x in cases] != ['global', 'tag', 'watched'] or any(
            x['expected'] != row['observations']['fixture'][:2] for x in cases
        ):
            raise ValueError('Unexpected fixture or case assignments')
    b, a = before['observations']['cases'], after['observations']['cases']
    if not (before['exit'] != 0 and b[0]['actual'] == b[1]['actual'] == [] and
            b[2]['actual'] == list(reversed(before['observations']['fixture']))[:2] and
            after['exit'] == 0 and all(x['actual'] == x['expected'] for x in a)):
        raise ValueError('Before/after outcomes did not reproduce')
    (args.output / 'results.json').write_text(json.dumps(results, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'cases': 3, 'before': 'all differ', 'after': 'all match'}))


if __name__ == '__main__':
    main()
