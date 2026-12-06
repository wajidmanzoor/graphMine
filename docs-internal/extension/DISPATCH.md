# Extension dispatch policy

Phase 1 retains native ordering for every existing problem. An explicit backend
selects exactly its catalog runtime. `libcugraph` is native; `cugraph` is the
existing Python GPU integration. Missing dependencies, unsupported modes and
device conflicts produce errors. They never select another explicit backend.

No automatic non-native size threshold is approved in this batch. Existing
native problems continue through the native selector and evidence gate. A future
problem with no native backend must provide measured `limits.automatic.vertices`
and `limits.automatic.edges` bounds before automatic selection is enabled. Until
then it requires an explicit backend. Inputs above either bound fail with
`backend_unavailable`. Explicit requests still respect their work/output/time
budgets. Dense, exponential and non-graph inputs need problem-specific bounds;
the initial graph bound mechanism must not be applied to them without review.

The merged catalog contains declarations. Neither catalog inclusion nor a
successful import is correctness evidence. Native evidence continues to use its
original profile hashes. New runtime entries remain unverified in agent
capabilities until runtime-qualified reports are available. Production selection
models and shared/current pointers are unchanged.

## Additional native CPU backends

Native execution and the agent scheduler use each backend's declared `device`;
`cpp` is not the only native CPU backend. An explicit NetworKit selection under
`device=auto` receives a CPU worker. Automatic native ordering still considers
eligible CUDA implementations first, then native CPU entries in their declared
order. Existing `cpp` defaults retain their position. Method-specific profiles
such as label propagation require their explicit parameters and cannot silently
replace a different requested method.

The optional NetworKit worker uses the same C ABI and request deadline as the
native runtime. Worker selection, executable bytes and dynamic dependencies are
part of its evidence. CPU and CUDA builds made from the same source hash retain
separate binary records. [The adapter guide](../../library/docs/networkit.md)
documents input limits and installed-worker discovery.

## Shared contracts and legacy Python adapters

Existing native parameter names, defaults and typed ports remain authoritative.
Python-only problems own the same card shape through their registry. The merge
rejects conflicting contracts and repeated `(problem, backend)` pairs.

Existing reference functions retain their original APIs. Public execution maps
triangle `mode` to the legacy listing options, restores the shared coloring port
name, and supplies the closure count port. Extra native parameters are accepted
only at their unsupported/default value; non-default unsupported modes fail.
Narrower Python parameter domains remain in each backend's `limits.parameters`.
A null coloring/MIS seed is permitted to choose the legacy deterministic seed.
The adapters do not promise identical witnesses when a contract permits ties.

`quality` in backend provenance is `exact` or `approximate`; the original result
quality remains available. Numerical tolerances are retained in parameters and
limits. Proper coloring is exact for the feasibility contract, without a
minimum-color claim. Random-walk distribution sampling is not an optimization
approximation. Mixed-mode and learned/heuristic cards advertise approximate
conservatively; execution records the selected result guarantee.

Historical native records without a verified license identifier retain
`license: NOASSERTION`. A missing source commit remains null. These fields do not
authorize new source imports, establish redistribution rights, or replace the S3
review. Existing Python distributions report their installed version on each
run; proposed extension pins are not represented as installed revisions.

## Worker configuration

Java and MATLAB adapters have empty manifests pending S3. Their processes use
one JSON request and response. Only trusted operator environment configuration
can specify the executable argument array; requests cannot supply commands.

- `GRAPHMINE_JAVA_COMMAND`: JSON argument array, for example
  `["/usr/bin/java","-cp","/opt/graphmine/java/target/classes:/opt/graphmine/java/target/dependency/*","org.graphmine.WorkerMain"]`.
- `GRAPHMINE_MATLAB_COMMAND`: JSON argument array pointing to the installed MATLAB
  executable with `-batch` and an operator-controlled `addpath`/worker invocation.
- `GRAPHMINE_RUNTIME_OUTPUT_BYTES`: combined stdout/stderr limit, default
  16,777,216 bytes. The parent enforces the remaining request timeout and supports
  cancellation. Workers inherit the managed workflow's process group so job
  cancellation reaches its descendants. Timeout cleanup reaps the worker.

Build Java with Java 21 and `mvn -f java/pom.xml package`. Jackson is pinned through
the [2.21.8 BOM](https://central.sonatype.com/artifact/com.fasterxml.jackson.core/jackson-databind/2.21.8).
The MATLAB registry requires an installed MATLAB; standard input is file ID 0
as documented by [MathWorks](https://www.mathworks.com/help/matlab/ref/fopen.html).
Java 21.0.13.1 and Maven 3.10.2 were downloaded and verified in `/tmp` without
installing system packages. The Java library builds, its packaged catalog matches
the manifest, and unavailable/invalid requests produce the declared errors.
No MATLAB executable is installed, so MATLAB execution remains unverified. Python transport fixtures test deadlines,
cancellation, output limits, malformed replies and explicit-backend integrity.

## Generation

`tools/generate_families.py --binary PATH` merges the live native catalog,
metadata-only `python -m graphmine catalog` output, and both worker manifests.
It writes `catalog/algo.json`, shared JSON parameter schemas, family modules and
the Python wheel's derived full-card snapshot. `--check` compares all outputs;
native source changes require a fresh binary. CMake's prebuild `--native-json`
mode needs neither a binary nor installed optional Python packages.

## NetworkX extension profiles

New Python-only profiles require an explicit backend until measured automatic size bounds are accepted. This batch does not enable automatic execution for large or exponential NetworkX routines. Every explicit NetworkX execution verifies the pinned source lock and reports the requested backend identity; unsupported modes fail instead of selecting another implementation.

## Offline extension comparisons

`tools/benchmark_backends.py` resolves the device from each unified backend record.
Native CPU libraries and source-verified Python twins can be compared in the same
paired collection. `--gpu-index 1` retains the application analytics device; an
explicit available index chooses another device, and `--gpu-index none` collects
CPU comparisons only. Per-device process leases, memory admission and telemetry
use that requested physical device. Application GPU scheduling still defaults to 1.

Python participation requires an explicit `--runtime-evidence` report from
`tools/validate_offline_python_twins.py`. It admits only NetworkX triangle counts,
connected components and standard degree centrality on undirected graphs within
256 vertices and 4096 edges, with the exact validated parameters. Twenty-seven
independent fixture comparisons check typed IDs and values, including empty
graphs and sizes up to 256. The report binds all packaged Python source/contract
bytes, the upstream pin and native implementation. Each observation records this
source identity; model training rejects observations from different Python
sources. The application correctness gate is unchanged.

`benchmarks/extension_checkpoint.json` defines six seeded graph snapshots across
three graph generators and two sizes, three additional tiny partitioning fixtures,
one paired repetition and fourteen graph problem profiles. The link-prediction
profile tests Jaccard, overlap and Sørensen parameters separately.
Only actually admitted and input-feasible backends are timed. The existing 1800-second
per-attempt deadline is retained. Collection and training use dedicated external
data/model directories; no production pointer or selection mode is changed. The
model includes the full current feature/backend list and holds out graph snapshots.
This bounded grid measures its declared scope; it does not establish timing
coverage for every new profile or justify live activation.
