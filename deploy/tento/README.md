# Tentō source build and verification

Tentō is ordinary source under `third_party/tento/ladybug`, exported from
`zacharyzhijun/francis` at `62e124217e2c0f82e327136b5888263e95671fae` with
Zachary Zhao's permission for public inclusion. No private Git access or
submodule initialization is required. [SOURCE.md](../../third_party/tento/SOURCE.md)
records the archive, exclusions, licenses, adaptations and upstream update process.

The former supervision and batch-priority patches are already applied to this
source. Engine execution and the strict model contracts are unchanged. The
[backend guide](../../docs/SEMANTIC_SNAPSHOT_BACKEND.md) describes queries,
immutable results, provenance and administration. The W1–W24 workload programs
are retained, but their benchmark data and reference judgments are not included.

## Build and install

Use Linux, CPython 3.12 with development headers, a C++20 compiler, OpenSSL 3
headers/libraries, CMake, Ninja and uv. Python 3.12 is the tested ABI; 3.13–3.14
are accepted by the builder but unverified. From a normal clone:

```bash
uv venv --python /usr/bin/python3 .venv-semantic
deploy/tento/build.sh --python "$PWD/.venv-semantic/bin/python" \
  --build-dir "$PWD/build/tento" --install
uv pip install --python .venv-semantic/bin/python \
  --find-links build/tento/wheels -e 'agent[semantic,test,databases]'
.venv-semantic/bin/python deploy/tento/smoke.py
.venv-semantic/bin/python -m pytest agent/tests/test_semantic*.py \
  agent/tests/test_query_annotations.py agent/tests/test_query_filters.py \
  deploy/tests/test_tento*.py
```

The exact extra is `graphmine-tento==0.1.0+62e124217e2c.gm4`, preserving the
package/version scheme. It does not depend on a public Ladybug wheel. Use a
fresh virtualenv: another distribution providing `ladybug` is refused. The `.gm4` revision adds one strict, targeted retry for malformed answers and
separate retry usage counters. Rebuild older wheels for this application release.

The builder verifies the SHA-256 content identity in
[`semantic_engine.lock.json`](../../agent/graphmine_agent/semantic_engine.lock.json),
then calls CMake/Ninja directly on `third_party/tento/ladybug/tools/python_api`.
The native build, isolated compiler dependencies, logs, source stamp, wheel and
build evidence stay in `--build-dir`, outside the source tree. There is no Git
archive, patch application, upstream binary download or submodule operation.
Ordinary Python build dependencies still require a package index or populated
cache. The default is eight compiler jobs; adjust with `--jobs`.

Use a fresh build directory for a changed tree or Python ABI. Unchanged native
builds can be reused. Do not reuse native outputs across toolchain changes.

The `semantic` job in `.github/workflows/tests.yml` caches the compiled wheel,
keyed by the verified source hash, build scripts and lock, compiler, CMake,
Ninja, Python ABI, platform libraries and runner image. An unchanged engine uses
that wheel without recompiling. Every run still verifies the source identity,
installs the wheel in a disposable environment, and runs the smoke and controlled
provider suite. Missing or incompatible native support fails this job before
pytest can skip optional-engine tests. Reports include the build inputs, smoke
result and JUnit results. A cache miss also uploads the native build evidence.

```bash
python3 deploy/tento/source_tree.py --check
```

The hash covers paths, executable modes and contents, independent of Git metadata
and timestamps. It is checked again after compilation. The wheel records the
upstream commit, content identity, native artifact SHA-256, license notices,
Python ABI and platform tag. The loader checks the manifest and native bytes
before importing native code. Application startup still needs no native import.

This is a host-built wheel, not a portable manylinux wheel. Rebuild for another
ABI or host; compatible OpenSSL, C++ runtime and libc are required. Use the
manifest identities rather than the upstream engine's version string.

## Smoke and native fixture tests

The default smoke makes no HTTP requests. The semantic suite additionally uses
controlled loopback providers to verify filters, annotations, answer reuse,
shared request budgets, strict JSON and batch priority. Tests that invoke CPU
graph solvers also need the GraphMine CPU runtime; use the repository's
`tools/run_cpu_checks.py` setup for those prerequisites.

After installing the wheel and the CPU test dependencies, run the same suite
locally with the wheel's interpreter:

```bash
.venv-semantic/bin/python tools/run_cpu_checks.py \
  --suite semantic --build /tmp/graphmine-semantic-cpu \
  --reports /tmp/graphmine-semantic-reports
```

An explicit live smoke is available to an operator who wants it:

```bash
.venv-semantic/bin/python deploy/tento/smoke.py --live \
  --base-url http://127.0.0.1:8001/v1 --model YOUR_SERVED_MODEL \
  --output /tmp/tento-live.json
```

Use the actual configured endpoint and model. Provider keys come from private
configuration and are not included in reports. Exit 0 means requested checks
passed, 1 means failure, and 2 means prerequisites are missing. This does not
measure paper-workload quality or alter production settings.

Every live attempt uses temperature zero, thinking off, strict JSON and a
4,096-token output ceiling. Schema rejection never triggers an unconstrained
retry. One query-wide budget covers attempts across expressions, planning and
retries. Admission reserves account quota and power leases through a private
Unix socket. Optional priority 5 is sent only for the supervisor's own vLLM
endpoint when enabled; other providers receive no priority extension.

Validated answers are durably retained in account-private files when enabled.
Reuse identity covers snapshot, prompt/input/types, model/provider revisions,
credential rotation and model contracts. Cancellation does not discard earlier
completed batches. None of these controls changed with vendoring.

## Paper workload inputs and historical probes

The small `ladybug/scripts/paper/` and `ladybug/scripts/llm/` programs remain
available. `ipdb/`, including the movie benchmark data, is deliberately excluded.
Supply that input from a separately obtained upstream archive **outside this
checkout**. No tool silently substitutes synthetic data or downloads missing
benchmark samples.

```bash
.venv-semantic/bin/python deploy/tento/prepare_data.py \
  --movies-source /path/to/external/ipdb/benchmark/semantic_benchmark/data \
  --data-root /tmp/tento-paper-data --download-openflights
.venv-semantic/bin/python deploy/tento/acceptance.py \
  --model-id YOUR_SERVED_MODEL --data-root /tmp/tento-paper-data \
  --output /tmp/tento-prerequisites.json
```

Preparation retains the author's loaders and records the locked commit and
actual content identity. Optional OpenFlights downloads record their exact
revision and input hashes. Existing databases are never overwritten. Inventory
is read-only, sends zero provider requests and exits 2: it does not claim that
any W1–W24 workload ran. Missing databases, references, image assets and vector
extensions remain explicit.

For an authorized measurement, `run_local.py` accepts `--data-root`, `--output`,
`--base-url`, `--model`, `--timeout`, `--call-limit` and optional `--queries W9`.
Original queries and quality scorers are retained; every workload gets a record,
including missing inputs, timeouts and failures. A partial report exits 2.

`probe_phase0.py` is a historical diagnostic for the **unmodified** upstream
commit, including behaviors intentionally fixed by GraphMine. It is not the
acceptance suite for the vendored engine. To repeat that investigation, use a
separate unmodified upstream checkout (with its original Git metadata) and its
source-built binding, then pass it with `--source`. Do not overwrite the vendored
source to reproduce old probes.
The historical phase reports live in the evidence archive; the unsent
[author request draft](AUTHOR_REQUESTS.md) records the original gaps.
