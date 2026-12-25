"""Small CPU profiles built from pinned PyG and DGL definitions."""
import ast
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from . import dgl_learning

_MANIFESTS = {
    "pyg": "3161ec20b89b417a4b8defcaf06915f4f2359610afb2ed66b8ddd3284a248af2",
    "dgl": "d9ecf76f01120fe07feed54c4506d8751c3e2bacd3019caa8b1e17fc3c85dbc7",
}


def _definitions(provider, **bindings):
    """Never import an example script. Its top level can download data or start training."""
    import torch

    root = Path(__file__).parents[1] / "upstream" / provider / "link_prediction"

    def read(path, expected):
        try:
            payload = (root / path).read_bytes()
        except OSError as exc:
            raise BackendUnavailable(f"Missing pinned {provider} example {path}") from exc
        if hashlib.sha256(payload).hexdigest() != expected:
            raise BackendUnavailable(f"Pinned {provider} example differs: {path}")
        return payload

    lock = json.loads(read("PROVENANCE.json", _MANIFESTS[provider]))
    scope = dict(__name__=__name__, torch=torch, nn=torch.nn, F=torch.nn.functional,
                 math=math, device=torch.device("cpu"), **bindings)
    for path, names in lock["definitions"].items():
        source = read(path, lock["source_files"][path])
        module = ast.parse(source, filename=str(root / path))
        module.body = [node for node in module.body
                       if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in names]
        if {node.name for node in module.body} != set(names):
            raise BackendUnavailable(f"Missing pinned {provider} example definitions")
        exec(compile(module, str(root / path), "exec"), scope)
    return SimpleNamespace(**scope)


def _index(pairs):
    import torch
    return torch.tensor(pairs, dtype=torch.long).t().contiguous()


def _dgl_graph(n, pairs):
    import dgl
    index = _index(pairs)
    return dgl.graph((index[0], index[1]), num_nodes=n, device="cpu")


def _labels(pos, neg):
    import torch
    return torch.cat([torch.ones(len(pos)), torch.zeros(len(neg))])


class _Dot:
    def __init__(self, provider, method, lib, n, pos, neg, arcs, features, width):
        import torch

        self.provider, self.method, self.lib = provider, method, lib
        self.n, self.split = n, len(pos)
        self.x = torch.tensor(features, dtype=torch.float32)
        self.labels = _labels(pos, neg)
        self.pairs = pos + neg
        self.edges = _index(self.pairs)
        self.details = {"decoder": "inner_product"}
        self.objective = "mean_binary_cross_entropy_with_logits"
        if method in ("gae", "vgae"):
            self.objective = "positive_mean_log_loss_plus_negative_mean_log_loss"
            if method == "vgae":
                self.objective += "_plus_mean_kl_over_n"
        inputs = self.x.size(1)
        if provider == "pyg":
            from torch_geometric.nn import GAE, VGAE, GAT, GraphSAGE

            self.structure = _index(arcs)
            if method == "gae":
                self.model = GAE(lib.GCNEncoder(inputs, width))
            elif method == "vgae":
                self.model = VGAE(lib.VariationalGCNEncoder(inputs, width))
            elif method == "gcn":
                self.model = lib.Net(inputs, width, width)
            else:
                encoder = GAT if method == "gat" else GraphSAGE
                self.model = GAE(encoder(inputs, width, num_layers=2, out_channels=width))
            self.details["message_self"] = "original PyG layer defaults"
        else:
            import dgl

            self.structure = _dgl_graph(n, arcs)
            self.predictor = lib.DotPredictor()
            self.label_graph = _dgl_graph(n, self.pairs)
            if method == "graphsage":
                self.model = lib.GraphSAGE(inputs, width)
                self.details["message_self"] = "original SAGEConv mean with self transform"
            else:
                self.structure = dgl.add_self_loop(self.structure)
                self.details["message_self"] = "one explicit self arc per vertex"
                if method == "vgae":
                    self.model = lib.VGAEModel(inputs, 2 * width, width)
                else:
                    config = {"architecture": "dgl_" + method, "hidden_channels": width}
                    self.model = dgl_learning.make_model(config, inputs, width).float()

    def _encode(self):
        if self.provider == "pyg":
            return self.model.encode(self.x, self.structure)
        if self.method == "vgae":
            sampled = self.model.encoder(self.structure, self.x)
            return sampled if self.model.training else self.model.mean
        return self.model(self.structure, self.x)

    def _logits(self, z, query=None):
        if self.provider == "dgl":
            graph = self.label_graph if query is None else _dgl_graph(self.n, query)
            return self.predictor(graph, z)
        edges = self.edges if query is None else _index(query)
        if self.method == "gcn":
            return self.model.decode(z, edges)
        return self.model.decode(z, edges, sigmoid=False)

    def _penalty(self):
        if self.method != "vgae":
            return 0.0
        if self.provider == "pyg":
            return self.model.kl_loss() / self.n
        mu, log_std = self.model.mean, self.model.log_std
        return 0.5 * (mu.square() + log_std.exp().square() - 1 - 2 * log_std).sum(1).mean() / self.n

    def training_loss(self):
        z = self._encode()
        k = self.split
        if self.method in ("gae", "vgae"):
            if self.provider == "pyg":
                recon = self.model.recon_loss(z, self.edges[:, :k], self.edges[:, k:])
            else:
                # The original decoder is dense. Only the labeled entries contribute to fitting.
                probs = self.model.decoder(z)[self.edges[0], self.edges[1]]
                recon = self._class_loss(probs)
            return recon + self._penalty()
        return self.evaluation_loss(self._logits(z))

    def _class_loss(self, probs):
        pos, neg = probs[:self.split], probs[self.split:]
        return -(pos + 1e-15).log().mean() - (1 - neg + 1e-15).log().mean()

    def evaluation_loss(self, logits):
        if self.method in ("gae", "vgae"):
            return self._class_loss(logits.sigmoid())
        if self.provider == "dgl":
            return self.lib.compute_loss(logits[:self.split], logits[self.split:])
        return self.lib.F.binary_cross_entropy_with_logits(logits, self.labels)

    def evaluate_training(self):
        z = self._encode()
        return self._logits(z), z, float(self._penalty())

    def predict(self, queries, embeddings):
        return self._logits(embeddings, queries)


class _Seal:
    objective = "mean_binary_cross_entropy_with_logits"

    def __init__(self, provider, lib, n, pos, neg, arcs, width):
        self.provider, self.lib = provider, lib
        self.labels = _labels(pos, neg)
        self.details = {"decoder": "DGCNN", "hops": 2, "pool_k": 10, "drnl_width": 256}
        if provider == "pyg":
            # k_hop_subgraph infers the node count from max(edge_index). Exchange
            # the last vertex with a known endpoint so even trailing isolates exist.
            last, endpoint = n - 1, pos[0][0]
            self.order = list(range(n))
            self.order[last], self.order[endpoint] = endpoint, last
            self.structure = self._permute(arcs)
            self.sampler = lib.SEALDataset.__new__(lib.SEALDataset)
            self.sampler.num_hops = 2
            self.sampler._max_z = 0
            self.sampler._data = lib.Data(x=lib.torch.ones(n, 1))
            self.model = lib.DGCNN(width, num_layers=2, k=10)
        else:
            self.sampler = lib.SEALSampler(_dgl_graph(n, arcs), hop=2, num_workers=0)
            self.model = lib.DGCNN(num_layers=2, hidden_units=width, k=10, max_z=256)
        self.training = self._batch(pos + neg, "training")

    def _permute(self, pairs):
        return _index([(self.order[u], self.order[v]) for u, v in pairs])

    def _batch(self, pairs, phase):
        lib = self.lib
        if self.provider == "pyg":
            # Labels for the objective live in self.labels. The example's Data.y
            # has no role in subgraph labeling or the DGCNN forward pass.
            graphs = self.sampler.extract_enclosing_subgraphs(self.structure, self._permute(pairs), 0)
        else:
            graphs = [self.sampler.sample_subgraph(lib.torch.tensor(pair)) for pair in pairs]
        counts = []
        for graph in graphs:
            if self.provider == "pyg":
                z, (src, dst) = graph.z, graph.edge_index
            else:
                z, (src, dst) = graph.ndata["z"], graph.edges()
            if z.min() < 0 or z.max() >= 256:
                raise UnsupportedProblem("SEAL requires structural labels in [0, 255]")
            targets = z == 1
            if targets.sum() != 2 or (targets[src] & targets[dst]).any():
                raise GraphMineError("SEAL failed to remove the target pair")
            counts.append({"vertices": len(z), "arcs": len(src)})
            if self.provider == "pyg":
                graph.x = lib.F.one_hot(z, num_classes=256).float()
        self.details[phase + "_subgraphs"] = counts
        if self.provider == "pyg":
            return lib.Batch.from_data_list(graphs)
        return lib.dgl.batch(graphs)

    def _logits(self, batch):
        if self.provider == "pyg":
            return self.model(batch.x, batch.edge_index, batch.batch).view(-1)
        return self.model(batch, batch.ndata["z"]).view(-1)

    def training_loss(self):
        return self.evaluation_loss(self._logits(self.training))

    def evaluation_loss(self, logits):
        return self.lib.F.binary_cross_entropy_with_logits(logits, self.labels)

    def evaluate_training(self):
        return self._logits(self.training), None, 0.0

    def predict(self, queries, embeddings):
        return self._logits(self._batch(queries, "query"))


def build_model(provider, method, n, pos, neg, features, width):
    import numpy as np
    import torch
    from scipy.sparse.csgraph import shortest_path

    if provider == "pyg":
        from torch_geometric import data, nn, utils
        lib = _definitions(
            provider, np=np, shortest_path=shortest_path, Data=data.Data, Batch=data.Batch,
            InMemoryDataset=data.InMemoryDataset, GCNConv=nn.GCNConv, SortAggregation=nn.SortAggregation,
            MLP=nn.MLP, ModuleList=torch.nn.ModuleList, MaxPool1d=torch.nn.MaxPool1d, Conv1d=torch.nn.Conv1d,
            k_hop_subgraph=utils.k_hop_subgraph, to_scipy_sparse_matrix=utils.to_scipy_sparse_matrix,
            train_dataset=SimpleNamespace(num_features=256),
        )
    else:
        import dgl
        from dgl.nn.pytorch import GraphConv, SAGEConv, SortPooling
        lib = _definitions(
            provider, np=np, shortest_path=shortest_path, dgl=dgl, fn=dgl.function, NID=dgl.NID,
            GraphConv=GraphConv, SAGEConv=SAGEConv, SortPooling=SortPooling,
        )
    arcs = sorted(pos + [(v, u) for u, v in pos])
    if method == "seal":
        return _Seal(provider, lib, n, pos, neg, arcs, width)
    return _Dot(provider, method, lib, n, pos, neg, arcs, features, width)
