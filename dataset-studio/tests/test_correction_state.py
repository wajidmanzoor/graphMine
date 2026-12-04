"""Correction versions and dependencies in the three-turn review regression."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

import studio
from studio_reviews import EDITOR_CONFLICT
from studio_capture_review import answer_view
from graphmine_agent.analytics_planning import route_schema, plan_schema
from graphmine_agent.capture import TrainingCapture
from test_graphmine_captures import graphmine, ask, call, REPO  # noqa: F401

REVISION_ANSWER = ('Found 6 communities. The largest has 80 members. '
                   'The five largest groups have 80, 33, 32, 30 and 21 members.')


@pytest.fixture
def correction_case(tmp_path, graphmine):
    accounts, _ = graphmine
    capture = TrainingCapture(accounts.captures, owner_of=lambda _: {'id': 'acct_ana', 'username': 'ana'})
    session = 'correction-three-turns'
    cards = [deepcopy(card) for card in json.loads((REPO / 'catalog/site_runtime_snapshot.json').read_text())['catalog']['problems']
             if card['id'] in {'k-core', 'community-detection', 'maximum-clique'}]
    plan = {'version': 1, 'device': 'cpu', 'steps': [{'id': 'answer', 'problem': 'k-core',
            'input': {'input': 'main'}, 'parameters': {'requested_k': 2}, 'bindings': {}}]}
    expert_core = deepcopy(plan); expert_core['steps'][0]['parameters']['requested_k'] = 3
    expert_communities = deepcopy(plan)
    expert_communities['steps'][0].update(problem='community-detection', parameters={})
    def feedback(turn, identity, **values):
        capture.record(session, 'feedback.saved', {'id': identity, 'source': 'user', **values}, turn_id=turn)
    ask(capture, session, 'concept', 'Explain the meaning of a k-core')
    capture.record(session, 'workflow.chat', {'role': 'assistant', 'status': 'answered',
        'message': 'A k-core keeps vertices with at least k neighbors in that subgraph.'}, turn_id='concept')
    feedback('concept', 'rating', category='rating', rating=4, what_went_wrong='User rated this answer 4/5')
    feedback('concept', 'analysis', right_analysis=True)
    feedback('concept', 'tags', failure_tags=['bad_explanation'])
    feedback('concept', 'note', category='feedback', what_went_wrong='Explain the neighbors more clearly.', expected_behavior='k-core')
    feedback('concept', 'research', category='note', what_went_wrong='Compare this definition with the lecture.')
    feedback('concept', 'correction', category='correction', what_went_wrong='User supplied a corrected answer',
             expected_behavior='Every vertex has degree at least k within the selected subgraph.')
    for turn, question, revision, approved in [('core', 'Calculate the 3-core', 2, expert_core),
                                              ('communities', 'Find the communities instead', 3, expert_communities)]:
        ask(capture, session, turn, question)
        route = {'intent': 'options', 'problems': ['k-core'], 'message': 'Calculate the core.'}
        call(capture, session, turn, 'route', route, route_schema(cards), question=question)
        capture.record(session, 'workflow.plan', {'turn_id': turn, 'plan': plan, 'cards': cards, 'aliases': ['main'],
                       'source': 'saved_facts' if turn == 'communities' else 'model'}, turn_id=turn)
        call(capture, session, turn, 'plan', {'status': 'ready', 'message': '', 'plan': plan}, plan_schema(cards, ['main'], 'cpu'),
             question=question, context={'cards': cards, 'aliases': ['main']})
        workflow = 'core-run' if turn == 'core' else 'community-run'
        capture.record(session, 'workflow.saved', {'id': workflow, 'revision': 1, 'mode': 'normal', 'status': 'completed',
            'validation': {'plan': plan}, 'approved_plan': plan, 'input_files': {'main': {'file_id': 'file_1'}}}, turn_id=turn)
        capture.record(session, 'workflow.answer', {'workflow_id': workflow, 'revision': 1, 'mode': 'normal',
            'answer_source': 'saved_facts' if turn == 'communities' else 'calculation',
            'text': 'The core contains 200 vertices.', 'facts': [{'id': 'core-count', 'label': 'Vertices',
                'statement': 'The core contains 200 vertices.', 'value': 200}]}, turn_id=turn)
        capture.record(session, 'plan_approved', {'workflow_id': workflow, 'revision': revision, 'mode': 'expert',
                       'proposed_plan': plan, 'approved_plan': approved}, turn_id=turn)
        capture.record(session, 'workflow.saved', {'id': workflow, 'revision': revision, 'mode': 'expert', 'status': 'completed',
                       'approved_plan': approved, 'validation': {'plan': approved}}, turn_id=turn)
        raw_fact = 'partition: returned count: 200; groups: returned count: 6; largest sizes: 80, 33, 32, 30, 21'
        facts = [{'id': 'summary-a', 'statement': raw_fact}, {'id': 'summary-b', 'statement': raw_fact}]
        capture.record(session, 'workflow.answer', {'workflow_id': workflow, 'revision': revision, 'mode': 'expert',
            'text': raw_fact if turn == 'communities' else 'The 3-core contains 80 vertices.',
            'display_snapshot': {'text': REVISION_ANSWER if turn == 'communities' else 'The 3-core contains 80 vertices.'},
            'facts': facts if turn == 'communities' else [{'id': 'three-core', 'statement': 'The 3-core contains 80 vertices.', 'label': 'Vertices', 'value': 80}]}, turn_id=turn)
        if turn == 'core':
            feedback(turn, 'parameter', category='feedback', expected_behavior='requested_k = 3')
            capture.record(session, 'calculation_choice', {'shown': [
                {'rank': 1, 'card_id': 'core', 'problem': 'k-core'}, {'rank': 2, 'card_id': 'communities', 'problem': 'community-detection'}],
                'chosen': {'rank': 1, 'card_id': 'core', 'problem': 'k-core'}, 'chose_top_ranked': True}, turn_id=turn)
        else:
            feedback(turn, 'wrong-analysis', right_analysis=False, failure_tags=['wrong_problem'])
            feedback(turn, 'expected', category='feedback', expected_behavior='louvain', what_went_wrong='Use communities, not the old core.')
            feedback(turn, 'unresolved', category='feedback', expected_behavior='Explain the result more clearly.')
            capture.record(session, 'calculation_choice', {'shown': [
                {'rank': 1, 'card_id': 'core', 'problem': 'k-core'}, {'rank': 2, 'card_id': 'communities', 'problem': 'community-detection'}],
                'chosen': {'rank': 2, 'card_id': 'communities', 'problem': 'community-detection'}, 'chose_top_ranked': False}, turn_id=turn)
    data = tmp_path / 'data'; data.mkdir()
    app = studio.Studio(data, tmp_path / 'workspace', studio.Catalog(REPO), studio.Schemas(REPO / 'agent'), graphmine=accounts)
    key = app.sync_captures({'id': 'acct_ana', 'username': 'ana'})
    store = app.store_for(key)
    def row(turn, stage, revision=None):
        return next(ex for ex in store.all_effective() if ex['capture']['session_id'] == session
                    and ex['capture']['turn_id'] == turn and ex['capture']['stage'] == stage
                    and (revision is None or ex['capture']['revision'] == revision))
    studio.ACTOR.name = 'ana'
    yield SimpleNamespace(app=app, key=key, store=store, row=row, accounts=accounts, session=session,
                          original=plan, expert_core=expert_core, expert_communities=expert_communities, folder=tmp_path)
    studio.ACTOR.name = None


def correct(case, turn, stage, patch):
    row = case.row(turn, stage)
    return case.store.update(row['id'], patch, row['revision'], row['target_revision'])['example']


def test_stale_target_versions_reject_updates_and_batches_before_any_write(correction_case):
    case = correction_case
    original = case.row('communities', 'route')
    target = {**original['output'], 'problems': ['community-detection']}
    current = correct(case, 'communities', 'route', {'expected_output': target, 'edit_source': 'approved_plan'})
    before = case.store.journal_path.read_bytes()
    # Even a freshly refreshed generic row revision cannot replace the version
    # captured when an old editor opened.
    with pytest.raises(LookupError, match=EDITOR_CONFLICT.replace('.', r'\.')):
        case.store.update(current['id'], {'expected_output': original['output']}, current['revision'], original['target_revision'])
    plan = case.row('communities', 'plan')
    with pytest.raises(LookupError, match='changed after you opened'):
        case.store.update_many([{'id': plan['id'], 'patch': {'workflow_plan': case.expert_communities}, 'expected_revision': plan['revision']},
            {'id': current['id'], 'patch': {'expected_output': original['output']}, 'expected_revision': current['revision'], 'expected_target_revision': original['target_revision']}])
    assert case.store.journal_path.read_bytes() == before
    assert case.row('communities', 'route')['expected_output'] == target
    reopened = studio.Store(case.app, case.store.current)
    assert reopened.effective(current['id'])['target_revision'] == current['target_revision']
    assert json.loads(case.store.journal_path.read_text().splitlines()[-1])['state']['target_revision'] == current['target_revision']


def test_corrected_status_allows_a_later_explicit_needs_fix(correction_case):
    case = correction_case
    row = correct(case, 'core', 'plan', {'workflow_plan': case.expert_core, 'review': 'needs_fix'})
    assert row['review_status'] == 'corrected' and not row['needs_fix_after_correction']
    row = correct(case, 'core', 'plan', {'review': 'needs_fix'})
    assert row['review_status'] == 'needs_fix' and row['needs_fix_after_correction']
    plan = deepcopy(case.expert_core); plan['steps'][0]['parameters']['requested_k'] = 4
    row = correct(case, 'core', 'plan', {'workflow_plan': plan})
    assert row['review_status'] == 'corrected' and not row['needs_fix_after_correction']
    row = correct(case, 'core', 'plan', {'review': 'rejected'})
    assert row['review_status'] == 'rejected'


def test_staleness_compares_effective_inputs_and_execution_revision(correction_case):
    case = correction_case
    correct(case, 'communities', 'plan', {'workflow_plan': case.expert_communities})
    route = case.row('communities', 'route')
    correct(case, 'communities', 'route', {'expected_output': {**route['output'], 'problems': ['community-detection']}})
    plan = case.row('communities', 'plan')
    assert not plan.get('stale') and not [i for i in plan['issues'] if i['field'] == 'stale']
    old, revised = case.row('communities', 'answer', 1), case.row('communities', 'answer', 3)
    assert old['stale'] == 'Stale: the answer was produced from the uncorrected plan'
    assert not revised.get('stale')
    assert all(i['level'] == 'warning' for i in old['issues'] if i['field'] == 'stale')
    assert not [i for i in old['issues'] if i['level'] == 'error']
    correct(case, 'communities', 'plan', {'expected_output': None})
    assert case.row('communities', 'plan')['stale'] == 'Plan uses k-core but the corrected route is community-detection'
    assert case.row('core', 'plan').get('stale') is None
    core_route = case.row('core', 'route')
    correct(case, 'core', 'route', {'expected_output': {**core_route['output'], 'message': 'Explain why this core is useful.'}})
    assert case.row('core', 'plan').get('stale') is None


def test_legacy_target_versions_survive_reload_and_full_revert(correction_case):
    case = correction_case
    row = case.row('core', 'plan')
    expected = {**row['model_output'], 'plan': case.expert_core}
    entry = {'id': row['id'], 'op': 'update', 'by': 'ana', 'ts': '2026-12-04',
             'state': {'target_version': 1, 'expected_output': expected, 'review': 'needs_fix'}}
    case.store.journal_path.write_text(json.dumps(entry) + '\n')
    before = case.store.journal_path.read_bytes()
    store = studio.Store(case.app, case.store.current)
    legacy = store.effective(row['id'])
    assert legacy['target_revision'] == 1 and legacy['review_status'] == 'corrected'
    assert store.journal_path.read_bytes() == before
    store.revert([row['id']], {row['id']: legacy['revision']})
    reverted = store.effective(row['id'])
    assert reverted['target_revision'] == 2 and reverted['expected_output'] is None
    reopened = studio.Store(case.app, store.current)
    assert reopened.effective(row['id'])['target_revision'] == 2
    with pytest.raises(LookupError, match='changed after you opened'):
        reopened.update(row['id'], {'expected_output': expected}, 2, legacy['target_revision'])


def test_stale_and_explicitly_unfixed_corrections_stay_out_of_export(correction_case):
    case = correction_case
    plan = correct(case, 'core', 'plan', {'workflow_plan': case.expert_core})
    plan = correct(case, 'core', 'plan', {'review': 'needs_fix'})
    old_answer = case.row('core', 'answer', 1)
    corrected_answer = {**old_answer['output'], 'lead': 'This answer still describes the old execution.'}
    correct(case, 'core', 'answer', {'expected_output': corrected_answer})
    result = case.store.export('correction-gates', expected_revisions={row['id']: row['revision'] for row in case.store.all_effective()})
    excluded = {row['id']: row['reason'] for row in result['excluded']}
    assert excluded[plan['id']] == 'Needs fix: reviewer requested another correction'
    assert excluded[old_answer['id']] == 'Stale: the answer was produced from the uncorrected plan'


def test_answer_text_precedes_fact_fallback_and_preserves_captured_labels(correction_case):
    row = correction_case.row('communities', 'answer', 3)
    answer = next(answer for answer in row['capture']['answers'] if answer['revision'] == 3)
    before = deepcopy(answer)
    view = answer_view(answer)
    assert view['text'] == REVISION_ANSWER and len(view['facts']) == 3
    missing_text = {**answer, 'display_snapshot': {}, 'text': '', 'lead': ''}
    fallback = answer_view(missing_text)
    assert 'Found 6 groups.' in fallback['text'] and 'The largest has 80 members.' in fallback['text']
    assert len(fallback['facts']) == 3 and 'returned count' not in fallback['text']
    assert answer_view({**answer, 'display_snapshot': {'text': 'Groups: 6\nVertices: 200'}})['text'] == 'Groups: 6\nVertices: 200'
    assert answer == before
