"""Execute the original Dynamic-MIS or MVC self-training experiment on CPU."""
import ast
import contextlib
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import random
import sys
import warnings

import networkx as nx
import numpy as np
import scipy.special
import torch
from torch import nn

SOURCE = Path(__file__).resolve().parents[1] / "upstream" / "dynamic_mis"
MANIFEST_SHA = "1c19468a8f243d71e59aa1ccd13b667e539ffd11ba7cca7b791ef25369a48dac"


def definitions(task):
    manifest = (SOURCE / "PROVENANCE.json").read_bytes()
    if hashlib.sha256(manifest).hexdigest() != MANIFEST_SHA:
        raise RuntimeError("Unexpected Dynamic-MIS manifest")
    expected = json.loads(manifest)["source_files"]
    tree = "recursive_tree" if task == "MIS" else "recursion_tree"
    selected = {
        "model": ["Comparator"],
        "buffer": ["buffer"],
        tree: ["datasample", "build_tree", f"find_{task}_value", "run_several_times",
               "create_list_datasamples", "create_dataset_buffer", "find_max_list_graph",
               "get_non_independent_set" if task == "MIS" else "node_list_for_MVC"],
        "train": ["create_output_target", "calculate_accuracy", "train_dataset"],
    }
    scope = dict(globals())
    for file, names in selected.items():
        key = f"{task}/{file}.py"
        source = (SOURCE / (key + ".source")).read_bytes()
        if hashlib.sha256(source).hexdigest() != expected[key]:
            raise RuntimeError(f"Unexpected Dynamic-MIS file {key}")
        module = ast.parse(source, filename=key)
        # Keep the original functions intact. Skip benchmark imports and checkpoint I/O.
        module.body = [item for item in module.body if isinstance(item, (ast.FunctionDef, ast.ClassDef))
                       and item.name in names]
        if sorted(item.name for item in module.body) != sorted(names):
            raise RuntimeError(f"Missing Dynamic-MIS definitions in {key}")
        exec(compile(module, key, "exec"), scope)
    return scope


class InferenceArrays:
    """Observe the solver's terminal array without replacing any branch decisions."""

    def __init__(self, adj):
        self.rows = {id(adj): (adj, np.arange(len(adj)))}
        self.final = None

    def __getattr__(self, name):
        return getattr(np, name)

    def delete(self, array, indices, axis):
        smaller = np.delete(array, indices, axis=axis)
        # MIS uses consecutive row and column deletions. Retain both children
        # so the actual array chosen by the upstream comparator identifies them.
        labels = self.rows[id(array)][1]
        self.rows[id(smaller)] = (smaller, np.delete(labels, indices) if axis == 0 else labels)
        return smaller

    def sum(self, array, *args, **kwargs):
        if array.ndim == 2:
            # Last degree check in MIS, final edge count in MVC.
            self.final = array
        return np.sum(array, *args, **kwargs)

    def witness(self, task, n):
        if task == "MIS":
            if self.final.any():
                raise ValueError("Nonterminal independent set")
            return self.rows[id(self.final)][1].tolist()
        # Each covered vertex is paired with a new leaf by upstream.
        # Remaining original edges form a matching. Either endpoint suffices.
        if np.any(self.final.sum(axis=1) > 1):
            raise ValueError("Nonterminal cover")
        edges = np.argwhere(np.triu(self.final, k=1))
        if any(u >= n for u, _ in edges):
            raise ValueError("Unexpected pair of auxiliary vertices")
        return [int(u) for u, _ in edges]


def digest(model):
    h = hashlib.sha256()
    for x in model.state_dict().values():
        h.update(x.detach().contiguous().numpy().tobytes())
    return h.hexdigest()

def execute(request):
    task, seed, n = request["task"], request["seed"], request["vertices"]
    code = definitions(task)
    random.seed(seed)
    np.random.seed(seed)
    torch.set_num_threads(1)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)
    device = torch.device("cpu")
    graph = nx.empty_graph(n)
    graph.add_edges_from(request["edges"])
    adj = nx.to_numpy_array(graph)
    comparator = code["Comparator"](32, device, 3, 4).to(device)
    before = digest(comparator)
    losses = []
    snapshots = []
    samples = code["buffer"](45)
    # Terminal inputs cannot yield comparison pairs. Use the original solver
    # for all trials even when there are no branching decisions to learn.
    active = graph.number_of_edges() if task == "MIS" else code["node_list_for_MVC"](adj, n)
    if active:
        code["save"] = lambda model, *_: snapshots.append(digest(model))
        criterion = nn.CrossEntropyLoss()
        criterion.register_forward_hook(lambda _, args, output: losses.append(output.item()))
        optimizer = torch.optim.Adam(comparator.parameters(), lr=0.001)
        code["train_dataset"](comparator, 2, optimizer, criterion, 1, samples, [graph],
                              15, 15, 1, 5, device, 32, 3, 4)
        if (not 1 <= len(samples.buf) <= 15 or len(losses) != 2 * len(samples.buf)
                or not all(map(math.isfinite, losses)) or snapshots != [digest(comparator)]
                or not all(torch.isfinite(p).all().item() for p in comparator.parameters())):
            raise ValueError("Invalid Dynamic-MIS self-training result")
    comparator.eval()
    trials = []
    for _ in range(5):
        arrays = InferenceArrays(adj)
        code["np"] = arrays
        size = code[f"find_{task}_value"](comparator, adj, device)
        witness = arrays.witness(task, n)
        if size != len(witness):
            raise ValueError("Terminal witness disagrees with the original value")
        trials.append({"size": int(size), "indices": witness})
    return {"trials": trials, "self_training": bool(active), "pairs": len(samples.buf),
            "updates": len(losses), "last_loss": losses[-1] if losses else None,
            "initial_sha256": before, "model_sha256": digest(comparator), "seed": seed}


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        result = execute(json.load(sys.stdin))
    print(json.dumps(result, allow_nan=False))
