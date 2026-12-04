"""Archive recovery preserves evidence, ownership and current review edits."""
from copy import deepcopy
import json
from pathlib import Path
import shutil

import pytest

from studio_captures import _digest
from studio_recovery import recover
from test_graphmine_captures import graphmine, mine, by_stage, PLAN  # noqa: F401


@pytest.fixture
def archived(mine, tmp_path):
    app, key = mine
    destination = Path(app.dataset(key)['path'])
    archive = tmp_path / 'archive' / key
    shutil.copytree(destination, archive)
    rows = [json.loads(line) for line in (archive / 'sft-index.jsonl').read_text().splitlines()]
    shared = deepcopy(rows[0])
    for item in rows:
        item['id'] = 'old-' + item['id']
        item['group'] = 'old-question'
        cap = item['capture']
        cap.update(session_id='old-session', turn_id='old-question', asked_at='2026-01-01')
        for key in ('review_output', 'legacy_capture', 'turn_index', 'display_names', 'plan', 'turn_recovery'):
            cap.pop(key, None)
        if cap['stage'] == 'plan':
            item['schema'] = 'AnalyticsPlan'
            path = archive / item['file']
            lines = path.read_text().splitlines()
            raw = json.loads(lines[item['row']])
            raw['messages'][0]['content'] += ' · Résultat'
            lines[item['row']] = json.dumps(raw, ensure_ascii=False)
            path.write_text('\n'.join(lines) + '\n')
            item['row_sha256'] = _digest(raw)
    rows.append(shared)
    (archive / 'sft-index.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows))
    return archive, destination


def test_recovery_is_validated_idempotent_and_survives_sync(mine, graphmine, archived):
    app, key = mine
    archive, destination = archived
    store = app.store_for(key)
    row = by_stage(store)['route']
    target = {**row['model_output'], 'message': 'Keep this correction'}
    store.update(row['id'], {'notes': 'Keep this note', 'expected_output': target}, row['revision'])
    original = {p: p.read_bytes() for p in destination.rglob('*') if p.is_file()}
    capture_files = {p: p.read_bytes() for p in graphmine[0].captures.rglob('*.jsonl')}
    report = recover(archive, destination, 'acct_ana')
    assert report['recovered_rows'] == 3 and report['already_present'] == 1
    assert all(p.read_bytes() == content for p, content in original.items())
    result = recover(archive, destination, 'acct_ana', apply=True)
    assert result['rows'] == 6 and result['conversations'] == 2
    app.sync_captures({'id': 'acct_ana', 'username': 'ana'})
    current = app.store_for(key)
    assert current is not store and len(current.ids()) == 6
    assert current.effective(row['id'])['notes'] == 'Keep this note'
    assert current.effective(row['id'])['expected_output'] == target
    restored = [row for row in current.all_effective() if row['id'].startswith('old-')]
    assert all(row['capture']['legacy_capture'] for row in restored)
    plan = next(row for row in restored if row['capture']['stage'] == 'plan')
    assert plan['schema'] == 'AnalyticsPlanNormalized' and plan['output']['plan']['steps'][0]['parameters'] == {'requested_k': 2}
    assert plan['capture']['model_output'] == PLAN and plan['expected_output'] is None
    assert all(not row.get('integrity') for row in current.all_effective())
    index = (destination / 'sft-index.jsonl').read_bytes()
    assert recover(archive, destination, 'acct_ana', apply=True)['recovered_rows'] == 0
    app.sync_captures({'id': 'acct_ana', 'username': 'ana'})
    assert (destination / 'sft-index.jsonl').read_bytes() == index
    assert all(p.read_bytes() == content for p, content in capture_files.items())
    assert all(p.read_bytes() == content for p, content in original.items() if p.name not in {'sft-index.jsonl', 'capture-state.json'})


@pytest.mark.parametrize('damage', ['row_hash', 'schema_hash', 'path', 'conflict'])
def test_recovery_refuses_damaged_or_conflicting_evidence_without_changing_index(archived, damage):
    archive, destination = archived
    index = archive / 'sft-index.jsonl'
    rows = [json.loads(line) for line in index.read_text().splitlines()]
    if damage == 'row_hash':
        rows[-1]['row_sha256'] = '0' * 64
    elif damage == 'path':
        rows[-1]['file'] = '../outside.jsonl'
    elif damage == 'schema_hash':
        sha = next(iter(rows[-1]['capture']['schemas'].values()))
        (archive / 'schemas' / f'{sha}.json').write_text('{}')
    else:
        current = [json.loads(line) for line in (destination / 'sft-index.jsonl').read_text().splitlines()]
        current[0]['row_sha256'] = _digest('different evidence')
        (destination / 'sft-index.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in current))
    index.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    before = {p: p.read_bytes() for p in destination.rglob('*') if p.is_file()}
    with pytest.raises(ValueError):
        recover(archive, destination, 'acct_ana', apply=True)
    assert all(p.read_bytes() == content for p, content in before.items())


def test_recovery_does_not_cross_account_boundaries(archived):
    archive, destination = archived
    with pytest.raises(ValueError, match='same account'):
        recover(archive, destination, 'acct_ben', apply=True)
