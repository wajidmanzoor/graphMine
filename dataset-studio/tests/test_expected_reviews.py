"""Human corrections are distinct from immutable model outputs, including export."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
import studio
from test_graphmine_captures import graphmine, mine, by_stage, revisions, REPO  # noqa: F401


def update(store, row, patch):
    return store.update(row['id'], patch, store.effective(row['id'])['revision'])['example']


def test_only_a_different_human_target_is_corrected(mine):
    store = mine[0].store_for(mine[1])
    row = by_stage(store)['route']
    model = deepcopy(row['output'])
    assert row['model_output'] == model and row['expected_output'] is None
    row = update(store, row, {'review': 'approved'})
    assert row['expected_output'] is None and not row['corrected']
    expected = {**model, 'message': 'Use the chosen calculation.'}
    row = update(store, row, {'expected_output': expected, 'edit_source': 'manual'})
    assert row['model_output'] == model and row['expected_output'] == expected
    assert row['corrected'] and 'corrected' in row['labels']
    assert row['edited_by'] == 'ana' and row['edited_at'] and row['edit_source'] == 'manual'
    edited_at = row['edited_at']
    row = update(store, row, {'notes': 'Checked again'})
    assert row['edited_at'] == edited_at
    row = update(store, row, {'expected_output': dict(reversed(list(model.items())))})
    assert row['expected_output'] is None and not row['corrected'] and 'corrected' not in row['labels']
    assert row['edited_by'] is None and row['edited_at'] is None and row['edit_source'] is None
    with pytest.raises(ValueError, match='read.only'):
        update(store, row, {'model_output': expected})


def test_revert_target_preserves_review_note_and_model(mine):
    store = mine[0].store_for(mine[1])
    row = by_stage(store)['plan']
    plan = deepcopy(row['workflow_plan'])
    plan['steps'][0]['parameters']['requested_k'] = 3
    row = update(store, row, {'workflow_plan': plan, 'edit_source': 'approved_plan', 'review': 'needs_fix', 'notes': 'Keep this note'})
    assert row['corrected'] and row['edit_source'] == 'approved_plan'
    row = update(store, row, {'expected_output': None})
    assert not row['corrected'] and row['output'] == row['model_output']
    assert row['notes'] == 'Keep this note' and row['review'] == 'needs_fix'


def test_old_copy_targets_are_cleared_and_real_edits_migrate_once(mine):
    app, key = mine
    store = app.store_for(key)
    rows = by_stage(store)
    entries = []
    for stage in ('route', 'plan'):
        row = rows[stage]
        output = deepcopy(row['output'])
        if stage == 'plan':
            output['plan']['steps'][0]['parameters']['requested_k'] = 3
        entries.append({'id': row['id'], 'op': 'update', 'by': 'ana', 'ts': '2026-12-01',
                        'state': {'output': output, 'labels': ['corrected'], 'updated_by': 'ana', 'updated_at': '2026-12-01'}})
    store.journal_path.write_text(''.join(json.dumps(e)+'\n' for e in entries))
    migrated = studio.Store(app, store.current)
    rows = by_stage(migrated)
    assert rows['route']['expected_output'] is None and not rows['route']['corrected']
    assert rows['plan']['corrected'] and rows['plan']['edited_by'] == 'ana'
    report = json.loads((migrated.home(migrated.current) / 'target-migrations.jsonl').read_text().splitlines()[-1])
    assert report['corrected'] == 1 and report['cleared'] == 1
    journal = migrated.journal_path.read_bytes()
    studio.Store(app, store.current)
    assert migrated.journal_path.read_bytes() == journal


def test_export_includes_only_approved_or_corrected_and_records_rejections(mine):
    store = mine[0].store_for(mine[1])
    rows = by_stage(store)
    route = update(store, rows['route'], {'review': 'approved'})
    plan = deepcopy(rows['plan']['workflow_plan'])
    plan['steps'][0]['parameters']['requested_k'] = 3
    corrected = update(store, rows['plan'], {'workflow_plan': plan, 'review': 'needs_fix'})
    result = store.export('corrected', expected_revisions=revisions(store), approved_only=False, exclude_rejected=False)
    assert {k: result['counts'][k] for k in ('approved', 'corrected', 'excluded')} == {'approved': 1, 'corrected': 1, 'excluded': 1}
    assert result['excluded'][0]['id'] == rows['answer']['id']
    assert 'no expected output' in result['excluded'][0]['reason'].lower()
    outputs = [json.loads(line) for line in (Path(result['path']) / 'sft/planner/train.jsonl').read_text().splitlines()]
    pair = next(row for row in outputs if 'rejected_output' in row)
    assert pair['rejected_output'] == corrected['model_output']
    assert json.loads(pair['messages'][-1]['content']) == corrected['expected_output']
    update(store, route, {'review': 'rejected'})
    result = store.export('rejected', expected_revisions=revisions(store), approved_only=False, exclude_rejected=False)
    assert any(e['id'] == route['id'] and e['reason'] == 'Rejected' for e in result['excluded'])


def test_catalog_resolves_problem_ids_titles_and_algorithm_aliases():
    catalog = studio.Catalog(REPO)
    for text, expected in [('louvain', 'community-detection'), ('Parallel Louvain', 'community-detection'),
                           ('maximal cliques', 'maximal-cliques'), ('Divide a network into communities', 'community-detection')]:
        assert catalog.resolve_problem(text)['id'] == expected
    assert catalog.resolve_problem('an unknown calculation') is None


def test_rejected_correction_stays_rejected_after_an_upstream_change(mine):
    store = mine[0].store_for(mine[1])
    rows = by_stage(store)
    plan = deepcopy(rows['plan']['workflow_plan'])
    plan['steps'][0]['parameters']['requested_k'] = 3
    update(store, rows['plan'], {'workflow_plan': plan, 'review': 'rejected'})
    update(store, rows['route'], {'expected_output': {**rows['route']['model_output'], 'intent': 'reply', 'problems': [], 'message': 'Explain the concept without a calculation.'}})
    rejected = store.effective(rows['plan']['id'])
    assert rejected['stale'] and rejected['corrected']
    assert rejected['review'] == 'rejected'
    result = store.export('rejected-stale', expected_revisions=revisions(store))
    assert next(e for e in result['excluded'] if e['id'] == rejected['id'])['reason'] == 'Rejected'
