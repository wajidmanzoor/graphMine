"""Natural definitions keep citation identity, semantic review and data boundaries."""

from dataclasses import replace
import json

import httpx
import pytest

from graphmine_agent.analytics_answers import compose_sources
from graphmine_agent.answer_grounding import Evidence


def definitions():
    return Evidence('current').record('reply_sources', [{
        'id': 'doc.cliques', 'kind': 'doc', 'ref': 'catalog/agent_concepts.json#clique-terms',
        'title': 'Maximal and maximum cliques',
        'text': 'Every pair of vertices in a clique is connected. A maximal clique cannot be extended by adding another vertex. A maximum clique has the largest size of any clique in the graph.'}])


def transport(monkeypatch, responses):
    calls = []
    def reply(request):
        payload = json.loads(request.content); calls.append(payload)
        response = responses.pop(0)
        return httpx.Response(200, json={'model': 'analyst-test', 'choices': [{'finish_reason': 'stop',
            'message': {'content': json.dumps(response)}}], 'usage': {'total_tokens': 20}})
    original = httpx.AsyncClient
    monkeypatch.setattr('graphmine_agent.concept_answers.httpx.AsyncClient', lambda **kw: original(transport=httpx.MockTransport(reply), **kw))
    return calls


async def test_natural_definition_and_hypothetical_example_are_reviewed(settings, monkeypatch):
    text = ('Think of a hypothetical group whose members are all connected to one another. '
            'It is maximal when no additional vertex can join while preserving all those connections. '
            'Another maximal clique can still be larger.')
    calls = transport(monkeypatch, [{'text': text, 'source_ids': ['doc.cliques']}, {'supported': True, 'reason': ''}])
    stages = []
    answer = await compose_sources(replace(settings, llm_enabled=True), 'What is a maximal clique?', definitions(),
                                   on_start=lambda **row: stages.append(row['stage']))
    assert answer['text'] == text and answer['source'] == 'model'
    assert answer['grounding']['method'] == 'model_reviewed_paraphrase'
    assert answer['grounding']['model_calls'] == 2
    assert stages == ['answer', 'concept_review']
    assert 'own words' in calls[0]['messages'][0]['content']
    assert all(call['temperature'] == 0 and call['chat_template_kwargs']['enable_thinking'] is False for call in calls)
    assert calls[1]['response_format']['json_schema']['name'] == 'ConceptReview'
    assert answer['citations'][0]['ref'].endswith('#clique-terms')


async def test_maximal_maximum_confusion_is_repaired_before_display(settings, monkeypatch):
    wrong = {'text': 'A maximal clique is always the largest clique in the graph.', 'source_ids': ['doc.cliques']}
    right = {'text': 'A maximal clique cannot be extended by adding another vertex.', 'source_ids': ['doc.cliques']}
    calls = transport(monkeypatch, [wrong, {'supported': False, 'reason': 'Maximal does not mean largest.'}, right])
    answer = await compose_sources(replace(settings, llm_enabled=True), 'Explain maximal clique.', definitions())
    assert answer['text'] == right['text'] and 'always the largest' not in answer['text']
    assert answer['grounding']['attempts'] == 2 and len(calls) == 3
    assert 'Maximal does not mean largest' in calls[2]['messages'][1]['content']


async def test_repeated_unsupported_claims_fall_back_to_verified_definition(settings, monkeypatch):
    wrong = {'text': 'Your Yelp graph contains 99 maximal cliques.', 'source_ids': ['doc.cliques']}
    reject = {'supported': False, 'reason': 'The sources contain no computed results.'}
    calls = transport(monkeypatch, [wrong, reject, wrong, reject])
    answer = await compose_sources(replace(settings, llm_enabled=True), 'What is a clique?', definitions())
    assert answer['source'] == 'facts' and answer['grounding']['fallback']
    assert '99' not in answer['text'] and len(calls) == 4


async def test_unknown_citations_are_rejected_without_review(settings, monkeypatch):
    bad = {'text': 'A new claim.', 'source_ids': ['invented']}
    calls = transport(monkeypatch, [bad, bad])
    answer = await compose_sources(replace(settings, llm_enabled=True), 'Explain.', definitions())
    assert answer['grounding']['fallback'] and len(calls) == 2


def test_concept_reference_validation_cannot_accept_graph_facts_or_old_turn():
    ledger = definitions(); reply = ledger.facts()
    assert not ledger.concept_references(reply)
    ledger.sources['doc.cliques']['turn_id'] = 'old'
    assert ledger.concept_references(reply)
    ledger = Evidence('current').record('result', [{'id': 'f', 'kind': 'fact', 'ref': 'workflow:x', 'text': 'There are 9 groups.'}])
    assert ledger.concept_references(ledger.facts())
