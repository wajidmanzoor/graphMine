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
