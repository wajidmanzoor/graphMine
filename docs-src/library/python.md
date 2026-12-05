# Python bindings

Use Python to discover the shared catalog and execute an explicit backend.
The default policy for existing problems continues to select native backends.

Install the package after [building the native runtime](install.md):

```sh
python -m pip install -e python/graphmine
```

`python -m graphmine catalog` prints Python registry metadata without importing
optional algorithm packages. `graphmine.list_algorithms()` returns shared problem
contracts with native and non-native backend declarations. Optional dependencies
and matching correctness evidence determine availability separately.

```python
import graphmine

result = graphmine.run("triangle-counting", graph, backend="networkx",
                       parameters={"mode": "count"}, device="cpu")
print(result["backend"])  # runtime, library, version, quality and source revision
```

The explicit example requires the existing `graphmine[reference]` dependencies.
It raises an availability error if its provider is absent. A requested backend
is never substituted. The `cugraph` Python GPU ID is distinct from native
`libcugraph`. The package can still be imported without optional extras.

The lower-level native binding remains available:

Give the binding an explicit shared-library path:

```python
import json
from pathlib import Path
from graphmine.native import NativeLibrary

library = NativeLibrary("build/native-cpu/libgraphmine_runtime.so")
graph = json.loads(Path("library/examples/data/triangle.json").read_text())
result = library.run("triangle-counting", graph, device="cpu")
print(result)
```

`library.catalog()` returns the native catalog. `library.list_families()` lists family metadata. `library.validate(operation, graph, parameters=..., device=...)` checks a prospective request. The family interface offers the same native operations grouped by family.

The binding transports JSON through the versioned C ABI, releases response memory, and raises `NativeError` for structured runtime errors. Its `code` attribute identifies the failure class. It does not silently run a Python graph algorithm when a native backend is unavailable.

[Binding source](https://github.com/wajidmanzoor/graphMine/blob/main/python/graphmine/graphmine/native/__init__.py) · [Native code reference](code-reference.md)
