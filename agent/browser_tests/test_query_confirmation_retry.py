"""Real browser, API, native engine and controlled malformed model answers."""
import json
import re

import pytest
from neo4j import Record
from neo4j.graph import Graph, Node

from agent.browser_tests.test_semantic_refinement import (  # noqa: F401
    fake_binary, base_settings, settings, browser_app, native_engine, query_page, pw, run,
)
from agent.tests.semantic_provider_fixture import provider
from agent.tests.test_database_query_projection import read_transaction

FILTER_QUERY = "MATCH (n:Review) WHERE llm('qwen','Keep {{n.text}} {keep BOOLEAN}') RETURN n LIMIT 1"


@pytest.fixture
def model_server(request):
    mode = getattr(request, 'param', 'valid')
    def answer(number, body):
        rows = json.JSONDecoder().raw_decode(body['messages'][-1]['content'].split('Rows:\n', 1)[1])[0]
        results = [{'id': r['id'], 'keep': True, 'answer': 'summary'} for r in rows]
        if mode == 'failure' or mode in {'success', 'budget'} and number == 1:
            results[-1].update(keep=None, answer=None)
        return {'results': results}
    with provider(answer=answer) as value:
        yield value


def filter_rows(monkeypatch):
    graph = Graph()
    nodes = [Node(graph, f'r{i}', i, {'Review'}, {'text': name}) for i, name in enumerate(['Good food', 'Friendly service'])]
    read_transaction(monkeypatch, [Record({'n': n, '__gm_filter_0_0': n['text']}) for n in nodes])


def set_threshold(page, base, value):
    response = page.request.patch(base + '/api/admin/capacity', data={
        'values': {'GRAPHMINE_QUERY_CANDIDATE_CONFIRMATION_ROWS': value}, 'confirm': True},
        headers={'X-GraphMine-Request': '1'})
    assert response.ok, response.text()


@pytest.mark.parametrize('threshold', [1, 2])
def test_browser_candidate_threshold_and_explicit_confirmation(query_page, monkeypatch, threshold):
    page, base, calls, _ = query_page
    filter_rows(monkeypatch)
    set_threshold(page, base, threshold)
    page.locator('#cypher-editor').fill(FILTER_QUERY)
    if threshold == 1:
        page.locator('#preview-cypher').click()
        pw.expect(page.locator('#confirm-query-candidates')).to_be_visible()
        pw.expect(page.locator('#database-job-status')).to_contain_text('2 candidates, about 1 model requests')
        assert calls == []
        # The owner can cancel before any model call and start again.
        page.locator('#cancel-database-job').click()
        pw.expect(page.locator('#preview-cypher')).to_be_enabled()
        assert calls == []
        page.locator('#preview-cypher').click()
        pw.expect(page.locator('#confirm-query-candidates')).to_be_visible()
        with page.expect_response(re.compile(r'/api/database-jobs/[^/]+/result$'), timeout=30000) as response:
            page.locator('#confirm-query-candidates').click()
        result = response.value.json()
    else:
        result = run(page)
    assert len(calls) == 1 and result['row_count'] == 1
    check = result['dataset']['source']['candidate_check']
    assert check['candidate_rows'] == 2 and bool(check['confirmation']) == (threshold == 1)
    pw.expect(page.locator('#confirm-query-candidates')).to_be_hidden()
    pw.expect(page.locator('#query-candidate-count')).to_contain_text('2 candidates, about 1 model requests')


@pytest.mark.parametrize('model_server', ['success', 'failure', 'budget'], indirect=True)
def test_browser_retry_success_failure_and_shared_budget(query_page, model_server, monkeypatch, request):
    page, base, calls, _ = query_page
    mode = request.node.callspec.params['model_server']
    filter_rows(monkeypatch)
    page.locator('#cypher-editor').fill(FILTER_QUERY)
    if mode == 'budget':
        page.locator('#open-query-models').click()
        page.get_by_label('Maximum HTTP requests per query', exact=True).fill('1')
        page.get_by_role('button', name='Apply query settings', exact=True).click()
    if mode == 'success':
        result = run(page)
        assert result['usage']['retry_requests'] == result['usage']['retry_rows'] == 1
        assert result['usage']['http_requests'] == len(calls) == 2
        assert result['dataset']['source']['usage']['retry_requests'] == 1
        pw.expect(page.locator('#database-query-status')).to_contain_text('1 retry requests')
        return
    page.locator('#preview-cypher').click()
    pw.expect(page.locator('#database-query-status')).to_contain_text(re.compile('[Nn]o result was published'), timeout=30000)
    pw.expect(page.locator('#preview-cypher')).to_be_enabled()
    assert len(calls) == (1 if mode == 'budget' else 2)
    response = page.request.get(base + '/api/database-jobs?source_id=demo')
    assert response.ok
    pw.expect(page.locator('#save-query-snapshot')).to_be_disabled()
    pw.expect(page.locator('.semantic-progress')).to_contain_text(f"Retry requests: {0 if mode == 'budget' else 1}")
