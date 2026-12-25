"""Run the historical DGL-KE sampler and trainer in its isolated Python 3.8 runtime."""
from collections import defaultdict, deque
import contextlib
import hashlib
from importlib.metadata import version
import io
import json
import math
import os
from pathlib import Path
import random
import re
import sys
import tempfile
from types import SimpleNamespace

MANIFEST = "b8ba1ed4ed486428978be27c5fedf9e542b764eb472e2e55ac6295e854e185a1"
ROOT = Path(__file__).resolve().parents[1] / "upstream" / "dgl-ke"


def prepare(folder):
    def read(name, digest):
        content = (ROOT / name).read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError("Modified DGL-KE file " + name)
        return content

    lock = json.loads(read("PROVENANCE.json", MANIFEST))
    read("requirements-cpu.txt", lock["lock_sha256"])
    if sys.version.split()[0] != lock["worker_python"]:
        raise ValueError("DGL-KE requires the isolated Python " + lock["worker_python"] + " environment")
    for name, expected in lock["dependency_pins"].items():
        if version(name) != expected:
            raise ValueError("Unexpected DGL-KE dependency version for " + name)
    for name, digest in lock["source_files"].items():
        blob = read(name, digest)
        dest = folder / (name[:-7] if name.endswith(".source") else name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
    sys.path.insert(0, str(folder))
    return lock


def graph_view(data, args, rows):
    """Bind relation IDs to the actual DGL multigraph EIDs, including parallel arcs."""
    import torch
    from dglke.dataloader import ConstructGraph
    import numpy as np

    # DGL 0.5.3 can rebuild the sparse layout during sampling. Supply edges
    # grouped by endpoint so that rebuilding CSR keeps the same edge labels.
    packed = sorted(rows, key=lambda row: (row[0], row[2]))
    graph_data = SimpleNamespace(n_entities=data.n_entities, n_relations=data.n_relations,
                                 train=tuple(np.array(packed, dtype=np.int64).T), valid=None, test=None)
    graph = ConstructGraph(graph_data, args)
    waiting = defaultdict(deque)
    for i, (head, relation, tail) in enumerate(rows):
        waiting[head, tail].append(i)
    src, dst = graph.all_edges(order="eid")
    eids = []
    for key in zip(src.tolist(), dst.tolist()):
        if not waiting[key]:
            raise ValueError("Unexpected DGL-KE endpoint pair")
        eids.append(waiting[key].popleft())
    if sorted(eids) != list(range(len(rows))):
        raise ValueError("DGL-KE edge multiplicity mismatch")
    graph.edata["tid"] = torch.tensor([rows[i][1] for i in eids], dtype=torch.int64)
    inverse = torch.argsort(torch.tensor(eids, dtype=torch.int64))
    heads, tails = graph.find_edges(inverse)
    mapped = list(zip(heads.tolist(), graph.edata["tid"][inverse].tolist(), tails.tolist()))
    if mapped != rows:
        raise ValueError("DGL-KE edge index mismatch")
    return graph, eids, inverse


def fit(data, args, folder, rows):
    import torch
    from dglke.dataloader import TrainDataset, NewBidirectionalOneShotIterator
    from dglke.train_pytorch import load_model, load_model_from_checkpoint, train

    graph, _, _ = graph_view(data, args, rows)
    dataset = TrainDataset(graph, data, args, ranks=1)
    samplers = [dataset.create_sampler(1, 1, 1, mode=side, num_workers=1, shuffle=True,
                                       exclude_positive=False) for side in ("head", "tail")]
    batches = NewBidirectionalOneShotIterator(*samplers, 1, 1, True, data.n_entities, False)
    model = load_model(args, data.n_entities, data.n_relations)
    with contextlib.redirect_stdout(io.StringIO()) as output:
        train(args, model, batches)
    losses = [float(value) for value in re.findall(r"average loss: (\S+)", output.getvalue())]
    if (len(losses) * args.log_interval != args.max_step or not all(map(math.isfinite, losses))
            or model.entity_emb.state_step != args.max_step or model.relation_emb.state_step != args.max_step):
        raise ValueError("Incomplete DGL-KE fit")
    model.save_emb(str(folder), args.dataset)
    restored = load_model_from_checkpoint(args, data.n_entities, data.n_relations, str(folder))
    for name in ("entity_emb", "relation_emb"):
        matrix = getattr(model, name).emb
        if not torch.isfinite(matrix).all() or not torch.equal(matrix, getattr(restored, name).emb):
            raise ValueError("Invalid DGL-KE embedding checkpoint")
    return restored, losses


def evaluate(model, graph, rows, n_train, count):
    import torch
    from dglke.dataloader import EvalSampler

    graph, eids, inverse = graph
    graph.ndata["emb"] = model.entity_emb.emb
    graph.edata["emb"] = model.relation_emb.emb[graph.edata["tid"]]
    scores = model.predict_score(graph).reshape(-1)
    if scores.numel() != len(rows) or not torch.isfinite(scores).all():
        raise ValueError("Non-finite DGL-KE scores")
    ranks = [{} for _ in rows[n_train:]]
    if ranks:
        known = set(rows)
        for side in ("head", "tail"):
            sampler = EvalSampler(graph, inverse[n_train:].clone(), 1, count, count,
                                  "chunk-" + side, num_workers=1, filter_false_neg=True)
            for pos, neg in sampler:
                eid = eids[pos.parent_eid.item()]
                h, r, t = rows[eid]
                indices = neg.head_nid if side == "head" else neg.tail_nid
                candidates = neg.ndata["id"][indices].tolist()
                filtered = [(i, r, t) in known if side == "head" else (h, r, i) in known
                            for i in candidates]
                if (sorted(candidates) != list(range(count)) or
                        (neg.edata["bias"].reshape(-1) == -1).tolist() != filtered):
                    raise ValueError("DGL-KE all-entity ranking filter disagrees with known triples")
                logs = []
                model.forward_test(pos, neg, logs)
                item = ranks[eid - n_train]
                if len(logs) != 1 or side in item or not n_train <= eid < len(rows):
                    raise ValueError("Unmatched validation edge")
                item[side] = int(logs[0]["MR"])
        if any(len(row) != 2 for row in ranks):
            raise ValueError("Missing validation ranks")
    return scores[inverse].tolist(), ranks


def run(request, folder):
    lock = prepare(folder)
    import torch
    import numpy as np
    import dgl
    from dglke.train import ArgParser

    config = request["config"]
    seed = config["random_seed"]
    torch.set_num_threads(1)
    random.seed(seed)
    np.random.seed(seed)
    dgl.random.seed(seed)
    torch.manual_seed(seed)
    rows = list(map(tuple, request["train"]))
    n_train, count = len(rows), request["entities"]
    model_name = {"transe": "TransE_l2", "complex": "ComplEx", "rotate": "RotatE",
                  "distmult": "DistMult"}[request["model"]]
    args = ArgParser().parse_args([])
    vars(args).update(
        model_name=model_name, hidden_dim=request["dimensions"], gamma=12.,
        double_ent=model_name in ("RotatE", "ComplEx"), double_rel=model_name == "ComplEx",
        dataset="graphmine", max_step=2 * n_train * config["epochs"], log_interval=2 * n_train,
        batch_size=1, neg_sample_size=1, strict_rel_part=False, soft_rel_part=False,
        num_workers=1, regularization_coef=0, eval_filter=True, neg_sample_size_eval=count,
        batch_size_eval=1, lr=config["learning_rate"],
    )
    data = SimpleNamespace(n_entities=count, n_relations=request["relations"],
                           train=tuple(np.array(rows, dtype=np.int64).T), valid=None, test=None)
    model, losses = fit(data, args, folder, rows)
    if request["validation"]:
        rows.extend(map(tuple, request["validation"]))
    with torch.no_grad():
        scores, ranks = evaluate(model, graph_view(data, args, rows), rows, n_train, count)
    return {"entities": model.entity_emb.emb.tolist(), "relations": model.relation_emb.emb.tolist(),
            "scores": scores, "ranks": ranks, "losses": losses, "gamma": args.gamma,
            "embedding_range": model.emb_init, "model": model_name, "source": lock["commit"],
            "runtime": lock["dependency_pins"]}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="graphmine-dgl-ke-") as temp:
        os.environ.update(HOME=temp, DGLBACKEND="pytorch", CUDA_VISIBLE_DEVICES="")
        with contextlib.redirect_stdout(sys.stderr):
            result = run(json.load(sys.stdin), Path(temp))
        print(json.dumps(result, allow_nan=False))
