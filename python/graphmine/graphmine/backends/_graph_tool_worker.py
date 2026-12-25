"""Run the original Ubuntu graph-tool model in a clean, single-threaded process."""
import json
import math
from pathlib import Path
import random
import sys


def infer(root, request):
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("graph-tool requires the Ubuntu 24.04 Python 3.12 ABI")
    packages = root / "usr/lib/python3/dist-packages"
    sys.path.extend([str(packages), "/usr/lib/python3/dist-packages"])
    import graph_tool as gt
    from graph_tool.inference import BlockState, minimize_blockmodel_dl
    import numpy as np
    import scipy

    if (gt.__version__, np.__version__, scipy.__version__) != ("2.59", "1.26.4", "1.11.4"):
        raise RuntimeError("graph-tool or its numerical dependencies differ from the lock")
    if Path(gt.__file__).resolve() != (packages / "graph_tool/__init__.py").resolve():
        raise RuntimeError("graph-tool must be loaded from the verified directory")
    if gt.openmp_enabled():
        gt.openmp_set_num_threads(1)
    # Zero asks graph-tool for system entropy. Use the same positive seed
    # for the Python and compiled portions of the original procedure.
    seed = request["seed"] + 1
    random.seed(seed)
    np.random.seed(seed)
    gt.seed_rng(seed)
    graph = gt.Graph(directed=False)
    graph.add_vertex(request["n"])
    graph.add_edge_list(request["edges"])
    state = minimize_blockmodel_dl(graph, state=BlockState, state_args={"deg_corr": True})
    labels = state.get_blocks().a.tolist()
    length = float(state.entropy())
    # Recreate all sufficient statistics from the returned partition.
    checked = BlockState(graph, b=np.asarray(labels, dtype=np.int32), deg_corr=True)
    if (not state.deg_corr or not math.isfinite(length) or
            not math.isclose(length, float(checked.entropy()), rel_tol=1e-10, abs_tol=1e-9) or
            state.get_nonempty_B() != len(set(labels))):
        raise RuntimeError("Unverified graph-tool partition or description length")
    return {"labels": labels, "description_length_nats": length, "effective_seed": seed,
            "nonempty_blocks": int(state.get_nonempty_B()), "version": gt.__version__,
            "numpy": np.__version__, "scipy": scipy.__version__}


if __name__ == "__main__":
    print(json.dumps(infer(Path(sys.argv[1]), json.load(sys.stdin)), allow_nan=False))
