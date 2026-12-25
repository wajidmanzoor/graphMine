"""The dataset import used by Neo4j's use-graph flow persists existing roles."""

import pytest

from graphmine_agent.analytics import InputReference
from test_datasets import library, save  # noqa: F401


@pytest.mark.parametrize("role", ["graph", "query_graph", "motif"])
def test_dataset_import_preserves_selected_graph_role(library, role):
    client, runtime, alice, _, sessions, file = library
    version = save(client, alice, file_id=file["id"])
    response = client.post(f"/api/sessions/{sessions[1]}/datasets/{version['id']}/import",
        params={"role": role}, headers=alice)
    assert response.status_code == 201, response.text
    imported = response.json()["file"]
    assert imported["role"] == role
    loaded = runtime.analytics._inputs(sessions[1], {"pattern": InputReference(file_id=imported["id"])})
    if role != "graph":
        assert loaded["pattern"]["role"] == role
    assert loaded["pattern"]["filename"] == imported["original_name"]


def test_invalid_dataset_graph_role_is_rejected(library):
    client, _, alice, _, sessions, file = library
    version = save(client, alice, file_id=file["id"])
    response = client.post(f"/api/sessions/{sessions[1]}/datasets/{version['id']}/import?role=secondary",
        headers=alice)
    assert response.status_code == 422
