"""Conversation regressions use actual saved outputs, not model-computed counts."""

from copy import deepcopy
from dataclasses import replace
import json

import jsonschema
import pytest

from graphmine_agent.analytics import AnalyticsService
from graphmine_agent.analytics_planning import AnalyticsPlanner, PlanningRequest, PlanningSelection
from graphmine_agent.errors import AnalyticsError
from graphmine_agent.jobs import EventBus
from graphmine_agent.result_queries import ResultQuery
from graphmine_agent.models import SessionRecord


class InspectPlanner(AnalyticsPlanner):
    def __init__(self, *args, decide):
        super().__init__(*args)
        self.decide, self.calls = decide, []

    async def _generate(self, stage, payload, schema, catalog=None):
        assert stage == 'inspect', 'A saved-result question must not reselect a graph problem'
        self.calls.append(deepcopy(payload))
        decision = self.decide(payload)
        jsonschema.Draft202012Validator(schema).validate(decision)
        return decision


def inspect(operation='count', *, more_detail=False, **kwargs):
    return {'intent': 'inspect', 'query': ResultQuery(output='output_1', operation=operation, **kwargs).model_dump(), 'more_detail': more_detail}


@pytest.fixture
async def saved(settings, database, graph_store, session):
    settings = replace(settings, llm_enabled=True)
    events = EventBus(database)
    service = AnalyticsService(settings, database, graph_store, events)
    # Disjoint complete components: nine K6 and one K7 have 10 maximal cliques
    # and 16 six-cliques. This reproduces the semantic distinction in the audit.
    groups = [{'group': 0, 'vertices': list(range(7))}]
    groups += [{'group': i, 'vertices': list(range(7 + (i - 1) * 6, 7 + i * 6))} for i in range(1, 10)]
    plan = {'steps': [{'id': 'answer', 'problem': 'maximal-cliques', 'parameters': {'minimum_clique_size': 3}}]}
    record = {'id': 'saved-groups', 'session_id': session.id, 'revision': 1, 'status': 'completed',
              'input_files': {}, 'steps': {'answer': {'status': 'completed'}}, 'validation': {'plan': plan}}
    service._save(record)
    step = {'result': {'quality': 'exact', 'ports': {'groups': {'type': 'vertex_groups', 'value': groups, 'complete': True}}}}
    service._write(service._directory(record) / 'result.json', {'steps': {'answer': step}})
    service._write(service._directory(record) / 'inputs.json', {'main': {'data': {'vertices': [
        {'id': i, 'label': f'Person {i}'} for i in range(61)]}}})
    yield settings, service, events, session.id, record
    await service.close()


async def test_size_six_count_then_those_groups_then_members_preserves_scope(saved, monkeypatch):
    settings, service, events, session, record = saved
    def no_full_result(*args, **kwargs):
        raise AssertionError('Follow-ups must not parse or send the full saved result')
    monkeypatch.setattr(service, 'result', no_full_result)
    def choose(payload):
        outputs = payload['saved_outputs']['outputs']
        assert outputs[0]['problem'] == 'maximal-cliques'
        assert 'vertices' not in json.dumps(outputs)
        assert outputs[0]['parameters']['minimum_clique_size'] == 3
        if payload['question'] == 'how many have the size 6':
            return inspect(filters=[{'field': 'size', 'op': 'eq', 'value': 6}])
        previous = payload['previous_inspection']
        if payload['question'] == 'show those':
            assert previous['matched_items'] == 9
            return inspect('rows', filters=previous['query']['filters'])
        assert payload['question'] == 'who is in the third one?'
        return inspect('members', position=previous['items'][2]['position'])
    planner = InspectPlanner(settings, service, events, decide=choose)
    replies = []
    for message in ('how many have the size 6', 'show those', 'who is in the third one?'):
        body = PlanningRequest(message=message, mode='normal', inputs={}, previous_workflow_id=record['id'])
        replies.append(await planner.plan(session, body))
    assert '9 saved maximal cliques' in replies[0]['message']
    assert replies[0]['answer']['inspection']['matched_items'] == 9
    assert 'minimum_clique_size' in replies[0]['message'] and 'Method: exact' in replies[0]['message']
    assert len(replies[1]['answer']['inspection']['items']) == 9
    assert replies[2]['answer']['inspection']['query']['position'] == 3
    assert 'Person 19' in replies[2]['message'] and 'Person 24' in replies[2]['message']
    assert len(planner.calls) == 3
    assert all(reply['plan'] is None and reply['lane'] == 'inspect' for reply in replies)
    assert len(service.list(session)) == 1
    assert all(len(json.dumps(payload).encode()) < 24000 for payload in planner.calls)
    for reply in replies:
        assert ':revision:1:' in reply['answer']['citations'][0]['ref']


async def test_search_name_and_selected_group_use_saved_index(saved):
    settings, service, events, session, record = saved
    planner = InspectPlanner(settings, service, events, decide=lambda payload: inspect('rows', search='Person 24'))
    body = PlanningRequest(message='Which groups include Person 24?', inputs={}, previous_workflow_id=record['id'])
    reply = await planner.plan(session, body)
    assert reply['answer']['inspection']['matched_items'] == 1
    assert reply['answer']['inspection']['items'][0]['position'] == 3
    def choose(payload):
        selected = payload['current_selection']
        return inspect('members', position=selected['position'])
    planner.decide = choose
    body = PlanningRequest(message='Who is in this group?', inputs={}, previous_workflow_id=record['id'],
                           selection=PlanningSelection(workflow_id=record['id'], step='answer', port='groups', index=3))
    reply = await planner.plan(session, body)
    assert 'Person 24' in reply['message']


async def test_search_then_fetch_members_reads_only_the_matching_group(saved):
    settings, service, events, session, record = saved
    def choose(payload):
        if not payload.get('inspection_steps'):
            return inspect('rows', search='Person 24', sort='size', descending=True, limit=1, more_detail=True)
        first = payload['inspection_steps'][0]
        assert first['matched_items'] == 1 and first['items'] == [{'position': 3, 'size': 6}]
        assert payload['remaining_lookups'] == 2
        return inspect('members', position=first['items'][0]['position'])
    planner = InspectPlanner(settings, service, events, decide=choose)
    reply = await planner.plan(session, PlanningRequest(message='Who is in the largest group containing Person 24?', inputs={}, previous_workflow_id=record['id']))
    assert 'Person 19' in reply['message'] and 'Person 24' in reply['message']
    assert len(reply['answer']['inspection_steps']) == len(planner.calls) == 2
    assert len(service.list(session)) == 1


async def test_repeated_detail_requests_stop_without_starting_a_new_calculation(saved):
    settings, service, events, session, record = saved
    planner = InspectPlanner(settings, service, events, decide=lambda _: inspect('rows', more_detail=True))
    with pytest.raises(AnalyticsError, match='more than three lookups'):
        await planner.plan(session, PlanningRequest(message='Inspect these', inputs={}, previous_workflow_id=record['id']))
    assert len(planner.calls) == 3 and len(service.list(session)) == 1


async def test_other_session_and_changed_revision_are_rejected(saved):
    settings, service, events, session, record = saved
    planner = InspectPlanner(settings, service, events, decide=lambda payload: inspect())
    other = service.database.create_session(SessionRecord(domain_id='fraud_detection'))
    record['session_id'] = other.id; service._save(record)
    with pytest.raises(AnalyticsError, match='another workspace'):
        await planner.plan(session, PlanningRequest(message='Count these', inputs={}, previous_workflow_id=record['id']))
    assert not planner.calls
    record['session_id'] = session; record['revision'] = 2; service._save(record)
    with pytest.raises(AnalyticsError, match='revision changed'):
        service.inspect_outputs(record['id'], expected_revision=1)


async def test_invalid_filter_is_repaired_without_falling_back_to_new_computation(saved):
    settings, service, events, session, record = saved
    def choose(payload):
        if 'query_error' not in payload:
            return inspect(filters=[{'field': 'size', 'op': 'eq', 'value': 'six'}])
        assert 'nonnegative integer' in payload['query_error']['message']
        return inspect(filters=[{'field': 'size', 'op': 'eq', 'value': 6}])
    planner = InspectPlanner(settings, service, events, decide=choose)
    reply = await planner.plan(session, PlanningRequest(message='How many have size 6?', inputs={}, previous_workflow_id=record['id']))
    assert reply['answer']['inspection']['matched_items'] == 9 and len(planner.calls) == 2


async def test_partial_outputs_never_claim_full_count(saved):
    settings, service, events, session, record = saved
    path = service._directory(record) / 'result.json'
    result = json.loads(path.read_text()); result['steps']['answer']['result']['ports']['groups']['complete'] = False
    service._write(path, result)
    planner = InspectPlanner(settings, service, events, decide=lambda payload: inspect(filters=[{'field': 'size', 'op': 'eq', 'value': 6}]))
    reply = await planner.plan(session, PlanningRequest(message='How many have size 6?', inputs={}, previous_workflow_id=record['id']))
    assert reply['answer']['inspection']['matched_items'] == 9
    assert reply['answer']['inspection']['scope'] == 'retained_rows_only'
    assert 'incomplete' in reply['message'] and 'retained rows only' in reply['message']


async def test_legacy_clarification_choice_keeps_its_existing_handler(saved):
    from graphmine_agent.analytics_result_chat import inspect_followup
    settings, service, events, session, record = saved
    await events.publish(session, 'workflow.chat', {'turn_id': 'asked', 'role': 'assistant',
        'message': 'Which clique objective?', 'status': 'needs_information',
        'pending_question': {'gap': 'clarification', 'choices': [{'label': 'Find the largest clique'}]}})
    planner = InspectPlanner(settings, service, events, decide=lambda _: pytest.fail('Do not reroute a pending choice'))
    token = planner.conversation.set({'session_id': session, 'turn_id': 'reply'})
    try:
        assert await inspect_followup(planner, session, PlanningRequest(message='Find the largest clique', inputs={}, previous_workflow_id=record['id'])) is None
    finally:
        planner.conversation.reset(token)


@pytest.mark.parametrize('stream', [False, True])
async def test_inspection_uses_real_structured_transport_and_preserves_provenance(saved, monkeypatch, stream):
    import httpx
    settings, service, events, session, record = saved
    sent = []
    def respond(request):
        payload = json.loads(request.content); sent.append(payload)
        assert payload['temperature'] == 0 and payload['reasoning_effort'] == 'none'
        assert payload['chat_template_kwargs']['enable_thinking'] is False
        assert 'thinking_token_budget' not in payload
        decision = inspect(filters=[{'field': 'size', 'op': 'eq', 'value': 6}])
        jsonschema.Draft202012Validator(payload['response_format']['json_schema']['schema']).validate(decision)
        if stream:
            chunks = [{'model': 'fixture-router', 'choices': [{'index': 0, 'delta': {'content': json.dumps(decision)}, 'finish_reason': 'stop'}]},
                      {'choices': [], 'usage': {'total_tokens': 40}}]
            return httpx.Response(200, headers={'content-type': 'text/event-stream'},
                text=''.join('data: ' + json.dumps(chunk) + '\n\n' for chunk in chunks) + 'data: [DONE]\n\n')
        return httpx.Response(200, json={'model': 'fixture-router', 'choices': [{'index': 0, 'finish_reason': 'stop',
            'message': {'content': json.dumps(decision)}}], 'usage': {'total_tokens': 40}})
    original = httpx.AsyncClient
    monkeypatch.setattr('graphmine_agent.analytics_planning.httpx.AsyncClient', lambda **kw: original(transport=httpx.MockTransport(respond), **kw))
    planner = AnalyticsPlanner(settings, service, events)
    reply = await planner.plan(session, PlanningRequest(message='How many have size 6?', inputs={}, previous_workflow_id=record['id']))
    assert len(sent) == 1 and reply['answer']['inspection']['matched_items'] == 9
    diagnostics = [event.payload for event in service.database.events(session) if event.type == 'workflow.diagnostics']
    assert diagnostics[0]['stage'] == 'inspect'
    assert diagnostics[0]['model_provenance']['served_model'] == 'fixture-router'
