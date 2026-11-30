# Measure vLLM capacity

`tools/measure_llm_capacity.py` sends synthetic annotation batches and streaming
chat requests directly to the configured vLLM endpoint. It does not start,
restart, or change a server. Run it only during an owner-arranged measurement
window. It measures vLLM scheduling; GraphMine's account admission, reserved
chat slots, answer store and database reads are outside this direct test.

Use the agent Python environment (`pip install -e 'agent[databases]'`). Supply the
server configuration through the usual `GRAPHMINE_LLM_BASE_URL`,
`GRAPHMINE_LLM_MODEL` and optional `GRAPHMINE_LLM_API_KEY` environment variables.
Use private environment files for real addresses and credentials. The tool omits
addresses, keys, prompts and model response text from reports. If metrics use a
separate origin, the model credential is not forwarded there.

The owner should start a **separate test server** using the same model, GPU,
context limit and cache dtype for each comparison. Launch it with `vllm serve`
using `--max-num-seqs 4` or `--max-num-seqs 8`; priority-on trials also require
`--scheduling-policy priority`, and priority-off trials use `--scheduling-policy fcfs`.
Keep its GPU, port, environment and data paths isolated from the production
service. The production wrapper loads private environment and admin overrides,
so it is not a standalone benchmark launcher. Warm the test server consistently before
each measured run; archive its startup configuration privately.

| Test server slots | Priority scheduling | Client environment | Output example |
| --- | --- | --- | --- |
| 4 | off | `GRAPHMINE_LLM_PRIORITY_ENABLED=0` | `seqs4-priority0.json` |
| 8 | off | `GRAPHMINE_LLM_PRIORITY_ENABLED=0` | `seqs8-priority0.json` |
| 4 | on | `GRAPHMINE_LLM_PRIORITY_ENABLED=1` | `seqs4-priority1.json` |
| 8 | on | `GRAPHMINE_LLM_PRIORITY_ENABLED=1` | `seqs8-priority1.json` |

After each corresponding test-server configuration is running, use:

```bash
# Example for the 4-slot test server with priority enabled:
GRAPHMINE_LLM_PRIORITY_ENABLED=1 .venv-semantic/bin/python tools/measure_llm_capacity.py \
  --max-num-seqs 4 --batches 8 --chats 2 --rounds 20 --batch-size 16 \
  --output ../graphmine-data/capacity/seqs4-priority1.json
```

Repeat with the other three rows. `--max-num-seqs` records the operator's label;
it does **not** configure or verify the running server. Priority-on requests use
0 for chat and 5 for batches; priority-off requests omit the field. No retry or
priority downgrade hides errors. Both request types use temperature 0 and
thinking off. Batches require strict JSON and validate every returned input.

Each of the N batch workers and M chat workers runs `--rounds` sequential
requests, with all workers starting together. The defaults generate roughly
4,096 words per 16-input batch and 3,000 words per chat prompt. Adjust
`--input-words`, `--chat-input-words` and `--max-tokens` to match actual workload
lengths; report token counts are the provider's measured usage when available.
Inspect these counts before treating synthetic timings as representative.

The JSON report records:

- Chat time to first **content** token p50/p95, including HTTP and server queue
  time. Empty role/usage events do not count as a token. Incomplete streams and
  failed requests are excluded from the percentiles and counted as errors.
- Completed batch/input throughput across the whole simultaneous traffic window,
  per-request duration and token usage, and errors grouped by status/category.
- Queue-wait histogram deltas, mean, and approximate p50/p95; sampled peak KV-cache
  fraction; preemption-counter deltas; and waiting-request peaks. Metrics cover
  **all server traffic**, so isolate the test server for meaningful attribution.

Metrics are scraped from `/metrics` every second by default. `--metrics-url` and
`--sample-interval` override that. The tool supports current `kv_cache_usage_perc`
and older `gpu_cache_usage_perc` names. Missing metrics, scrape errors and counter
resets are reported as unavailable, never silently interpreted as zero. Run on
one server process without a restart or metrics load balancer during a trial.
A nonzero exit status means requests or required measurements failed. Compare
several trials with enough chat samples; two chat workers with 20 rounds yield
40 samples, which is only a small p95 estimate. The owner chooses deployment
values after reviewing latency, throughput, preemptions and errors together.

Metric definitions: [vLLM metrics](https://docs.vllm.ai/en/stable/design/metrics/)
and [production metrics](https://docs.vllm.ai/en/stable/usage/metrics/).
