"""Tests that functionality keeps working after an item's (mutable) `item_id`
is changed, i.e., that relationships, blocks and versions do not depend on
the stored copies of an item's `item_id`.

There is no API route for changing an item's ID yet, so the rename is
done directly in the database.

"""

import json

import pytest

from pydatalab.models import Cell, Sample, StartingMaterial


def _rename(database, old_item_id: str, new_item_id: str) -> None:
    result = database.items.update_one({"item_id": old_item_id}, {"$set": {"item_id": new_item_id}})
    assert result.matched_count == 1


def _create(client, model) -> dict:
    response = client.post(
        "/new-sample/", json={"new_sample_data": json.loads(model.model_dump_json())}
    )
    assert response.status_code == 201, response.json
    return response.json


def test_graph_after_renaming_constituent(client, database):
    _create(client, StartingMaterial(item_id="mutid-material"))
    _create(
        client,
        Sample(
            item_id="mutid-sample",
            synthesis_constituents=[
                {
                    "item": {"item_id": "mutid-material", "type": "starting_materials"},
                    "quantity": None,
                }
            ],
        ),
    )

    _rename(database, "mutid-material", "mutid-material-renamed")

    # Outgoing relationship from the sample to the renamed material
    graph = client.get("/item-graph/mutid-sample").json
    node_ids = {node["data"]["id"] for node in graph["nodes"]}
    assert node_ids == {"mutid-sample", "mutid-material-renamed"}
    assert [(e["data"]["source"], e["data"]["target"]) for e in graph["edges"]] == [
        ("mutid-material-renamed", "mutid-sample")
    ]

    # Incoming relationship to the renamed material from the sample
    graph = client.get("/item-graph/mutid-material-renamed").json
    node_ids = {node["data"]["id"] for node in graph["nodes"]}
    assert node_ids == {"mutid-sample", "mutid-material-renamed"}
    assert len(graph["edges"]) == 1

    # Whole graph
    graph = client.get("/item-graph").json
    edges = {(e["data"]["source"], e["data"]["target"]) for e in graph["edges"]}
    assert ("mutid-material-renamed", "mutid-sample") in edges
    assert not any("mutid-material" == e[0] for e in edges)

    # The stale ID now belongs to nothing, and a new item that takes it must not
    # inherit the renamed material's relationships
    _create(client, StartingMaterial(item_id="mutid-material"))
    graph = client.get("/item-graph/mutid-material").json
    assert {node["data"]["id"] for node in graph["nodes"]} == {"mutid-material"}
    assert graph["edges"] == []

    # Parents of the sample are reported with their current ID
    item = client.get("/get-item-data/mutid-sample").json
    assert item["parent_items"] == ["mutid-material-renamed"]
    item = client.get("/get-item-data/mutid-material-renamed").json
    assert item["child_items"] == ["mutid-sample"]
    item = client.get("/get-item-data/mutid-material").json
    assert item["child_items"] == []


def test_graph_with_refcode_only_relationship(client, database):
    material = _create(client, StartingMaterial(item_id="mutid-refonly-material"))
    _create(client, Sample(item_id="mutid-refonly-sample"))
    refcode = material["sample_list_entry"]["refcode"]

    database.items.update_one(
        {"item_id": "mutid-refonly-sample"},
        {
            "$push": {
                "relationships": {
                    "relation": "parent",
                    "type": "starting_materials",
                    "refcode": refcode,
                }
            }
        },
    )

    graph = client.get("/item-graph/mutid-refonly-sample")
    assert graph.status_code == 200
    assert [(e["data"]["source"], e["data"]["target"]) for e in graph.json["edges"]] == [
        ("mutid-refonly-material", "mutid-refonly-sample")
    ]

    graph = client.get("/item-graph")
    assert graph.status_code == 200
    edges = {(e["data"]["source"], e["data"]["target"]) for e in graph.json["edges"]}
    assert ("mutid-refonly-material", "mutid-refonly-sample") in edges


def _constituent(item_id: str) -> dict:
    return {"item": {"item_id": item_id, "type": "starting_materials"}, "quantity": None}


def _graph_edges(client, item_id: str) -> set[tuple[str, str]]:
    graph = client.get(f"/item-graph/{item_id}").json
    return {(e["data"]["source"], e["data"]["target"]) for e in graph["edges"]}


@pytest.mark.parametrize(
    "model, field", [(Sample, "synthesis_constituents"), (Cell, "positive_electrode")]
)
def test_constituent_reusing_renamed_item_id(client, database, model, field):
    """A new item that takes a renamed constituent's old ID must get its own
    relationship when it is also added as a constituent.
    """
    prefix = f"mutid-reuse-{model.__name__.lower()}"
    old_id, renamed_id, holder_id = f"{prefix}-a", f"{prefix}-a-renamed", f"{prefix}-holder"

    _create(client, StartingMaterial(item_id=old_id))
    _create(client, model(item_id=holder_id, **{field: [_constituent(old_id)]}))
    _rename(database, old_id, renamed_id)
    _create(client, StartingMaterial(item_id=old_id))

    data = client.get(f"/get-item-data/{holder_id}").json["item_data"]
    data[field].append(_constituent(old_id))
    response = client.post("/save-item/", json={"item_id": holder_id, "data": data})
    assert response.status_code == 200, response.json

    assert _graph_edges(client, holder_id) == {(renamed_id, holder_id), (old_id, holder_id)}

    # The stored copy of the renamed item's ID has also been refreshed
    stored = database.items.find_one({"item_id": holder_id})["relationships"]
    assert sorted(r["item_id"] for r in stored) == sorted([old_id, renamed_id])


def test_swap_constituent_for_item_reusing_its_id(client, database):
    """Replacing a renamed constituent with a new item that has taken its old ID
    must replace the relationship, rather than keep the one to the renamed item.
    """
    _create(client, StartingMaterial(item_id="mutid-swap"))
    _create(
        client,
        Sample(item_id="mutid-swap-sample", synthesis_constituents=[_constituent("mutid-swap")]),
    )
    _rename(database, "mutid-swap", "mutid-swap-renamed")
    _create(client, StartingMaterial(item_id="mutid-swap"))

    data = client.get("/get-item-data/mutid-swap-sample").json["item_data"]
    data["synthesis_constituents"] = [_constituent("mutid-swap")]
    response = client.post("/save-item/", json={"item_id": "mutid-swap-sample", "data": data})
    assert response.status_code == 200, response.json

    assert _graph_edges(client, "mutid-swap-sample") == {("mutid-swap", "mutid-swap-sample")}
    assert _graph_edges(client, "mutid-swap-renamed") == set()


def test_blocks_after_renaming_item(client, database):
    _create(client, Sample(item_id="mutid-blocks"))
    response = client.post(
        "/add-data-block/",
        json={"block_type": "comment", "item_id": "mutid-blocks", "index": 0},
    )
    assert response.status_code == 200
    stale_block = response.json["new_block_obj"]
    block_id = stale_block["block_id"]
    assert stale_block["item_id"] == "mutid-blocks"

    # Persist the block so that it has a stored copy of the item ID
    item = client.get("/get-item-data/mutid-blocks").json["item_data"]
    response = client.post("/save-item/", json={"item_id": "mutid-blocks", "data": item})
    assert response.status_code == 200, response.json

    _rename(database, "mutid-blocks", "mutid-blocks-renamed")

    # The item's blocks are served with the current item ID
    item = client.get("/get-item-data/mutid-blocks-renamed").json["item_data"]
    assert item["blocks_obj"][block_id]["item_id"] == "mutid-blocks-renamed"

    # A block payload still carrying the stale ID can be updated when the
    # current parent is given at the top level of the request (as the webapp does)...
    response = client.post(
        "/update-block/",
        json={
            "item_id": "mutid-blocks-renamed",
            "block_data": {**stale_block, "freeform_comment": "by item_id"},
        },
    )
    assert response.status_code == 200, response.json
    assert response.json["new_block_data"]["item_id"] == "mutid-blocks-renamed"

    # ...or by refcode
    refcode = database.items.find_one({"item_id": "mutid-blocks-renamed"})["refcode"]
    response = client.post(
        "/update-block/",
        json={
            "refcode": refcode,
            "block_data": {**stale_block, "freeform_comment": "by refcode"},
        },
    )
    assert response.status_code == 200, response.json

    item = client.get("/get-item-data/mutid-blocks-renamed").json["item_data"]
    assert item["blocks_obj"][block_id]["freeform_comment"] == "by refcode"

    # Saving the item from stale block data refreshes the stored copy of the ID
    item["blocks_obj"][block_id]["item_id"] = "mutid-blocks"
    response = client.post("/save-item/", json={"item_id": "mutid-blocks-renamed", "data": item})
    assert response.status_code == 200, response.json
    stored = database.items.find_one({"item_id": "mutid-blocks-renamed"})["blocks_obj"][block_id]
    if "immutable_id" in stored and len(stored) == 1:
        stored = database.blocks.find_one({"_id": stored["immutable_id"]})["data"]
    assert stored["item_id"] == "mutid-blocks-renamed"


def test_restore_version_keeps_current_item_id(client, database):
    _create(client, Sample(item_id="mutid-version"))
    refcode = database.items.find_one({"item_id": "mutid-version"})["refcode"]

    versions = client.get(f"/items/{refcode}/versions/").json["versions"]
    version_id = versions[-1]["_id"]

    _rename(database, "mutid-version", "mutid-version-renamed")
    # Another item takes the old ID, which restoring it would collide with
    _create(client, Sample(item_id="mutid-version"))

    response = client.post(f"/items/{refcode}/restore-version/", json={"version_id": version_id})
    assert response.status_code == 200, response.json
    assert database.items.find_one({"refcode": refcode})["item_id"] == "mutid-version-renamed"


@pytest.mark.parametrize("snapshot_has_refcode", [True, False])
@pytest.mark.parametrize(
    "model, field", [(Sample, "synthesis_constituents"), (Cell, "positive_electrode")]
)
def test_restore_version_keeps_constituent_references(
    client, database, model, field, snapshot_has_refcode
):
    """Restoring a version must keep the references to its constituents, and look up
    any refcodes missing from older snapshots, so that the restored relationships
    survive the constituent being renamed afterwards.
    """
    prefix = f"mutid-restore-{model.__name__.lower()}-{snapshot_has_refcode}".lower()
    constituent_id, holder_id = f"{prefix}-a", f"{prefix}-holder"

    _create(client, StartingMaterial(item_id=constituent_id))
    _create(client, model(item_id=holder_id, **{field: [_constituent(constituent_id)]}))
    constituent_refcode = database.items.find_one({"item_id": constituent_id})["refcode"]
    refcode = database.items.find_one({"item_id": holder_id})["refcode"]
    version_id = client.get(f"/items/{refcode}/versions/").json["versions"][-1]["_id"]

    if not snapshot_has_refcode:
        result = database.item_versions.update_one(
            {"refcode": refcode}, {"$unset": {f"data.{field}.0.item.refcode": ""}}
        )
        assert result.modified_count == 1

    response = client.post(f"/items/{refcode}/restore-version/", json={"version_id": version_id})
    assert response.status_code == 200, response.json

    stored = database.items.find_one({"refcode": refcode})
    assert stored[field][0]["item"]["item_id"] == constituent_id
    assert stored[field][0]["item"]["refcode"] == constituent_refcode
    assert [r["refcode"] for r in stored["relationships"]] == [constituent_refcode]

    _rename(database, constituent_id, f"{constituent_id}-renamed")
    assert _graph_edges(client, holder_id) == {(f"{constituent_id}-renamed", holder_id)}
