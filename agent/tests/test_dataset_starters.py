"""Known database aliases share starters without any network discovery."""

from types import SimpleNamespace

import pytest

from graphmine_agent.database_datasets import default_dataset
from graphmine_agent.database_sources import validate_cypher
from graphmine_agent.dataset_starters import starter_defaults


@pytest.mark.parametrize("database, canonical", [
    ("amazon", "amazon"), ("fars", "fars"), ("fars20-22", "fars"),
    ("ml32m", "movielens-32m"), ("mlgenome", "movielens-genome"),
    ("ontime", "ontime"), ("snb100", "ldbc-snb"),
    ("stackof", "stackoverflow"), ("yelp", "yelp"), ("neo4j", None),
])
def test_named_database_selects_read_only_starter_without_connecting(database, canonical, monkeypatch):
    monkeypatch.setattr("socket.create_connection", lambda *_a, **_k: pytest.fail("Starter discovery connected to the database"))
    source = SimpleNamespace(id="iu-" + database, name=database, backend_id="iu-remote",
                             neo4j_database=database, entities=[], relationships=[])
    actual = default_dataset(source)
    for key, value in starter_defaults(canonical).items():
        assert actual[key] == value
    validate_cypher(actual["default_query"])


def test_custom_connection_named_yelp_does_not_assume_benchmark_schema():
    source = SimpleNamespace(id="custom", name="Yelp", backend_id="local", neo4j_database="yelp",
                             entities=[SimpleNamespace(label="Account", table="accounts", attributes=[])],
                             relationships=[])
    query = default_dataset(source)["default_query"]
    assert "Account" in query and "FRIEND" not in query
    validate_cypher(query)
