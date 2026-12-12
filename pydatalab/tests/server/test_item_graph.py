"""More item graph tests (in addition to `test_graph.py`) that
are written to be more isolated from one another.

"""

import json

import pytest
from bson import ObjectId

from pydatalab.models import Sample, StartingMaterial


def test_single_starting_material(admin_client, client):
    item_id = "material"

    material = StartingMaterial(item_id=item_id)

    creation = client.post(
        "/new-sample/",
        json={"new_sample_data": json.loads(material.model_dump_json())},
    )

    assert creation.status_code == 201

    # A single material without connections should be ignored
    graph = client.get("/item-graph").json
    assert len(graph["nodes"]) == 0

    # Unless it is asked for directly
    graph = client.get(f"/item-graph/{item_id}").json
    assert len(graph["nodes"]) == 1

    # Now make a sample and connect it to the starting material; check that the
    # starting material is now shown by default
    parent = Sample(
        item_id="parent",
        synthesis_constituents=[
            {"item": {"item_id": item_id, "type": "starting_materials"}, "quantity": None}
        ],
    )

    creation = client.post(
        "/new-sample/",
        json={"new_sample_data": json.loads(parent.model_dump_json())},
    )

    assert creation.status_code == 201

    graph = client.get("/item-graph").json
    assert len(graph["nodes"]) == 2
    assert len(graph["edges"]) == 1

    # From both the starting material and the sample
    graph = client.get(f"/item-graph/{item_id}").json
    assert len(graph["nodes"]) == 2
    assert len(graph["edges"]) == 1

    # From both the starting material and the sample
    graph = client.get("/item-graph/parent").json
    assert len(graph["nodes"]) == 2
    assert len(graph["edges"]) == 1

    # Now add a few more samples in a chain and check that only the relevant ones are shown
    child = Sample(
        item_id="child",
        synthesis_constituents=[
            {"item": {"item_id": "parent", "type": "samples"}, "quantity": None}
        ],
    )

    creation = client.post(
        "/new-sample/",
        json={"new_sample_data": json.loads(child.model_dump_json())},
    )

    grandchild = Sample(
        item_id="grandchild",
        synthesis_constituents=[
            {"item": {"item_id": "child", "type": "samples"}, "quantity": None}
        ],
    )

    creation = client.post(
        "/new-sample/",
        json={"new_sample_data": json.loads(grandchild.model_dump_json())},
    )

    great_grandchild = Sample(
        item_id="great-grandchild",
        synthesis_constituents=[
            {"item": {"item_id": "grandchild", "type": "samples"}, "quantity": None}
        ],
    )

    creation = client.post(
        "/new-sample/",
        json={"new_sample_data": json.loads(great_grandchild.model_dump_json())},
    )

    graph = client.get("/item-graph").json
    assert len(graph["nodes"]) == 5
    assert len(graph["edges"]) == 4

    # Check for bug where this behaviour was inconsistent between admin and non-admin users
    # Admin needs ?sudo=1 to see items not created by them (super-user mode)
    graph = admin_client.get("/item-graph/great-grandchild?sudo=1").json
    assert len(graph["nodes"]) == 2
    assert len(graph["edges"]) == 1

    # Add an admin only item and check that the non-admin user still sees the same graph
    admin_great_great_grandchild = Sample(
        item_id="admin-great-great-grandchild",
        synthesis_constituents=[
            {"item": {"item_id": "great-grandchild", "type": "samples"}, "quantity": None}
        ],
    )

    creation = admin_client.post(
        "/new-sample/",
        json={"new_sample_data": json.loads(admin_great_great_grandchild.model_dump_json())},
    )

    graph = admin_client.get("/item-graph/great-grandchild?sudo=1").json
    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 2

    graph = client.get("/item-graph/great-grandchild").json
    assert len(graph["nodes"]) == 2
    assert len(graph["edges"]) == 1

    # Put node in a collection and see if its shown
    response = admin_client.put(
        "/collections",
        json={
            "data": {
                "collection_id": "test-collection",
                "starting_members": [{"item_id": "great-grandchild"}],
            }
        },
    )
    assert response.status_code == 201

    client_collection_graph = client.get("/item-graph?collection_id=test-collection").json
    assert client_collection_graph["status"] == "error"

    collection_graph = admin_client.get("/item-graph?collection_id=test-collection&sudo=1").json
    assert len(collection_graph["nodes"]) == 1
    assert len(collection_graph["edges"]) == 0

    graph = client.get("/item-graph/great-grandchild?hide_collections=false").json
    assert len(graph["nodes"]) == 2
    assert len(graph["edges"]) == 1

    admin_graph = admin_client.get(
        "/item-graph/great-grandchild?hide_collections=false&sudo=1"
    ).json
    assert len(admin_graph["nodes"]) == 4
    assert len(admin_graph["edges"]) == 3


def _create(client, item):
    response = client.post(
        "/new-sample/", json={"new_sample_data": json.loads(item.model_dump_json())}
    )
    assert response.status_code == 201, response.json


def _users(graph):
    return {n["data"]["id"]: n["data"] for n in graph["nodes"] if n["data"]["type"] == "users"}


def _creator_edges(graph):
    return {
        (e["data"]["source"], e["data"]["target"])
        for e in graph["edges"]
        if e["data"].get("type") == "creator"
    }


def _item_ids(graph):
    return {n["data"]["id"] for n in graph["nodes"] if n["data"]["type"] != "users"}


@pytest.fixture
def user_node(user_id):
    return f"User: {user_id}"


@pytest.fixture
def admin_node(admin_user_id):
    return f"User: {admin_user_id}"


@pytest.fixture
def graph_items(client, admin_client, database, user_id, admin_user_id):
    """A user's two samples (one shared with the admin) that were made from a starting
    material, a starting material that is not connected to anything, and an admin's sample."""
    database.items.delete_many({})
    _create(client, StartingMaterial(item_id="material"))
    _create(client, StartingMaterial(item_id="unconnected-material"))
    _create(
        client,
        Sample(
            item_id="own",
            synthesis_constituents=[
                {"item": {"item_id": "material", "type": "starting_materials"}, "quantity": None}
            ],
        ),
    )
    _create(client, Sample(item_id="shared"))
    database.items.update_one(
        {"item_id": "shared"}, {"$set": {"creator_ids": [user_id, admin_user_id]}}
    )
    _create(admin_client, Sample(item_id="admin-only"))


@pytest.mark.parametrize("query", ["", "?show_users=false"])
def test_users_are_opt_in(client, graph_items, query):
    for url in ("/item-graph", "/item-graph/own"):
        graph = client.get(f"{url}{query}").json
        assert graph["nodes"]
        assert not _users(graph)
        assert not _creator_edges(graph)


def test_users_linked_to_their_items(client, database, graph_items, user_id, user_node, admin_node):
    graph = client.get("/item-graph?show_users=true").json

    # Every user is drawn once, however many items they have
    assert len([n for n in graph["nodes"] if n["data"]["type"] == "users"]) == 2
    assert set(_users(graph)) == {user_node, admin_node}

    # The starting material is drawn, but not linked to the user that added it, and
    # showing users does not count as a connection for the one that was hidden
    assert _creator_edges(graph) == {
        (user_node, "own"),
        (user_node, "shared"),
        (admin_node, "shared"),
    }
    assert _item_ids(graph) == {"material", "own", "shared"}
    assert _item_ids(graph) == _item_ids(client.get("/item-graph").json)

    # Only non-sensitive information is included
    user = database.users.find_one({"_id": user_id})
    assert _users(graph)[user_node] == {
        "id": user_node,
        "name": user["display_name"],
        "type": "users",
        "gravatar_hash": user.get("gravatar_hash"),
    }


def test_users_only_shown_for_readable_items(
    client, admin_client, another_client, graph_items, user_node, admin_node
):
    # Only the (public) starting materials are readable by others, so no-one is shown
    graph = another_client.get("/item-graph?show_users=true").json
    assert not _users(graph)

    # Admins see everyone's items only in super-user mode
    graph = admin_client.get("/item-graph?show_users=true").json
    assert (user_node, "own") not in _creator_edges(graph)

    graph = admin_client.get("/item-graph?show_users=true&sudo=1").json
    assert {(user_node, "own"), (admin_node, "admin-only")} <= _creator_edges(graph)


def test_users_do_not_extend_the_graph_of_an_item(client, graph_items, user_node):
    """The user's other items should not be pulled in."""
    graph = client.get("/item-graph/own?show_users=true&max_depth=3").json
    assert _item_ids(graph) == {"own", "material"}
    assert _creator_edges(graph) == {(user_node, "own")}


def test_creators_without_an_account_are_skipped(client, database, graph_items, user_id, user_node):
    database.items.update_one({"item_id": "own"}, {"$set": {"creator_ids": [user_id, ObjectId()]}})
    graph = client.get("/item-graph/own?show_users=true").json
    assert set(_users(graph)) == {user_node}
    assert _creator_edges(graph) == {(user_node, "own")}
