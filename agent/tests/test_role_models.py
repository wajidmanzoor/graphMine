"""Configured role adapters reach the transport and never fall back on failure."""

from dataclasses import replace
import json
from types import SimpleNamespace

import httpx
import pytest

from graphmine_agent.analytics_planning import AnalyticsPlanner, plan_schema
from graphmine_agent.analytics_answers import compose_sources
from graphmine_agent.answer_grounding import Evidence
from graphmine_agent.errors import AnalyticsError


def configured(settings):
    return replace(settings, llm_enabled=True, llm_base_url='http://model.test/v1',
                   llm_router_model='router-v2', llm_planner_model='planner-v2',
                   llm_analyst_model='analyst-v2', llm_require_role_adapters=True,
                   llm_priority_enabled=True)


def transport(monkeypatch, reply):
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(reply), **kwargs))


@pytest.mark.asyncio
@pytest.mark.parametrize('stage,model', [('family', 'router-v2'), ('plan', 'planner-v2'), ('clarify', None)])
async def test_actual_planning_transport_selects_role(settings, monkeypatch, stage, model):
    settings = configured(settings)
    calls = []
    answer = {'status': 'needs_information', 'message': 'Which input?', 'plan': None, 'choices': []} if stage == 'plan' else {'message': 'Which input?'}
    def reply(request):
        body = json.loads(request.content); calls.append(body)
        return httpx.Response(200, json={'model': body['model'], 'choices': [{'message': {'content': json.dumps(answer)}}]})
    transport(monkeypatch, reply)
    planner = AnalyticsPlanner(settings, SimpleNamespace(llm_power=None, database=SimpleNamespace(capture=None)), None)
    schema = plan_schema([], ['main'], 'cpu') if stage == 'plan' else {'type': 'object', 'properties': {'message': {'type': 'string'}}, 'required': ['message']}
    await planner._generate(stage, {'question': 'Which input?', 'task': 'word_question'}, schema)
    assert calls[0]['model'] == (model or settings.llm_model)
    assert calls[0]['priority'] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('unavailable', [False, True])
async def test_analyst_is_used_even_for_a_valid_routing_draft(settings, monkeypatch, unavailable):
    settings = configured(settings)
    evidence = Evidence('turn').record('calculation', [{'id': 'f1', 'kind': 'fact', 'ref': {}, 'text': 'There are 2 groups.'}])
    draft = {'text': '{{f1}}', 'source_ids': ['f1']}
    calls = []
    def reply(request):
        body = json.loads(request.content); calls.append(body)
        return httpx.Response(503 if unavailable else 200, json={'model': body['model'], 'choices': [{'message': {'content': json.dumps(draft)}}]})
    transport(monkeypatch, reply)
    if unavailable:
        with pytest.raises(AnalyticsError, match='configured analyst adapter'):
            await compose_sources(settings, 'How many groups?', evidence, first=draft, data_answer=True)
    else:
        answer = await compose_sources(settings, 'How many groups?', evidence, first=draft, data_answer=True)
        assert answer['model_provenance']['served_model'] == 'analyst-v2'
    assert len(calls) == 1 and calls[0]['model'] == 'analyst-v2' and calls[0]['priority'] == 1


def test_strict_roles_refuse_missing_configuration_and_legacy_coexists(settings):
    with pytest.raises(ValueError, match='Strict adapter'):
        replace(settings, llm_require_role_adapters=True)
    value = replace(configured(settings), llm_router_model=None, llm_require_role_adapters=False,
                    llm_route_base_url='http://legacy.test', llm_route_allow_expanded_catalog=True)
    assert value.routing_adapter_active and value.dual_adapters_active
