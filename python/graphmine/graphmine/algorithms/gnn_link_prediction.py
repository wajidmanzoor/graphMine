"""Transductive link scoring with a caller-controlled label split."""
from functools import partial
import hashlib
import math

from ..contracts import AlgorithmOutput, Parameter
from ..exceptions import GraphMineError, UnsupportedProblem
from ..registry import register
from . import dgl_learning, pyg_learning
from ._link_models import build_model

MODELS = {
    "pyg": ("gae", "vgae", "gcn", "gat", "graphsage", "seal"),
    "dgl": ("vgae", "gcn", "gat", "graphsage", "seal"),
}
_ID = {"oneOf": [{"type": "string"}, {"type": "integer"}]}
_PAIRS = {
    "type": "array", "minItems": 1, "maxItems": 1024,
    "items": {"type": "object", "required": ["source", "target"],
              "properties": {"source": _ID, "target": _ID}, "additionalProperties": False},
}
_FEATURES = {
    "type": "object", "required": ["rows"], "additionalProperties": False,
    "properties": {"rows": {"type": "array", "minItems": 1, "maxItems": 256, "items": {
        "type": "object", "required": ["vertex", "value"], "additionalProperties": False,
        "properties": {"vertex": _ID, "value": {"type": "array", "minItems": 1,
                                                "maxItems": 64, "items": {"type": "number"}}},
    }}},
}
PARAMETERS = {
    "model": Parameter("string", required=True, choices=MODELS["pyg"],
                       description="GAE requires PyG. SEAL uses two-hop structural labels only."),
    "negative_edges": Parameter("array", required=True, json_schema=_PAIRS,
                                description="Explicit nonedges used as training negatives."),
    "candidate_pairs": Parameter("array", required=True, json_schema=_PAIRS,
                                 description="Ordered unseen pairs disjoint from the training labels."),
    "vertex_features": Parameter("object", nullable=True,
                                 json_schema={"oneOf": [_FEATURES, {"type": "null"}]},
                                 description="One vector per vertex. Omit for SEAL."),
    "hidden_channels": Parameter("integer", 16, minimum=2, maximum=64),
    "epochs": Parameter("integer", 10, minimum=1, maximum=100),
    "learning_rate": Parameter("number", 0.01, minimum=1e-6, maximum=0.1),
    "random_seed": Parameter("integer", 0, minimum=0, maximum=2**32 - 1),
}


def _features(graph, value, structural):
    if structural:
        if value is not None:
            raise GraphMineError("Structural SEAL requires vertex_features to be omitted")
        return None
    if value is None:
        raise GraphMineError("This encoder requires vertex_features")
    rows = pyg_learning.fields(value, ("rows",), ("rows",))["rows"]
    if not isinstance(rows, list) or len(rows) != graph.vertex_count:
        raise GraphMineError("Supply one feature row per vertex")
    result = [None] * graph.vertex_count
    width = None
    for row in rows:
        pyg_learning.fields(row, ("vertex", "value"), ("vertex", "value"))
        i = graph.index(row["vertex"])
        values = row["value"]
        if result[i] is not None:
            raise GraphMineError("Duplicate feature vertex")
        if not isinstance(values, list) or not 1 <= len(values) <= 64:
            raise GraphMineError("Feature vectors need 1 to 64 numbers")
        if width is not None and len(values) != width:
            raise GraphMineError("Feature vector lengths must agree")
        width = len(values)
        result[i] = [pyg_learning.finite(x, "feature") for x in values]
        if max(map(abs, result[i])) > 3.4028234663852886e38:
            raise GraphMineError("Features must fit float32")
    return result


def _split(graph, args):
    if graph.directed or graph.vertex_count > 256 or graph.edge_count > 1024:
        raise UnsupportedProblem("Use an undirected graph with at most 256 vertices and 1024 edges")
    seen = set()

    def pair(row):
        u, v = graph.index(row["source"]), graph.index(row["target"])
        if u == v:
            raise GraphMineError("Self-pairs and loops are unsupported")
        return u, v

    for edge in graph.to_canonical()["edges"]:
        if edge.get("weight", 1) != 1:
            raise UnsupportedProblem("Training edges require unit weights")
        seen.add(tuple(sorted(pair(edge))))
    if not seen:
        raise GraphMineError("At least one positive training link is required")
    positives = sorted(seen)

    def collect(key):
        if not 1 <= len(args[key]) <= 1024:
            raise GraphMineError(f"Supply 1 to 1024 pairs in {key}")
        result = []
        for row in args[key]:
            pyg_learning.fields(row, ("source", "target"), ("source", "target"))
            u, v = pair(row)
            identity = min(u, v), max(u, v)
            if identity in seen:
                raise GraphMineError("Pair lists must be distinct and disjoint, including reversals")
            seen.add(identity)
            result.append((u, v))
        return result

    negatives, queries = collect("negative_edges"), collect("candidate_pairs")
    if args["model"] == "seal" and len(seen) > 128:
        raise UnsupportedProblem("SEAL supports at most 128 total training and candidate pairs")
    return positives, negatives, queries


def _state_digest(model):
    digest = hashlib.sha256()
    for name, value in sorted(model.state_dict().items()):
        digest.update(f"{name} {value.dtype} {list(value.shape)}\n".encode())
        digest.update(value.detach().contiguous().numpy().tobytes())
    return digest.hexdigest()


def _fit(profile, args, work, count):
    import torch

    optimizer = torch.optim.Adam(profile.model.parameters(), lr=args["learning_rate"])
    history = []
    for _ in range(args["epochs"]):
        work.tick(count)
        profile.model.train()
        optimizer.zero_grad()
        loss = profile.training_loss()
        if not torch.isfinite(loss):
            raise GraphMineError("Training produced non-finite loss")
        history.append(float(loss.detach()))
        loss.backward()
        optimizer.step()
    profile.model.eval()
    with torch.no_grad():
        train_logits, embeddings, penalty = profile.evaluate_training()
        if not torch.isfinite(train_logits).all() or not math.isfinite(penalty):
            raise GraphMineError("Training produced non-finite evaluation scores")
        return history, train_logits, embeddings, penalty, _state_digest(profile.model)


def _run(graph, args, work, backend, *, provider):
    import torch

    if torch.get_default_dtype() != torch.float32:
        raise UnsupportedProblem("Use the default Torch float32 dtype for the link models")
    method = args["model"]
    if method not in MODELS[provider]:
        raise UnsupportedProblem(f"{provider} does not supply the requested {method} model")
    pos, neg, queries = _split(graph, args)
    n = graph.vertex_count
    features = _features(graph, args["vertex_features"], method == "seal")
    training = pos + neg
    work.output(len(queries) + len(training) + (n if features is not None else 0))
    work.tick(n + graph.edge_count)
    verifier = pyg_learning if provider == "pyg" else dgl_learning
    pin = verifier.verify_source()

    # The reference entrypoint holds its configuration lock for this invocation.
    threads = torch.get_num_threads()
    try:
        torch.set_num_threads(1)
        with (torch.random.fork_rng(devices=[]), torch.device("cpu"),
              torch.sparse.check_sparse_tensor_invariants()):
            torch.random.default_generator.manual_seed(args["random_seed"])
            profile = build_model(provider, method, n, pos, neg, features, args["hidden_channels"])
            history, logits, embeddings, penalty, digest = _fit(profile, args, work, len(training))
            # The fit, all preprocessing statistics and the digest precede query construction.
            work.tick(len(queries))
            with torch.no_grad():
                query_logits = profile.predict(queries, embeddings)
                attained = float(profile.evaluation_loss(logits)) + penalty
    finally:
        torch.set_num_threads(threads)

    def rows(pairs, scores):
        if scores.shape != (len(pairs),) or not torch.isfinite(scores).all():
            raise GraphMineError("Invalid model output")
        return [{"source": graph.vertex_id(u), "target": graph.vertex_id(v),
                 "logit": logit, "score": prob}
                for (u, v), logit, prob in zip(pairs, scores.tolist(), scores.sigmoid().tolist())]

    pairs = rows(queries, query_logits)
    observed = rows(training, logits)
    for i, row in enumerate(observed):
        row["label"] = int(i < len(pos))
    summary = dict(
        model=method, random_seed=args["random_seed"], epochs=args["epochs"],
        hidden_channels=args["hidden_channels"], optimizer="Adam", learning_rate=args["learning_rate"],
        positives=len(pos), negatives=len(neg), training_loss_history=history,
        objective=profile.objective, attained_loss=attained, kl_penalty=penalty,
        evaluation="posterior_mean" if method == "vgae" else "eval",
        state_sha256=digest, converged=False, convergence_certified=False,
    )
    result = {"pairs": pairs, "training_pairs": observed, "training_summary": summary}
    if embeddings is not None:
        result["embeddings"] = [{"vertex": graph.vertex_id(i), "value": row}
                                for i, row in enumerate(embeddings.tolist())]
    if method == "vgae":
        log_std = profile.model.__logstd__ if provider == "pyg" else profile.model.log_std
        for row, values in zip(result["embeddings"], log_std.tolist()):
            row["log_std"] = values
    diagnostics = {"source_commit": pin, "encoder": type(profile.model).__name__,
                   "split": "Only explicit positive and negative labels enter fitting",
                   "training_graph": "all vertices and two arcs per unique positive link",
                   **profile.details}
    return AlgorithmOutput(result, {"pairs": {"type": "table", "value": pairs, "complete": True}},
                           quality="learned_estimate", diagnostics=diagnostics)


for _provider, _library in (("pyg", "torch-geometric"), ("dgl", "dgl")):
    register(
        id="gnn-link-prediction", topic_id="gnn_link_prediction", family="learning",
        title="Predict missing links with a trained graph neural network",
        description=("Train on an undirected graph of positive links and explicit negative pairs. "
                     "Reject loops and nonunit weights, collapse parallel edges and retain isolates. "
                     "Score disjoint candidate nonedges in caller order with typed vertex IDs. "
                     "Scores are learned estimates with no accuracy or convergence guarantee."),
        backend=_provider, library=_library, parameters=PARAMETERS, quality="approximate",
    )(partial(_run, provider=_provider))
