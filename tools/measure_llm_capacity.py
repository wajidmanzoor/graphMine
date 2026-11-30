#!/usr/bin/env python3
"""Measure a configured vLLM endpoint; never start/reconfigure a server or log keys."""

import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import time
from urllib.parse import urlsplit, urlunsplit

import httpx

QUEUE = 'vllm:request_queue_time_seconds'
KV = ('vllm:kv_cache_usage_perc', 'vllm:gpu_cache_usage_perc')
PREEMPTIONS = ('vllm:num_preemptions_total', 'vllm:request_num_preemptions_sum')
METRICS = {*KV, *PREEMPTIONS, QUEUE + '_sum', QUEUE + '_count', QUEUE + '_bucket',
           'vllm:num_requests_waiting', 'vllm:num_requests_running'}
SAMPLE = re.compile(r'^(vllm:[a-z_]+)(?:\{(.*)\})?\s+([^\s]+)(?:\s+\S+)?$')


def endpoint(value):
    parts = urlsplit(value)
    if parts.scheme not in {'http', 'https'} or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError('Use an HTTP(S) endpoint without credentials, query or fragment')
    return value.rstrip('/')


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    low = math.floor(index)
    return ordered[low] + (ordered[math.ceil(index)] - ordered[low]) * (index - low)


def parse_metrics(text):
    values, buckets = {}, {}
    for line in text.splitlines():
        match = SAMPLE.match(line)
        if not match or match[1] not in METRICS:
            continue
        name, labels, raw = match.groups()
        value = float(raw)
        if not math.isfinite(value):
            continue
        if name == QUEUE + '_bucket':
            boundary = re.search(r'(?:^|,)\s*le="([^"]+)"', labels or '')
            if boundary:
                bound = boundary[1]
                buckets[bound] = buckets.get(bound, 0) + value
        elif name in KV:
            values[name] = max(values.get(name, 0), value)  # busiest engine, not a sum of fractions
        else:
            values[name] = values.get(name, 0) + value
    return {'values': values, 'queue_buckets': buckets}


def metrics_summary(samples):
    if not samples:
        return {'available': False, 'missing': ['queue wait', 'KV cache', 'preemptions']}
    first, last = samples[0]['values'], samples[-1]['values']
    resets = []
    def delta(name):
        if name not in first or name not in last:
            return None
        value = last[name] - first[name]
        if value < 0:
            resets.append(name)
            return None
        return value
    count, total = delta(QUEUE + '_count'), delta(QUEUE + '_sum')
    buckets = []
    for bound, value in samples[-1]['queue_buckets'].items():
        old = samples[0]['queue_buckets'].get(bound)
        if old is not None and value >= old:
            buckets.append((float(bound), value - old))
    def quantile(fraction):
        if not count or not buckets:
            return None
        target, previous_bound, previous_count = count * fraction, 0, 0
        for bound, cumulative in sorted(buckets):
            if cumulative >= target:
                if not math.isfinite(bound) or cumulative == previous_count:
                    return None
                return previous_bound + (bound - previous_bound) * (target - previous_count) / (cumulative - previous_count)
            previous_bound, previous_count = bound, cumulative
        return None
    kv_name = next((name for name in KV if any(name in s['values'] for s in samples)), None)
    preemption_name = next((name for name in PREEMPTIONS if name in first and name in last), None)
    kv = [s['values'][kv_name] for s in samples if kv_name in s['values']] if kv_name else []
    preemptions = delta(preemption_name) if preemption_name else None
    missing = [name for name, present in [('queue wait', count is not None and total is not None),
               ('KV cache', bool(kv)), ('preemptions', preemptions is not None)] if not present]
    return {'available': not missing, 'scope': 'All traffic on the metrics endpoint during this interval.',
            'missing': missing, 'counter_resets': resets,
            'queue_wait_seconds': {'count': count, 'mean': total / count if count and total is not None else None,
                                   'p50_approx': quantile(.5), 'p95_approx': quantile(.95)},
            'kv_cache_fraction': {'metric': kv_name, 'peak': max(kv) if kv else None,
                                  'sample_mean': sum(kv) / len(kv) if kv else None},
            'preemptions': preemptions, 'preemption_metric': preemption_name,
            'waiting_peak': max((s['values'].get('vllm:num_requests_waiting', 0) for s in samples), default=0)}


def payload(options, kind, sequence):
    body = {'model': options.model, 'temperature': 0, 'max_tokens': options.max_tokens,
            'chat_template_kwargs': {'enable_thinking': False}}
    if options.priority:
        body['priority'] = 5 if kind == 'batch' else 0
    if kind == 'batch':
        rows = [{'id': i, 'text': f'Sample {sequence}, review {i}. ' + ('The food was fresh and service was friendly. ' * (options.input_words // 9 + 1))}
                for i in range(options.batch_size)]
        item = {'type': 'object', 'properties': {'id': {'type': 'integer'}, 'keep': {'type': 'boolean'}},
                'required': ['id', 'keep'], 'additionalProperties': False}
        schema = {'type': 'object', 'properties': {'results': {'type': 'array', 'items': item,
                  'minItems': options.batch_size, 'maxItems': options.batch_size}},
                  'required': ['results'], 'additionalProperties': False}
        body.update(response_format={'type': 'json_schema', 'json_schema': {'name': 'capacity_batch', 'strict': True, 'schema': schema}},
                    messages=[{'role': 'system', 'content': 'Classify every review as positive (keep true) or negative (keep false). Preserve each id.'},
                              {'role': 'user', 'content': json.dumps(rows)}])
    else:
        body.update(stream=True, stream_options={'include_usage': True}, messages=[
            {'role': 'system', 'content': 'Answer the question concisely using the supplied graph description.'},
            {'role': 'user', 'content': f'Question {sequence}: Which businesses have the strongest support from reviewers?\n' +
             ('Reviewers connect to businesses through positive or negative reviews. ' * (options.chat_input_words // 11 + 1))}])
    return body


def validate_batch(data, size):
    rows = json.loads(data['choices'][0]['message']['content'])['results']
    if (not isinstance(rows, list) or len(rows) != size or
        any(type(r) is not dict or set(r) != {'id', 'keep'} or type(r['id']) is not int or type(r['keep']) is not bool for r in rows)
        or {r['id'] for r in rows} != set(range(size))):
        raise ValueError('Invalid structured batch')


async def measure_request(client, options, kind, sequence):
    start, first_token, usage = time.perf_counter(), None, {}
    result = {'kind': kind, 'sequence': sequence, 'ok': False}
    try:
        async with asyncio.timeout(options.timeout):
            if kind == 'batch':
                response = await client.post(options.base_url + '/chat/completions', json=payload(options, kind, sequence))
                response.raise_for_status()
                data = response.json()
                validate_batch(data, options.batch_size)
                usage = data.get('usage') or {}
            else:
                finished = False
                async with client.stream('POST', options.base_url + '/chat/completions', json=payload(options, kind, sequence)) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line.startswith('data:'):
                            continue
                        raw = line[5:].strip()
                        if raw == '[DONE]':
                            finished = True
                            break
                        event = json.loads(raw)
                        if event.get('error'):
                            raise ValueError('Stream reported an error')
                        usage = event.get('usage') or usage
                        if first_token is None and any(c.get('delta', {}).get('content') for c in event.get('choices', [])):
                            first_token = time.perf_counter() - start
                if first_token is None or not finished:
                    raise ValueError('Incomplete token stream')
            result['ok'] = True
    except httpx.HTTPStatusError as error:
        result['error'] = f'http_{error.response.status_code}'
    except (TimeoutError, httpx.TimeoutException):
        result['error'] = 'timeout'
    except httpx.HTTPError:
        result['error'] = 'transport_error'
    except (ValueError, KeyError, IndexError, TypeError):
        result['error'] = 'malformed_response'
    # Store only counters, never response text, prompts, endpoint addresses or keys.
    usage = usage if isinstance(usage, dict) else {}
    result.update(elapsed_seconds=time.perf_counter() - start, ttft_seconds=first_token,
                  usage={key: value for key, value in usage.items() if key in {'prompt_tokens', 'completion_tokens', 'total_tokens'} and type(value) is int})
    return result


async def measure(options, *, transport=None):
    headers = {'Authorization': f'Bearer {options.api_key}'} if options.api_key else {}
    parts = urlsplit(options.base_url)
    metrics_url = options.metrics_url or urlunsplit((parts.scheme, parts.netloc, '/metrics', '', ''))
    # Never forward the model credential to a different metrics origin.
    metrics_headers = headers if urlsplit(metrics_url)[:2] == parts[:2] else {}
    limits = httpx.Limits(max_connections=options.batches + options.chats + 2, max_keepalive_connections=options.batches + options.chats + 2)
    samples, scrape_errors, results = [], [], []
    async with httpx.AsyncClient(headers=headers, limits=limits, timeout=options.timeout, trust_env=False, transport=transport) as client, \
            httpx.AsyncClient(headers=metrics_headers, timeout=min(options.timeout, 10), trust_env=False, transport=transport) as metrics_client:
        async def scrape():
            try:
                response = await metrics_client.get(metrics_url)
                response.raise_for_status()
                samples.append({'elapsed_seconds': time.perf_counter() - started, **parse_metrics(response.text)})
            except (httpx.HTTPError, ValueError):
                scrape_errors.append('metrics_unavailable_or_invalid')
        done = asyncio.Event()
        async def monitor():
            while not done.is_set():
                try:
                    await asyncio.wait_for(done.wait(), options.sample_interval)
                except TimeoutError:
                    await scrape()
        async def worker(kind, number):
            for iteration in range(options.rounds):
                results.append(await measure_request(client, options, kind, f'{number}-{iteration}'))
        started = time.perf_counter()
        await scrape()
        traffic_start = time.perf_counter()
        monitoring = asyncio.create_task(monitor())
        try:
            await asyncio.gather(*(worker('batch', n) for n in range(options.batches)), *(worker('chat', n) for n in range(options.chats)))
        finally:
            elapsed = time.perf_counter() - traffic_start
            done.set()
            await monitoring
            await scrape()
    chats = [r['ttft_seconds'] for r in results if r['kind'] == 'chat' and r['ok']]
    batches = [r for r in results if r['kind'] == 'batch' and r['ok']]
    return {'created_at': datetime.now(timezone.utc).isoformat(), 'model': options.model,
            'configuration': {k: getattr(options, k) for k in ('batches', 'chats', 'rounds', 'batch_size', 'input_words', 'chat_input_words', 'max_tokens', 'priority', 'max_num_seqs')},
            'configuration_note': 'max_num_seqs is operator-supplied metadata; this tool never changes server settings.',
            'elapsed_seconds': elapsed, 'chat_ttft_seconds': {'samples': len(chats), 'p50': percentile(chats, .5), 'p95': percentile(chats, .95)},
            'batch_throughput': {'completed_batches': len(batches), 'batches_per_second': len(batches) / elapsed,
                                 'inputs_per_second': len(batches) * options.batch_size / elapsed},
            'errors': dict(Counter(r['error'] for r in results if not r['ok'])),
            'server_metrics': metrics_summary(samples), 'metric_errors': dict(Counter(scrape_errors)),
            'metric_samples': samples, 'requests': results}


def main():
    from graphmine_agent.config import Settings
    settings = Settings.from_env(Path(__file__).resolve().parents[1])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default=settings.llm_base_url)
    parser.add_argument('--metrics-url')
    parser.add_argument('--model', default=settings.llm_model)
    parser.add_argument('--batches', type=int, default=8, help='Concurrent semantic batch workers')
    parser.add_argument('--chats', type=int, default=2, help='Concurrent streaming chat workers')
    parser.add_argument('--rounds', type=int, default=20, help='Requests per worker')
    parser.add_argument('--batch-size', type=int, default=16)
    parser.add_argument('--input-words', type=int, default=256, help='Approximate synthetic words per annotation input')
    parser.add_argument('--chat-input-words', type=int, default=3000)
    parser.add_argument('--max-tokens', type=int, default=512)
    parser.add_argument('--timeout', type=float, default=300)
    parser.add_argument('--sample-interval', type=float, default=1)
    parser.add_argument('--max-num-seqs', type=int, default=settings.llm_max_num_seqs, help='Label only: configured server value')
    parser.add_argument('--output', type=Path, required=True)
    options = parser.parse_args()
    options.api_key, options.priority = settings.llm_api_key, settings.llm_priority_enabled
    for key in ('batches', 'chats', 'rounds', 'batch_size', 'input_words', 'chat_input_words', 'max_tokens', 'max_num_seqs'):
        if not 1 <= getattr(options, key) <= 10000:
            parser.error(f'--{key.replace("_", "-")} must be between 1 and 10000')
    if options.batches + options.chats > 128 or options.batch_size > 128 or not 0 < options.sample_interval <= 60 or not 0 < options.timeout <= 3600:
        parser.error('Use at most 128 workers/inputs per batch, a 0–60s sample interval and a 0–3600s timeout')
    try:
        options.base_url = endpoint(options.base_url)
        if options.metrics_url:
            options.metrics_url = endpoint(options.metrics_url)
    except ValueError as error:
        parser.error(str(error))
    if options.output.exists():
        parser.error('The output file already exists; choose a new report filename')
    report = asyncio.run(measure(options))
    options.output.parent.mkdir(parents=True, exist_ok=True)
    with options.output.open('x') as stream:
        stream.write(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print(json.dumps({key: report[key] for key in ('chat_ttft_seconds', 'batch_throughput', 'errors', 'server_metrics', 'metric_errors')}, indent=2))
    return int(bool(report['errors'] or report['metric_errors'] or not report['server_metrics']['available']))


if __name__ == '__main__':
    raise SystemExit(main())
