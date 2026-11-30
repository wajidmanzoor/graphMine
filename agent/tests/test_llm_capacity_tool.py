"""Offline checks for streaming capacity measurements and server metric deltas."""

import asyncio
import json
from types import SimpleNamespace

import httpx

from tools import measure_llm_capacity as capacity


class TokenStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n'
        await asyncio.sleep(.015)
        yield b'data: {"choices":[{"delta":{"content":"Answer"}}]}\n\n'
        yield b'data: [DONE]\n\n'


def options(**overrides):
    return SimpleNamespace(**({'base_url': 'https://model.example.invalid/v1', 'metrics_url': None,
        'model': 'fixture', 'api_key': 'synthetic-private-test-key', 'priority': True,
        'batches': 2, 'chats': 2, 'rounds': 2, 'batch_size': 2, 'input_words': 10,
        'chat_input_words': 20, 'max_tokens': 64, 'timeout': 2, 'sample_interval': .005,
        'max_num_seqs': 4} | overrides))


def test_capacity_stream_ttft_throughput_metric_deltas_and_no_key_disclosure():
    seen = []
    async def handle(request):
        assert request.headers['authorization'] == 'Bearer synthetic-private-test-key'
        if request.url.path == '/metrics':
            count = len(seen)
            return httpx.Response(200, text=f'''vllm:kv_cache_usage_perc{{model_name="fixture",engine="0"}} 0.5
vllm:kv_cache_usage_perc{{model_name="fixture",engine="1"}} 0.3
vllm:num_preemptions_total{{model_name="fixture"}} {10 + count}
vllm:request_queue_time_seconds_sum{{model_name="fixture"}} {count / 4}
vllm:request_queue_time_seconds_count{{model_name="fixture"}} {count}
vllm:request_queue_time_seconds_bucket{{model_name="fixture",le="0.5"}} {count}
vllm:request_queue_time_seconds_bucket{{model_name="fixture",le="+Inf"}} {count}
''')
        body = json.loads(request.content)
        seen.append(body)
        assert body['temperature'] == 0 and not body['chat_template_kwargs']['enable_thinking']
        if body.get('stream'):
            assert body['priority'] == 0
            return httpx.Response(200, stream=TokenStream())
        assert body['priority'] == 5 and body['response_format']['json_schema']['strict']
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps({'results': [{'id': 0, 'keep': True}, {'id': 1, 'keep': False}]})}}]})
    report = asyncio.run(capacity.measure(options(), transport=httpx.MockTransport(handle)))
    assert len(seen) == 8 and not report['errors'] and not report['metric_errors']
    assert report['chat_ttft_seconds']['samples'] == 4
    assert report['chat_ttft_seconds']['p50'] >= .015
    assert report['batch_throughput']['completed_batches'] == 4
    assert report['batch_throughput']['inputs_per_second'] > 0
    metrics = report['server_metrics']
    assert metrics['preemptions'] == 8 and metrics['kv_cache_fraction']['peak'] == .5
    assert metrics['queue_wait_seconds']['mean'] == .25
    assert metrics['queue_wait_seconds']['p95_approx'] == .475
    raw = json.dumps(report)
    assert 'synthetic-private-test-key' not in raw and 'model.example.invalid' not in raw


def test_capacity_priority_disabled_errors_and_missing_metrics_are_explicit():
    async def handle(request):
        if request.url.host == 'metrics.example.invalid':
            assert 'authorization' not in request.headers
            return httpx.Response(200, text='# No usable metrics\n')
        assert 'priority' not in json.loads(request.content)
        return httpx.Response(503, text='synthetic-private-test-key must never enter reports')
    report = asyncio.run(capacity.measure(options(priority=False, metrics_url='https://metrics.example.invalid/metrics'), transport=httpx.MockTransport(handle)))
    assert report['errors'] == {'http_503': 8}
    assert report['chat_ttft_seconds']['p50'] is None
    assert not report['server_metrics']['available'] and report['server_metrics']['preemptions'] is None
    assert 'synthetic-private-test-key' not in json.dumps(report)


def test_metric_counter_reset_is_not_reported_as_zero_preemptions():
    before = capacity.parse_metrics('vllm:num_preemptions_total 7\nvllm:request_queue_time_seconds_count 5\nvllm:request_queue_time_seconds_sum 2')
    after = capacity.parse_metrics('vllm:num_preemptions_total 1\nvllm:request_queue_time_seconds_count 1\nvllm:request_queue_time_seconds_sum 0.1')
    result = capacity.metrics_summary([before, after])
    assert result['preemptions'] is None and len(result['counter_resets']) == 3
    assert result['queue_wait_seconds']['mean'] is None

