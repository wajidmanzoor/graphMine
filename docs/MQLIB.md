# MQLib maximum cut

Enable `GRAPHMINE_WITH_MQLIB=ON` when configuring the native library. Install
both the shared runtime and the worker in the same prefix. The optional
worker builds the pinned C++14 sources separately because MQLib uses global
random state and can terminate the process.

```python
from graphmine import Budget, run

answer = run("maximum-cut", graph, backend="mqlib", device="cpu",
             parameters={"method": "burer2002", "seed": 17},
             budget=Budget(timeout_seconds=5))
sides = answer["ports"]["groups"]["value"]
weight = answer["ports"]["value"]["value"]
```

The default `one_exchange` runs one start of MQLib Baseline with
`AllFirst1Swap`. The optional `burer2002` runs Burer2002 through the first
report following its rank-two optimization and local searches. A callback
ends the run at that point. Both are heuristics. The adapter checks that
every input vertex occurs once and recomputes the signed cut weight using
the partition. An empty side is allowed. There is no optimality certificate
or Goemans–Williamson solver in this profile.

Use an undirected graph with 1 to 512 vertices and up to 32,768 input edges.
Loops contribute nothing. Non-loop weights default to one and must be integers
with absolute value at most 1,000,000. Parallel weights are summed and zero
sums dropped. Burer2002 requires a nonzero edge after normalization. The seed
defaults to zero and must fit an unsigned 32-bit integer. MQLib uses the
platform C random generator, so sequences may differ across platforms.

The existing NetworkX backend retains `one_exchange` and `randomized`.
Select the backend explicitly for provider-specific methods. The source
lock, MIT license and entry points are in [the MQLib directory](../library/third_party/mqlib/).
