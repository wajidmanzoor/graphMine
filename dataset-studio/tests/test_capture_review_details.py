"""Studio derives readable reviews only from existing recorded evidence."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

import studio
from studio_capture_review import answer_view, capture_view, choice_view, display_names, expected_feedback
from studio_captures import _turns
from test_graphmine_captures import graphmine, mine, by_stage, revisions, REPO, ROUTE  # noqa: F401


def test_choice_events_merge_shown_cards_with_partial_choice_and_extra_candidates():
    records = [
        {'kind': 'workflow.chat', 'turn_id': 't1', 'data': {'role': 'user', 'message': 'Find groups'}},
        {'kind': 'calculation_choice', 'turn_id': 't1', 'data': {'shown': [
            {'card_id': 'second', 'rank': 2, 'problem': 'k-core', 'parameters': {'requested_k': 2}},
            {'card_id': 'top', 'rank': 1, 'problem': 'maximum-clique', 'score_if_available': .9}],
            'hidden_candidates': [{'problem': 'community-detection', 'score': .2}]}},
        {'kind': 'calculation_choice', 'turn_id': 't1', 'data': {'chosen': {'card_id': 'second', 'parameters': {'requested_k': 3}},
            'edited_parameters': True, 'new_optional_field': {'outcome': 'complete'}}},
    ]
    before = deepcopy(records)
    choices = _turns(records)['t1']['calculation_choices']
    assert len(choices) == 1 and records == before
    choice = choice_view(choices[0], studio.Catalog(REPO))
    assert [card['rank'] for card in choice['shown']] == [1, 2]
    assert choice['shown'][0]['title'] == 'Find the largest fully connected group'
    assert choice['non_top'] and choice['chosen']['rank'] == 2
    assert choice['parameters_before'] == {'requested_k': 2} and choice['parameters_after'] == {'requested_k': 3}
    assert len(choice['also_considered']) == 1
    assert choice['new_optional_field']['outcome'] == 'complete'
    missing = choice_view({'shown': [{'problem': 'k-core'}], 'edited_parameters': True}, studio.Catalog(REPO))
    assert missing['chosen'] is None and missing['parameters_after'] is None


def test_fact_names_decimals_and_hidden_members_are_separate_from_answer():
    evidence = {'result': [{'elementId': 'neo4j:1', 'properties': {'name': 'Alice'}}],
                'answer': 'Bob (neo4j:2)', 'display_snapshot': {'rows': [{'id': 'neo4j:3', 'label': 'Carol'}]}}
    names = display_names(evidence)
    assert names == {'neo4j:1': 'Alice', 'neo4j:2': 'Bob', 'neo4j:3': 'Carol'}
    answer = {'text': 'The group is connected.\nThe group is connected.\npartition: returned count 5',
              'fact_ids': ['members', 'score'], 'facts': [
                  {'id': 'members', 'label': 'Members', 'value': ['neo4j:1', 'neo4j:2', 'neo4j:3', 'neo4j:4', 'neo4j:5']},
                  {'id': 'score', 'label': 'Score', 'value': {'numerator': '1', 'denominator': '4'}}]}
    before = deepcopy(answer)
    view = answer_view(answer, names)
    assert view['text'] == 'The group is connected.'
    assert view['facts'][0]['value'] == 'Alice, Bob, Carol, 2 members (IDs hidden)'
    assert view['facts'][1]['value'] == .25
    assert view['hidden_ids'] == ['neo4j:4', 'neo4j:5']
    assert answer == before
    assert display_names({'value': ['neo4j:a', 'neo4j:b'], 'text': 'Selected 2 members: Alice, Bob.'}) == {'neo4j:a': 'Alice', 'neo4j:b': 'Bob'}
    assert answer_view({'text': 'Known neo4j:1, unknown neo4j:99.'}, names)['text'] == 'Known Alice, unknown [ID hidden]'


def test_feedback_resolves_all_supported_fields_and_saved_result_warning():
    catalog = studio.Catalog(REPO)
    feedback = [{'expected': 'louvain'}, {'expected_behavior': 'maximal cliques'},
                {'what_went_wrong': 'wrong problem | Find the largest fully connected group'}, {'expected': 'a mystery'}]
    assert [e['problem'] for e in expected_feedback(feedback, catalog)] == ['community-detection', 'maximal-cliques', 'maximum-clique', None]
    cap = {'answer_source': 'saved_facts', 'workflow': {'problems': ['k-core']}, 'feedback': feedback}
    assert capture_view(cap, catalog)['answered_from_old_result']
    assert not capture_view({**cap, 'answer_source': 'calculation'}, catalog)['answered_from_old_result']
    assert capture_view({**cap, 'feedback': [{'failure_tags': ['wrong_problem']}]}, catalog)['answered_from_old_result']
    assert not capture_view({**cap, 'feedback': [{'expected': 'k core'}]}, catalog)['answered_from_old_result']


def test_expert_problem_change_flags_route_without_creating_expected_output(mine):
    store = mine[0].store_for(mine[1])
    row = by_stage(store)['route']
    cap = store.base[row['id']]['capture']
    cap['runs'] = [{'mode': 'expert', 'revision': 2, 'approved_plan': {'steps': [{'problem': 'community-detection'}]}}]
    row = store.effective(row['id'])
    assert row['review'] == 'needs_fix' and row['route_changed_by_expert']
    assert row['expected_output'] is None
    target = {**row['model_output'], 'intent': 'options', 'problems': ['community-detection']}
    row = store.update(row['id'], {'expected_output': target, 'edit_source': 'feedback_route'}, row['revision'])['example']
    assert row['corrected'] and row['edit_source'] == 'feedback_route'
    assert not [i for i in row['issues'] if i['level'] == 'error']


def test_legacy_turns_recover_by_event_order_and_workflow_without_changing_source():
    records = [
        {'session_id': 's', 'kind': 'workflow.chat', 'data': {'role': 'user', 'message': 'First question'}},
        {'session_id': 's', 'kind': 'workflow.saved', 'data': {'id': 'w1', 'revision': 1}},
        {'session_id': 's', 'kind': 'workflow.chat', 'data': {'role': 'user', 'message': 'Second question'}},
        {'session_id': 's', 'kind': 'workflow.answer', 'workflow_id': 'w1', 'data': {'workflow_id': 'w1', 'revision': 1, 'text': 'First result'}},
        {'session_id': 's', 'kind': 'feedback.saved', 'data': {'rating': 1}},
    ]
    before = deepcopy(records)
    turns = list(_turns(records).values())
    assert len(turns) == 2 and turns[0]['answer']['text'] == 'First result' and turns[1]['answer'] is None
    assert len(turns[0]['feedback']) == 1 and not turns[1]['feedback']
    assert turns[0]['legacy_capture'] and 'workflow_id' in turns[0]['turn_recovery']
    assert records == before


def test_legacy_feedback_prefers_its_recorded_workflow_over_the_latest_answer():
    records = [
        {'kind': 'workflow.chat', 'data': {'role': 'user', 'message': 'First question'}},
        {'kind': 'workflow.saved', 'data': {'id': 'w1'}},
        {'kind': 'workflow.answer', 'workflow_id': 'w1', 'data': {'text': 'First answer'}},
        {'kind': 'workflow.chat', 'data': {'role': 'user', 'message': 'Second question'}},
        {'kind': 'workflow.saved', 'data': {'id': 'w2'}},
        {'kind': 'workflow.answer', 'workflow_id': 'w2', 'data': {'text': 'Second answer'}},
        {'kind': 'feedback.saved', 'workflow_id': 'w1', 'data': {'what_went_wrong': 'First answer was wrong'}},
        {'kind': 'feedback.saved', 'data': {'what_went_wrong': 'Second answer was wrong'}},
    ]
    before = deepcopy(records)
    first, second = _turns(records).values()
    assert [f['what_went_wrong'] for f in first['feedback']] == ['First answer was wrong']
    assert [f['what_went_wrong'] for f in second['feedback']] == ['Second answer was wrong']
    assert records == before


def test_saved_result_source_can_be_recorded_on_the_plan_only(mine, graphmine):
    from test_graphmine_captures import ask, call, CARDS
    from graphmine_agent.analytics_planning import route_schema
    app, key = mine
    _, capture = graphmine
    ask(capture, 's_ana', 'saved-plan-only', 'Find the communities')
    call(capture, 's_ana', 'saved-plan-only', 'route', ROUTE, route_schema(CARDS))
    plan = {'version': 1, 'device': 'cpu', 'steps': [{'id': 'step_1', 'problem': 'k-core',
            'input': {'input': 'main'}, 'parameters': {'requested_k': 2}, 'bindings': {}}]}
    capture.record('s_ana', 'workflow.plan', {'source': 'saved_facts', 'plan': plan}, turn_id='saved-plan-only')
    capture.record('s_ana', 'workflow.answer', {'text': 'The saved core has 4 people.'}, turn_id='saved-plan-only')
    capture.record('s_ana', 'feedback.saved', {'failure_tags': ['wrong_problem']}, turn_id='saved-plan-only')
    app.sync_captures({'id': 'acct_ana', 'username': 'ana'})
    rows = [r for r in app.store_for(key).all_effective() if r['capture']['turn_id'] == 'saved-plan-only']
    assert rows and all(r['capture']['answer_source'] == 'saved_facts' for r in rows)
    assert all(r['capture']['answered_from_old_result'] for r in rows)


def test_names_in_captured_result_files_are_loaded_only_from_the_owners_folder(mine, graphmine):
    app, key = mine
    accounts, capture = graphmine
    owner = accounts.account_dir('acct_ana')
    result = owner / 'results' / 'names.json'
    result.parent.mkdir(parents=True)
    result.write_text(json.dumps({'rows': [{'id': 'neo4j:1', 'properties': {'name': 'Dana'}}]}))
    other = accounts.account_dir('acct_ben') / 'result-names.json'
    other.write_text(json.dumps({'rows': [{'id': 'neo4j:2', 'name': 'Private other user'}]}))
    for path in ('results/names.json', '../acct_ben/result-names.json'):
        source = owner / path
        capture.record('s_ana', 'result.saved', {'path': path, 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()},
                       turn_id='t1', workflow_id='w1')
    capture.record('s_ana', 'workflow.answer', {'text': 'A group of two people.', 'facts': [
        {'id': 'members', 'label': 'Members', 'value': ['neo4j:1', 'neo4j:2']}]}, turn_id='t1')
    sources = {p: p.read_bytes() for p in accounts.captures.rglob('*') if p.is_file()}
    app.sync_captures({'id': 'acct_ana', 'username': 'ana'})
    row = by_stage(app.store_for(key))['answer']
    assert row['capture']['display_names']['neo4j:1'] == 'Dana'
    assert 'neo4j:2' not in row['capture']['display_names']
    fact = row['capture']['answer_view']['facts'][0]
    assert fact['value'] == 'Dana, 1 members (IDs hidden)'
    assert fact['hidden_ids'] == ['neo4j:2']
    assert all(p.read_bytes() == content for p, content in sources.items())


def test_legacy_export_defaults_to_excluded_and_has_explicit_opt_in(mine):
    store = mine[0].store_for(mine[1])
    row = by_stage(store)['route']
    store.base[row['id']]['capture']['legacy_capture'] = True
    store.update(row['id'], {'review': 'approved'}, row['revision'])
    default = store.export('legacy-default', expected_revisions=revisions(store))
    assert any(e['id'] == row['id'] and 'Legacy capture' in e['reason'] for e in default['excluded'])
    included = store.export('legacy-opt-in', include_legacy=True, expected_revisions=revisions(store))
    assert included['counts']['approved'] == 1
    assert all(e['id'] != row['id'] for e in included['excluded'])


def test_sync_retains_missing_logs_and_merges_late_records_without_duplicates(mine, graphmine, tmp_path):
    from test_graphmine_captures import ask, call, CARDS
    from graphmine_agent.analytics_planning import route_schema
    app, key = mine
    accounts, capture = graphmine
    store = app.store_for(key)
    row = by_stage(store)['route']
    store.update(row['id'], {'notes': 'Preserve this review'}, row['revision'])
    original_ids = set(store.ids())
    source = next((accounts.account_dir('acct_ana') / 'sessions').glob('*.jsonl'))
    original = source.read_bytes()
    missing = tmp_path / 'temporarily-unmounted.jsonl'
    source.rename(missing)
    app.sync_captures({'id': 'acct_ana', 'username': 'ana'})
    assert set(app.store_for(key).ids()) == original_ids
    missing.rename(source)
    ask(capture, 's_ana', 'new-turn', 'A new question')
    call(capture, 's_ana', 'new-turn', 'route', ROUTE, route_schema(CARDS), question='A new question')
    before_sync = source.read_bytes()
    assert before_sync.startswith(original)
    app.sync_captures({'id': 'acct_ana', 'username': 'ana'})
    app.sync_captures({'id': 'acct_ana', 'username': 'ana'})
    final = app.store_for(key)
    assert len(final.ids()) == len(original_ids) + 1 and original_ids <= set(final.ids())
    assert final.effective(row['id'])['notes'] == 'Preserve this review'
    assert source.read_bytes() == before_sync
