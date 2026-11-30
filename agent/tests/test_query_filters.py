"""Model predicates preserve source rows, final limits and publication atomicity."""

from dataclasses import replace
import json

from neo4j import Record
import pytest

from graphmine_agent.database_queries import CypherRequest, execute_query
from graphmine_agent.errors import AnalyticsError
from graphmine_agent.query_annotations import compile_annotations
from graphmine_agent.query_previews import QueryPreviews
from graphmine_agent.database_sources import validate_cypher
from test_database_workspace import source, workspace, driver_path  # noqa: F401
from test_database_query_projection import read_transaction
from test_semantic_native import native_engine  # noqa: F401

FILTER = "llm('qwen', 'Keep {{n.name}} {keep BOOLEAN}')"
QUERY = f"MATCH (n) WHERE n.name IS NOT NULL AND {FILTER} RETURN n LIMIT 1"


@pytest.mark.parametrize('statement', [
    'CREATE (n)', 'MERGE (n)', 'MATCH (n) SET n.x=1 RETURN n',
    'MATCH (n) DELETE n', 'MATCH (n) DETACH DELETE n', 'MATCH (n) REMOVE n.x RETURN n',
    "LOAD CSV FROM 'file:///x.csv' AS row RETURN row", 'CALL db.labels()',
    'FOREACH (x IN [1] | CREATE (n))',
])
def test_all_source_write_forms_are_rejected(statement):
    with pytest.raises(AnalyticsError):
        validate_cypher(statement)


def test_filter_compiler_pushes_only_ordinary_conditions_and_keeps_final_window():
    plan = compile_annotations(QUERY, {'qwen'})
    assert 'llm' not in plan.statement.lower() and 'LIMIT' not in plan.statement
    assert 'IS NOT NULL' in plan.statement and '__gm_filter_0_0' in plan.statement
    assert len(plan.filters) == 1 and plan.window['LIMIT'][0].text == '1'
    plan = compile_annotations(f"MATCH (n) WITH n ORDER BY n.name LIMIT 50 WHERE {FILTER} RETURN n ORDER BY n.name SKIP $offset LIMIT $limit", {'qwen'})
    assert 'LIMIT 50' in plan.statement and 'SKIP' not in plan.statement
    assert plan.statement.index('__gm_filter_0_0') > plan.statement.index('RETURN')


@pytest.mark.parametrize('query', [
    QUERY.replace('AND', 'OR'), QUERY.replace(FILTER, f'NOT {FILTER}'),
    QUERY.replace('{keep BOOLEAN}', '{keep STRING}'),
    QUERY.replace('{keep BOOLEAN}', '{keep BOOLEAN} {reason STRING}'),
    QUERY.replace('RETURN n', 'WITH n RETURN n'),
    QUERY.replace('RETURN n', 'RETURN DISTINCT n'),
    QUERY.replace('RETURN n', 'RETURN collect(n)'),
    QUERY + ' UNION MATCH (n) RETURN n',
    QUERY + '; CREATE (x)',
    QUERY.replace('RETURN n', "SET n.name=llm('qwen','Name {{n.name}} {answer STRING}') RETURN n"),
    QUERY.replace('RETURN n', 'RETURN n AS __gm_filter_0_0'),
])
def test_unsupported_or_unsafe_filter_forms_fail_before_execution(query):
    with pytest.raises(AnalyticsError): compile_annotations(query, {'qwen'})


def prepare(workspace, source, monkeypatch, answers, *, annotation=False):
    a, b = driver_path(source).nodes
    records = [Record({'n': node, '__gm_filter_0_0': name, **({'__gm_input_0_0': name} if annotation else {})})
               for node, name in ((a, 'Ada'), (b, 'Ben'))]
    read_transaction(monkeypatch, records)
    monkeypatch.setattr('graphmine_agent.database_queries.execute_query', execute_query)
    monkeypatch.setattr('graphmine_agent.semantic_engine.live_supported', lambda: True)
    monkeypatch.setattr('graphmine_agent.semantic_engine.require_live_controls', lambda: None)
    calls = []
    def evaluate(runtime, graph, body, **kwargs):
        calls.append(body)
        values = answers[len(calls) - 1]
        return {'kind': 'table', 'value': {'rows': [{'gm_ri': i, 'gm_value': answer} for i, answer in enumerate(values)]},
                'usage': {'http_requests': 1}, 'steps': [{'model_alias': 'qwen'}], 'effective_settings': {}, 'engine': 'test-double'}
    monkeypatch.setattr('graphmine_agent.semantic_queries.evaluate', evaluate)
    return a, b, calls


def test_filter_precedes_limit_and_only_survivors_are_annotated(workspace, source, monkeypatch):
    _, _, calls = prepare(workspace, source, monkeypatch, [[False, True], ['kept summary']], annotation=True)
    query = QUERY.replace('RETURN n', "SET n.summary=llm('qwen','Describe {{n.name}} {answer STRING}') RETURN n")
    response = workspace.client.post('/api/database-sources/demo/queries', json={'statement': query, 'call_limit': 2})
    assert response.status_code == 201, response.text
    result = response.json()
    graph = json.loads(QueryPreviews(workspace.runtime).get(result['dataset']['id'], content=True)[1])
    assert result['row_count'] == 1 and result['filter_summary'] == {'candidates': 2, 'kept': 1, 'dropped': 1, 'returned': 1, 'skipped_by_window': 0}
    assert len(graph['vertices']) == 1 and graph['vertices'][0]['attributes']['name'] == 'Ben'
    assert graph['vertices'][0]['attributes']['summary'] == 'kept summary'
    assert calls[1]['parameters']['gm_rows'] == [{'ri': 0, 'i0': 'Ben'}]
    assert result['dataset']['source']['filters'][0]['prompt'] == 'Keep {{n.name}} {keep BOOLEAN}'
    assert len(result['dataset']['source']['lineage']['vertices']) == 1


def test_filter_and_annotation_share_one_http_budget(workspace, source, monkeypatch):
    _, _, calls = prepare(workspace, source, monkeypatch, [[False, True]], annotation=True)
    query = QUERY.replace('RETURN n', "SET n.summary=llm('qwen','Describe {{n.name}} {answer STRING}') RETURN n")
    response = workspace.client.post('/api/database-sources/demo/queries', json={'statement': query, 'call_limit': 1})
    assert response.status_code == 422, response.text
    assert response.json()['error']['code'] == 'semantic_call_limit'
    assert response.json()['error']['details']['usage']['http_requests'] == 1 and len(calls) == 1


@pytest.mark.parametrize('answers', [[None, True], ['true', True], [1, True], [True]])
def test_invalid_or_incomplete_answers_do_not_publish(workspace, source, monkeypatch, answers):
    prepare(workspace, source, monkeypatch, [answers])
    monkeypatch.setattr(QueryPreviews, 'store', lambda *a, **k: pytest.fail('published invalid answers'))
    response = workspace.client.post('/api/database-sources/demo/queries', json={'statement': QUERY})
    assert response.status_code == 422, response.text


def test_all_false_still_records_an_empty_snapshot_and_skips_annotations(workspace, source, monkeypatch):
    _, _, calls = prepare(workspace, source, monkeypatch, [[False, False]], annotation=True)
    query = QUERY.replace('RETURN n', "SET n.summary=llm('qwen','Describe {{n.name}} {answer STRING}') RETURN n")
    response = workspace.client.post('/api/database-sources/demo/queries', json={'statement': query})
    assert response.status_code == 201, response.text
    assert response.json()['dataset']['source']['filter_summary']['kept'] == 0
    assert response.json()['vertex_count'] == 0 and len(calls) == 1


def test_score_threshold_is_typed_and_applied_before_window(workspace, source, monkeypatch):
    prepare(workspace, source, monkeypatch, [[20, 80]])
    query = QUERY.replace(FILTER, "llm_score('qwen', 'Rate {{n.name}}') >= $minimum")
    response = workspace.client.post('/api/database-sources/demo/queries', json={'statement': query, 'parameters': {'minimum': 70}})
    assert response.status_code == 201, response.text
    assert response.json()['filter_summary']['kept'] == 1
    response = workspace.client.post('/api/database-sources/demo/queries', json={'statement': query, 'parameters': {'minimum': True}})
    assert response.status_code == 422


def test_configured_transaction_and_result_limits_reach_execution(workspace, source, monkeypatch):
    workspace.runtime.settings = replace(workspace.runtime.settings, query_timeout_seconds=17, query_result_bytes=1024)
    a = driver_path(source).nodes[0]
    tx = read_transaction(monkeypatch, [Record({'n': a})])
    monkeypatch.setattr('graphmine_agent.database_queries.execute_query', execute_query)
    response = workspace.client.post('/api/database-sources/demo/queries', json={'statement': 'MATCH (n) RETURN n'})
    assert response.status_code == 201, response.text
    assert tx.options['timeout'] == 17
    assert response.json()['dataset']['source']['query_limits']['result_bytes'] == 1024
    a._properties['text'] = 'x' * 2000
    response = workspace.client.post('/api/database-sources/demo/queries', json={'statement': 'MATCH (n) RETURN n'})
    assert response.status_code == 422 and response.json()['error']['code'] == 'resource_limit'


@pytest.mark.parametrize('threshold,confirmation', [(1, True), (2, False), (3, False)])
def test_candidate_guard_counts_before_calls_and_resumes_exact_rows(workspace, source, monkeypatch, threshold, confirmation):
    from test_database_jobs import submit, wait_job
    from graphmine_agent import admin_settings
    _, _, calls = prepare(workspace, source, monkeypatch, [[False, True]])
    admin_settings.save(workspace.runtime, {'GRAPHMINE_QUERY_CANDIDATE_CONFIRMATION_ROWS': threshold}, keys=admin_settings.CAPACITY_KEYS, target='capacity')
    job = submit(workspace, statement=QUERY, batch_size=1)
    if confirmation:
        waiting = wait_job(workspace.client, job['id'], 'awaiting_confirmation')
        assert calls == [] and waiting['progress']['message'] == '2 candidates, about 2 model requests'
        assert waiting['candidate_check']['model_inputs'] == 2
        # A waiting query releases the source and worker; ordinary reads still run.
        other = submit(workspace, key='ordinary', statement='MATCH (n) RETURN n')
        wait_job(workspace.client, other['id'])
        # A confirmation must never read Neo4j again, even if its data changed.
        monkeypatch.setattr('graphmine_agent.database_queries.execute_query', lambda *a, **k: pytest.fail('read twice'))
        endpoint = f"/api/database-jobs/{job['id']}/confirm-candidates"
        for invalid in ({}, {'confirm': False}, {'confirm': 'true'}, {'confirm': 1}):
            assert workspace.client.post(endpoint, json=invalid).status_code == 422
            assert calls == []
        assert workspace.client.post(endpoint, json={'confirm': True}).status_code == 202
        assert workspace.client.post(endpoint, json={'confirm': True}).status_code == 409
    wait_job(workspace.client, job['id'])
    result = workspace.client.get(f"/api/database-jobs/{job['id']}/result").json()
    details = result['dataset']['source']['candidate_check']
    assert details['candidate_rows'] == details['model_inputs'] == details['estimated_requests'] == 2
    assert details['threshold'] == threshold and details['confirmation_required'] == confirmation
    assert bool(details['confirmation']) == confirmation
    if confirmation:
        assert details['confirmation']['confirmed'] and details['confirmation']['job_id'] == job['id']
    assert len(calls) == 1 and result['row_count'] == 1


@pytest.mark.parametrize('action', ['cancel', 'expire', 'restart'])
def test_pending_candidates_never_call_model_after_discard(workspace, source, monkeypatch, action):
    from test_database_jobs import submit, wait_job
    from graphmine_agent.database_jobs import DatabaseJobs
    workspace.runtime.settings = replace(workspace.runtime.settings, query_candidate_confirmation_rows=1)
    _, _, calls = prepare(workspace, source, monkeypatch, [[True, True]])
    service = workspace.runtime.database_jobs
    job = submit(workspace, statement=QUERY)
    wait_job(workspace.client, job['id'], 'awaiting_confirmation')
    if action == 'cancel':
        assert workspace.client.delete(f"/api/database-jobs/{job['id']}").json()['status'] == 'cancelled'
    elif action == 'expire':
        with service.database._lock:
            service._continuations[job['id']] = (0, service._continuations[job['id']][1])
            service._expire_confirmations()
        wait_job(workspace.client, job['id'], 'interrupted')
    else:
        # A new process has durable metadata, but no captured read or permission to replay it.
        recovered = DatabaseJobs(workspace.runtime)
        recovered.recover()
        assert recovered.get(job['id'])['status'] == 'interrupted'
        service._continuations.clear()
    assert workspace.client.post(f"/api/database-jobs/{job['id']}/confirm-candidates", json={'confirm': True}).status_code in {404, 409}
    assert calls == [] and job['id'] not in service._continuations


def test_synchronous_candidate_guard_requires_async_confirmation(workspace, source, monkeypatch):
    workspace.runtime.settings = replace(workspace.runtime.settings, query_candidate_confirmation_rows=1)
    _, _, calls = prepare(workspace, source, monkeypatch, [[True, True]])
    response = workspace.client.post('/api/database-sources/demo/queries', json={'statement': QUERY})
    assert response.status_code == 409, response.text
    error = response.json()['error']
    assert error['code'] == 'candidate_confirmation_required' and error['details']['candidate_rows'] == 2
    assert 'database job' in error['message'] and calls == []


def test_candidate_confirmation_is_owner_scoped(workspace, source, monkeypatch):
    from types import SimpleNamespace
    from graphmine_agent.database import RecordNotFound
    from graphmine_agent.identity import identity_scope
    from test_database_jobs import submit, wait_job
    workspace.runtime.settings = replace(workspace.runtime.settings, query_candidate_confirmation_rows=1)
    _, _, calls = prepare(workspace, source, monkeypatch, [[True, True]])
    job = submit(workspace, statement=QUERY)
    wait_job(workspace.client, job['id'], 'awaiting_confirmation')
    with identity_scope(SimpleNamespace(user_id='another-owner')):
        with pytest.raises(RecordNotFound):
            workspace.runtime.database_jobs.confirm_candidates(job['id'])
    assert calls == []
    assert workspace.client.get(f"/api/database-jobs/{job['id']}").json()['status'] == 'awaiting_confirmation'


def test_real_retry_and_annotation_spend_one_shared_query_budget(workspace, source, monkeypatch, native_engine):
    from semantic_provider_fixture import provider
    from test_semantic_live import request_rows
    def answer(number, body):
        rows = request_rows(body)
        return {'results': [{'id': r['id'], 'keep': None if number == 1 and i == len(rows) - 1 else True}
                            for i, r in enumerate(rows)]}
    a, b = driver_path(source).nodes
    read_transaction(monkeypatch, [Record({'n': n, '__gm_filter_0_0': name, '__gm_input_0_0': name}) for n, name in [(a, 'Ada'), (b, 'Ben')]])
    monkeypatch.setattr('graphmine_agent.database_queries.execute_query', execute_query)
    monkeypatch.setattr(QueryPreviews, 'store', lambda *a, **k: pytest.fail('published after exhausted retry budget'))
    with provider(answer=answer) as (url, calls):
        workspace.runtime.settings = replace(workspace.runtime.settings, semantic_mode='live', llm_base_url=url, llm_model='fixture-model')
        query = QUERY.replace('RETURN n', "SET n.summary=llm('qwen','Describe {{n.name}} {answer STRING}') RETURN n")
        response = workspace.client.post('/api/database-sources/demo/queries', json={'statement': query, 'call_limit': 2, 'reuse_answers': False})
    assert response.status_code == 422, response.text
    error = response.json()['error']
    assert error['code'] == 'semantic_call_limit'
    assert error['details']['usage']['retry_requests'] == 1
    assert error['details']['usage']['http_requests'] == len(calls) == 2
    assert len(request_rows(calls[1]['body'])) == 1
