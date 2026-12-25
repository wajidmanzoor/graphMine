#!/usr/bin/env python3
"""Generate native planner/validator schemas; no Python algorithm is embedded."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ID = {"type": ["integer", "string"], "minLength": 1}
NUMBER = {"type": "number"}
POSITIVE = {"type": "number", "exclusiveMinimum": 0}
NONNEGATIVE = {"type": "number", "minimum": 0}
BOOL = {"type": "boolean"}
TEXT = {"type": "string", "minLength": 1}
SEED = {"type": "integer", "minimum": 0}


def array(items, minimum=0):
    return {"type": "array", "items": items, "minItems": minimum}


def obj(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def choice(*values):
    return {"enum": list(values)}


def integer(minimum=1):
    return {"type": "integer", "minimum": minimum}


OPTIMIZER = {
    "optimizer": choice("gradient_descent"),
    "epochs": integer(),
    "learning_rate": POSITIVE,
    "l2": NONNEGATIVE,
    "tolerance": POSITIVE,
}
READOUT = {
    **OPTIMIZER,
    "standardize": BOOL,
    "prediction_split": choice("all", "train", "validation", "test", "inference"),
}
FILTERS = array(
    obj(
        {
            "field": TEXT,
            "op": choice(
                "eq",
                "ne",
                "lt",
                "lte",
                "gt",
                "gte",
                "in",
                "not_in",
                "contains",
                "exists",
            ),
            "value": {},
        },
        ("field", "op", "value"),
    )
)
SCHEMAS = {}
for problem in (
    "node-lookup",
    "edge-filter",
    "neighbors",
    "common-neighbors",
    "query-paths",
    "graph-aggregate",
    "query-subgraph",
):
    SCHEMAS[problem] = {
        name: FILTERS
        for name in (
            "filters",
            "vertex_filters",
            "edge_filters",
            "source_filters",
            "target_filters",
        )
    }
    SCHEMAS[problem].update(vertices=array(ID), edge_ids=array(ID))

for problem, entity in (("node-learning", "vertex"), ("graph-learning", "graph")):
    label = array(
        obj(
            {entity: ID, "value": {"type": ["integer", "string", "number"]}},
            (entity, "value"),
        )
    )
    split = obj(
        {
            "train": array(ID, 1),
            "validation": array(ID),
            "test": array(ID),
            "policy": choice("transductive"),
            "validation_labels": label,
            "test_labels": label,
        },
        ("train",),
    )
    model = {
        **READOUT,
        "architecture": choice(
            "sgc" if entity == "vertex" else "mean_graph_convolution"
        ),
        "layers": integer(),
        "direction": choice("incoming", "outgoing", "undirected_projection"),
        "self_loops": choice("replace_with_single_self_message"),
        "parallel_edges": choice("collapse"),
        "random_seed": SEED,
    }
    if entity == "vertex":
        model["architecture"] = choice("sgc", "gcn", "graphsage", "gat", "sgconv", "dgl_gcn", "dgl_graphsage", "dgl_gat", "harmonic_function", "local_global_consistency")
        model["hidden_channels"] = integer()
    if entity == "graph":
        model.update(
            architecture=choice("mean_graph_convolution", "pyg_diffpool", "pyg_gin", "pyg_sagpool",
                                "pyg_mean_graph_convolution"),
            hidden_channels={**integer(), "maximum": 128},
            max_nodes={**integer(), "maximum": 128},
            pooling_ratio={**POSITIVE, "maximum": 1},
            feature_source=choice("structural", "attributes"),
            feature_key=TEXT,
            readout=choice("sum", "mean"),
        )
    SCHEMAS[problem] = {
        "task": choice("classification", "regression"),
        "split": split,
        "training_labels" if entity == "vertex" else "graph_labels": obj(
            {"rows": label}, ("rows",)
        ),
        "model_definition": obj(model, ("architecture",)),
    }
    if entity == "vertex":
        SCHEMAS[problem]["vertex_features"] = obj(
            {
                "rows": array(
                    obj({"vertex": ID, "value": array(NUMBER, 1)}, ("vertex", "value")),
                    1,
                )
            },
            ("rows",),
        )

SCHEMAS["hypergraph-node-learning"] = {
    "model": choice("hgnn-linear-v1"),
    "model_parameters": obj({**READOUT, "layers": integer()}),
}
SCHEMAS["node-embedding"] = {
    "model": choice("line", "deepwalk", "node2vec"),
    "dimensions": integer(),
    "training_parameters": obj(
        {
            **OPTIMIZER,
            "loss": choice("full_softmax", "pyg_sgns_tied", "graphvite_sgns"),
            "optimizer": choice("gradient_descent", "sparse_adam", "sgd"),
            "walk_length": integer(),
            "walks_per_vertex": integer(),
            "window": integer(),
            "context_size": integer(2),
            "negative_samples": integer(),
            "batch_size": integer(),
            "p": POSITIVE,
            "q": POSITIVE,
            "self_loops": choice("reject", "drop", "keep"),
            "parallel_edges": choice("sum", "collapse"),
            "direction": choice("preserve", "undirected_projection"),
        }
    ),
}
SCHEMAS["knowledge-graph-embedding"] = {
    "model": choice("distmult", "transe", "rotate", "complex"),
    "dimensions": integer(),
    "training_triples": array(ID, 1),
    "validation_triples": array(
        obj({"source": ID, "type": TEXT, "target": ID}, ("source", "type", "target"))
    ),
    "training_parameters": {
        "oneOf": [
            obj({**OPTIMIZER, "loss": choice("logistic_negative_sampling"),
                 "negative_samples": integer(), "random_seed": SEED}),
            obj({"loss": choice("pykeen_slcwa_softplus"), "optimizer": choice("gradient_descent"),
                 "epochs": integer(), "learning_rate": POSITIVE, "l2": {"const": 0},
                 "negative_samples": integer(), "random_seed": SEED, "batch_size": integer()}, ("loss",)),
            obj({"loss": choice("dglke_logsigmoid"), "optimizer": choice("adagrad"),
                 "epochs": integer(), "learning_rate": POSITIVE, "l2": {"const": 0},
                 "negative_samples": {"const": 1}, "random_seed": SEED, "batch_size": {"const": 1}}, ("loss",)),
        ]
    },
}
LOCATION = obj(
    {
        "vertex": ID,
        "latitude": {"type": "number", "minimum": -90, "maximum": 90},
        "longitude": {"type": "number", "minimum": -180, "maximum": 180},
    },
    ("vertex", "latitude", "longitude"),
)
SCHEMAS["graph-geolocation"] = {
    "method_family": choice("spatial_propagation", "supervised_graph_learning"),
    "seed_locations": obj({"rows": array(LOCATION)}, ("rows",)),
    "method_definition": {"oneOf": [
        obj({
            "objective": choice("seed_location_medoid_energy", "gunrock_spatial_median"),
            "spatial_iterations": integer(),
            "metric": choice("haversine_km"),
            "max_iterations": integer(),
            "tolerance_km": NONNEGATIVE,
            "self_loops": choice("reject"),
            "parallel_edges": choice("sum"),
            "evaluation_locations": array(LOCATION),
        }, ("objective",)),
        obj({
            "objective": choice("coordinate_regression"),
            "metric": choice("haversine_km"),
            "evaluation_locations": array(LOCATION),
        }, ("objective",)),
    ]},
    "training_definition": {"oneOf": [
        {"type": "null"},
        obj({
            "architecture": choice("hb_geo_gat", "gt_geo_1gt", "gt_geo_2gt", "gt_geo_3gt"),
            "features": choice("degree_one_hot"),
            "normalization": choice("train_minmax"),
            "optimizer": choice("adam"),
            "epochs": {**integer(), "maximum": 50},
            "learning_rate": {"type": "number", "minimum": 1e-6, "maximum": 0.05},
            "seed": {**SEED, "maximum": 2147483647},
            "split": obj({
                "train": array(ID, 2), "validation": array(ID), "test": array(ID),
            }, ("train", "validation", "test")),
        }, ("architecture", "features", "normalization", "optimizer", "epochs",
            "learning_rate", "seed", "split")),
    ]},
}
SPARSE_EDGE = obj(
    {"id": ID, "source": ID, "target": ID, "weight": {"type": "number", "minimum": 0.0001, "maximum": 10000},
     "timestamp": {"type": ["integer", "string"]}, "type": {"type": "string"}, "attributes": {"type": "object"}},
    ("id", "source", "target", "weight"),
)
SCHEMAS["spectral-sparsification"] = {
    "initial_sparsifier": {
        "oneOf": [
            {"type": "null"},
            obj({
                "graph": obj({"id": TEXT, "directed": choice(False), "allows_self_loops": BOOL,
                              "allows_parallel_edges": BOOL, "attributes": {"type": "object"}},
                             ("id", "directed", "allows_self_loops", "allows_parallel_edges")),
                "vertices": array(obj({"id": ID, "type": {"type": "string"}, "label": {"type": "string"},
                                       "attributes": {"type": "object"}}, ("id",)), 3),
                "edges": array(SPARSE_EDGE, 2),
            }, ("graph", "vertices", "edges")),
        ]
    },
    "update_stream": {
        **array({"oneOf": [
            obj({"operation": choice("insert"), "edge": SPARSE_EDGE}, ("operation", "edge")),
            obj({"operation": choice("delete"), "edge_id": ID}, ("operation", "edge_id")),
        ]}),
        "maxItems": 32,
    },
}
SCHEMAS["link-prediction"] = {
    "method_parameters": {
        "anyOf": [
            obj({"max_path_length": {**integer(), "maximum": 6},
                 "damping": choice(.5, .25, .125, .0625)}),
            obj({"restart_probability": {"type": "number", "minimum": .1, "maximum": .9}}),
        ]
    },
}
SCHEMAS["graph-condensation"] = {
    "method": choice("gradient_matching_linear_sgc_v1", "gcond", "gcdm", "doscond"),
    "synthetic_vertex_budget": integer(),
    "method_parameters": obj(
        {
            **OPTIMIZER,
            "layers": integer(),
            "parallel_edges": choice("sum"),
            "downstream_epochs": integer(),
            "downstream_learning_rate": POSITIVE,
            "downstream_l2": NONNEGATIVE,
            "evaluation_seeds": array(SEED, 1),
        }
    ),
}

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--problem", action="append", choices=sorted(SCHEMAS),
                        help="Regenerate only selected schema entries, preserving other profiles")
    args = parser.parse_args()
    path = ROOT / "library/manifests/native_parameter_schemas.json"
    document = json.loads(path.read_text()) if args.problem else SCHEMAS
    if args.problem:
        for problem in args.problem:
            document[problem] = SCHEMAS[problem]
    content = json.dumps(document, indent=2, sort_keys=True) + "\n"
    if args.check:
        if not path.is_file() or path.read_text() != content:
            raise SystemExit("Native parameter schemas are stale for the selected scope")
        print("Native parameter schemas are current for the selected scope")
    else:
        path.write_text(content)
