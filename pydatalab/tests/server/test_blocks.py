import datetime
import sys
from pathlib import Path

import pytest
from bson import ObjectId

from pydatalab.apps import BLOCK_TYPES, BLOCKS


def test_get_all_available_block_types():
    """Test that we can enumerate all available block types."""
    assert len(BLOCKS) > 0
    assert len(BLOCK_TYPES) > 0

    for block_class in BLOCKS:
        assert block_class.blocktype is not None
        assert block_class.name is not None
        assert block_class.description is not None, (
            f"{block_class.blocktype} is missing a description"
        )
        assert block_class.blocktype in BLOCK_TYPES
        assert BLOCK_TYPES[block_class.blocktype] == block_class


@pytest.mark.parametrize("block_type", list(BLOCK_TYPES.keys()))
def test_create_sample_with_each_block_type(admin_client, block_type, default_sample_dict):
    """Test creating a sample and adding each available block type via API."""
    sample_id = f"test_sample_with_{block_type.replace('-', '_')}"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201, f"Failed to create sample for {block_type}: {response.json}"
    assert response.json["status"] == "success"

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": sample_id,
            "index": 0,
        },
    )

    assert response.status_code == 200, f"Failed to add {block_type} block: {response.json}"
    assert response.json["status"] == "success"
    assert response.json["new_block_obj"]
    assert response.json["new_block_obj"]["blocktype"] == block_type
    assert response.json["new_block_insert_index"] == 0

    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200
    assert response.json["status"] == "success"

    item_data = response.json["item_data"]
    assert "blocks_obj" in item_data
    assert len(item_data["blocks_obj"]) == 1
    first_block = next(iter(item_data["blocks_obj"].values()))
    assert first_block["blocktype"] == block_type


def test_invalid_block_type(admin_client, default_sample_dict):
    """Test that invalid block types are rejected."""
    sample_id = "test_sample_invalid_block"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": "nonexistent_block_type",
            "item_id": sample_id,
            "index": 0,
        },
    )

    assert response.status_code == 501
    assert "Invalid block type" in response.json["message"]


def test_add_multiple_blocks_to_sample(admin_client, default_sample_dict):
    """Test adding multiple different block types to the same sample."""
    sample_id = "test_sample_multiple_blocks"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201

    block_types_to_test = list(BLOCK_TYPES.keys())[:3]
    block_ids = []

    for i, block_type in enumerate(block_types_to_test):
        response = admin_client.post(
            "/add-data-block/",
            json={
                "block_type": block_type,
                "item_id": sample_id,
                "index": i,
            },
        )

        assert response.status_code == 200, f"Failed to add {block_type} block at index {i}"
        assert response.json["status"] == "success"
        block_ids.append(response.json["new_block_obj"]["block_id"])

    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200

    item_data = response.json["item_data"]
    assert len(item_data["blocks_obj"]) == len(block_types_to_test)
    assert len(item_data["display_order"]) == len(block_types_to_test)

    added_block_types = [block["blocktype"] for block in item_data["blocks_obj"].values()]
    for block_type in block_types_to_test:
        assert block_type in added_block_types


def test_block_permissions(client, admin_client, unauthenticated_client, default_sample_dict):
    """Test that normal users can add blocks to samples they have access to, but unauthenticated users cannot,
    and that a user with read access to an item (e.g., via a shared group) can update its blocks,
    even if they are not its creator.

    """
    sample_id = "test_sample_user_permissions"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    # Create sample with normal user
    response = client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201

    block_type = list(BLOCK_TYPES.keys())[0]

    response = client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": sample_id,
            "index": 0,
        },
    )
    assert response.status_code == 200
    assert response.json["status"] == "success"

    second_block_type = list(BLOCK_TYPES.keys())[1] if len(BLOCK_TYPES) > 1 else block_type
    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": second_block_type,
            "item_id": sample_id,
            "index": 1,
        },
    )
    assert response.status_code == 200
    assert response.json["status"] == "success"

    response = unauthenticated_client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": sample_id,
            "index": 2,
        },
    )
    assert response.status_code == 401

    sample_id = "test_sample_admin_permissions"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    # Create sample with normal user
    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201

    block_type = list(BLOCK_TYPES.keys())[0]

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": sample_id,
            "index": 0,
        },
    )
    assert response.status_code == 200
    assert response.json["status"] == "success"
    block_id = response.json["new_block_obj"]["block_id"]

    response = admin_client.post(
        "/update-block/",
        json={
            "block_data": {
                "block_id": block_id,
                "item_id": sample_id,
                "blocktype": block_type,
                "freeform_comment": "Admin updated comment",
            }
        },
    )

    # `client` shares a group with `admin_client` (via `default_sample_dict`), so it has read
    # access to this item and is currently permitted to update its blocks, even though it is
    # not the creator. This is intentionally relaxed for now (to allow rendering/collaboration)
    # and should be tightened once block permissions are refactored.
    read_access_response = client.post(
        "/update-block/",
        json={
            "block_data": {
                "block_id": block_id,
                "item_id": sample_id,
                "blocktype": block_type,
                "freeform_comment": "User updated comment",
            }
        },
    )

    assert read_access_response.status_code == 200
    # The reader sees the processed result, but it is not saved to the item
    assert read_access_response.json["new_block_data"]["freeform_comment"] == "User updated comment"
    stored_blocks = admin_client.get(f"/get-item-data/{sample_id}").json["item_data"]["blocks_obj"]
    assert stored_blocks[block_id]["freeform_comment"] == "Admin updated comment"


def _setup_item_for_block_update(
    database, admin_client, access, storage, owner_id, reader_id, group_id
):
    """Insert an item that `reader_id` can access in the given way, with a
    single comment block stored in the given form, and return
    `(item_id, block_id)`.

    """
    item_id = f"block-update-{access}-{storage}"
    database.items.delete_many({"item_id": item_id})
    database.collections.delete_many({"collection_id": f"coll-{item_id}"})

    item = {
        "item_id": item_id,
        "refcode": f"test:{item_id}",
        "type": "samples",
        "creator_ids": [owner_id],
        "group_ids": [],
        "blocks_obj": {},
        "display_order": [],
    }

    if access == "group":
        item["group_ids"] = [group_id]
    elif access == "collection":
        collection_id = ObjectId()
        database.collections.insert_one(
            {
                "_id": collection_id,
                "collection_id": f"coll-{item_id}",
                "type": "collections",
                "creator_ids": [reader_id],
            }
        )
        item["relationships"] = [
            {"type": "collections", "immutable_id": collection_id, "relation": "is_part_of"}
        ]
    elif access == "creatorless":
        item["creator_ids"] = []
    elif access == "creator":
        item["creator_ids"] = [owner_id, reader_id]
    elif access == "inventory_group":
        item["type"] = "starting_materials"
        item["group_ids"] = [group_id]
    elif access == "inventory_ungrouped":
        item["type"] = "starting_materials"
    else:
        raise ValueError(access)

    if storage == "embedded":
        block_id = f"blk{access}".replace("_", "")
        item["blocks_obj"][block_id] = {
            "blocktype": "comment",
            "block_id": block_id,
            "item_id": item_id,
            "freeform_comment": "Original comment",
        }
        item["display_order"] = [block_id]
        database.items.insert_one(item)
        return item_id, block_id

    # Referenced (separated) blocks are created through the API
    database.items.insert_one(item)
    response = admin_client.post(
        "/add-data-block/", json={"block_type": "comment", "item_id": item_id, "index": 0}
    )
    assert response.status_code == 200, response.json
    block_id = response.json["new_block_obj"]["block_id"]
    response = admin_client.post(
        "/update-block/",
        json={
            "block_data": {
                "block_id": block_id,
                "item_id": item_id,
                "blocktype": "comment",
                "freeform_comment": "Original comment",
            }
        },
    )
    assert response.status_code == 200, response.json
    from pydatalab.blocks.store import is_block_reference

    assert is_block_reference(database.items.find_one({"item_id": item_id})["blocks_obj"][block_id])
    return item_id, block_id


@pytest.mark.parametrize("storage", ["embedded", "referenced"])
@pytest.mark.parametrize(
    "access, should_save",
    [
        ("group", False),
        ("collection", False),
        ("creatorless", False),
        ("creator", True),
        ("inventory_group", True),
        ("inventory_ungrouped", True),
    ],
)
def test_block_updates_only_saved_with_write_access(
    access,
    should_save,
    storage,
    app,
    client,
    admin_client,
    database,
    another_user_id,
    user_id,
    group_id,
):
    """Users who can read an item (through a group, a collection, or because it has no
    creators) can process its blocks, but only users with write access (creators, and
    group members for inventory items) have the result saved to the database.

    """
    item_id, block_id = _setup_item_for_block_update(
        database, admin_client, access, storage, another_user_id, user_id, group_id
    )

    response = client.post(
        "/update-block/",
        json={
            "block_data": {
                "block_id": block_id,
                "item_id": item_id,
                "blocktype": "comment",
                "freeform_comment": "Reader comment",
            }
        },
    )
    assert response.status_code == 200, response.json
    assert response.json["new_block_data"]["freeform_comment"] == "Reader comment"

    with app.test_request_context():
        from pydatalab.blocks.store import load_blocks_obj

        stored = load_blocks_obj(database.items.find_one({"item_id": item_id}))[block_id]

    expected = "Reader comment" if should_save else "Original comment"
    assert stored["freeform_comment"] == expected


def test_add_block_to_nonexistent_item(admin_client):
    """Test that adding a block to a nonexistent item fails gracefully."""
    block_type = list(BLOCK_TYPES.keys())[0]

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": "nonexistent_item_id",
            "index": 0,
        },
    )

    assert response.status_code == 400
    assert "Update failed" in response.json["message"]


def test_block_info_endpoint_contains_all_blocks(client):
    """Test that the /info/blocks endpoint returns all available block types."""
    response = client.get("/info/blocks")
    assert response.status_code == 200

    returned_block_types = {block["id"] for block in response.json["data"]}
    expected_block_types = set(BLOCK_TYPES.keys())

    assert expected_block_types.issubset(returned_block_types), (
        f"Missing block types in /info/blocks: {expected_block_types - returned_block_types}"
    )


def test_block_type_allow_list_controls_availability(
    admin_client, default_sample_dict, monkeypatch
):
    """The deployment allowlist controls installed block availability."""
    from pydatalab.config import CONFIG

    monkeypatch.setattr(CONFIG, "BLOCK_TYPE_ALLOW_LIST", ["comment"])

    response = admin_client.get("/info/blocks")
    assert response.status_code == 200
    block_info = {block["id"]: block["attributes"] for block in response.json["data"]}
    assert block_info["comment"]["available"] is True
    assert block_info["xrd"]["available"] is False

    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = "test_block_type_allow_list"
    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": "xrd",
            "item_id": sample_data["item_id"],
            "index": 0,
        },
    )
    assert response.status_code == 403
    assert "not available in this deployment" in response.json["message"]

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": "comment",
            "item_id": sample_data["item_id"],
            "index": 0,
        },
    )
    assert response.status_code == 200


def test_existing_block_remains_functional_when_restricted(
    admin_client, default_sample_dict, monkeypatch
):
    from pydatalab.config import CONFIG

    monkeypatch.setattr(CONFIG, "BLOCK_TYPE_ALLOW_LIST", ["comment"])
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = "test_existing_restricted_block"
    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": "comment",
            "item_id": sample_data["item_id"],
            "index": 0,
        },
    )
    assert response.status_code == 200
    block_data = response.json["new_block_obj"]

    monkeypatch.setattr(CONFIG, "BLOCK_TYPE_ALLOW_LIST", [])
    block_data["freeform_comment"] = "Updated after restriction"
    response = admin_client.post("/update-block/", json={"block_data": block_data})
    assert response.status_code == 200

    response = admin_client.get(f"/get-item-data/{sample_data['item_id']}")
    assert response.status_code == 200
    stored_block = response.json["item_data"]["blocks_obj"][block_data["block_id"]]
    assert stored_block["freeform_comment"] == "Updated after restriction"


def test_uninstalled_block_types_rejected_when_allow_lists_set(
    admin_client, default_sample_dict, monkeypatch
):
    from pydatalab.config import CONFIG, ItemTypeAllowListEntry

    monkeypatch.setattr(CONFIG, "BLOCK_TYPE_ALLOW_LIST", None)
    monkeypatch.setattr(CONFIG, "ITEM_TYPE_ALLOW_LIST", None)

    item_id = "test_uninstalled_block_allow_lists"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = item_id
    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201, response.json

    def save_with_uninstalled_block(block_id):
        item_data = admin_client.get(f"/get-item-data/{item_id}").json["item_data"]
        item_data["blocks_obj"][block_id] = {
            "block_id": block_id,
            "blocktype": "missing-plugin-block",
            "item_id": item_id,
        }
        item_data["display_order"].append(block_id)
        return admin_client.post("/save-item/", json={"item_id": item_id, "data": item_data})

    # Without any allow list, unknown blocks are still stored as `notsupported`
    response = save_with_uninstalled_block("unknownblock000")
    assert response.status_code == 200, response.json

    monkeypatch.setattr(CONFIG, "BLOCK_TYPE_ALLOW_LIST", ["comment"])
    response = save_with_uninstalled_block("unknownblock001")
    assert response.status_code == 403

    monkeypatch.setattr(CONFIG, "BLOCK_TYPE_ALLOW_LIST", None)
    monkeypatch.setattr(
        CONFIG,
        "ITEM_TYPE_ALLOW_LIST",
        [ItemTypeAllowListEntry(type="samples", block_type_allow_list=None)],
    )
    response = save_with_uninstalled_block("unknownblock002")
    assert response.status_code == 403

    # The block accepted before the restriction remains saveable
    item_data = admin_client.get(f"/get-item-data/{item_id}").json["item_data"]
    assert "unknownblock000" in item_data["blocks_obj"]
    response = admin_client.post("/save-item/", json={"item_id": item_id, "data": item_data})
    assert response.status_code == 200, response.json


def test_unknown_block_types_warn_and_are_ignored(monkeypatch):
    from pydatalab.apps import warn_for_unknown_block_types
    from pydatalab.config import CONFIG
    from pydatalab.logger import LOGGER

    warning_messages = []
    monkeypatch.setattr(CONFIG, "BLOCK_TYPE_ALLOW_LIST", ["comment", "missing-plugin-block"])
    monkeypatch.setattr(
        LOGGER,
        "warning",
        lambda message, *args: warning_messages.append(message % args),
    )

    warn_for_unknown_block_types()

    assert warning_messages == [
        "Ignoring unknown block types in BLOCK_TYPE_ALLOW_LIST: missing-plugin-block"
    ]


def test_item_type_block_allow_list_is_enforced_for_new_blocks(
    admin_client, default_sample_dict, monkeypatch
):
    from pydatalab.config import CONFIG, ItemTypeAllowListEntry

    monkeypatch.setattr(CONFIG, "BLOCK_TYPE_ALLOW_LIST", ["comment", "xrd"])
    monkeypatch.setattr(
        CONFIG,
        "ITEM_TYPE_ALLOW_LIST",
        [
            ItemTypeAllowListEntry(
                type="samples",
                block_type_allow_list=["comment", "media"],
            )
        ],
    )

    initial_item_id = "item-block-allow-list-initial"
    initial_xrd = BLOCK_TYPES["xrd"](item_id=initial_item_id)
    initial_sample = default_sample_dict.copy()
    initial_sample.update(
        {
            "item_id": initial_item_id,
            "blocks_obj": {initial_xrd.block_id: initial_xrd.to_db()},
            "display_order": [initial_xrd.block_id],
        }
    )
    response = admin_client.post("/new-sample/", json=initial_sample)
    assert response.status_code == 403

    item_id = "item-block-allow-list-existing"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = item_id
    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201, response.json

    response = admin_client.post(
        "/add-data-block/",
        json={"block_type": "media", "item_id": item_id, "index": 0},
    )
    assert response.status_code == 403

    response = admin_client.post(
        "/add-data-block/",
        json={"block_type": "comment", "item_id": item_id, "index": 0},
    )
    assert response.status_code == 200, response.json
    existing_block = response.json["new_block_obj"]

    response = admin_client.get(f"/get-item-data/{item_id}")
    assert response.status_code == 200
    item_data = response.json["item_data"]
    new_xrd = BLOCK_TYPES["xrd"](item_id=item_id)
    item_data["blocks_obj"][new_xrd.block_id] = new_xrd.to_db()
    item_data["display_order"].append(new_xrd.block_id)
    response = admin_client.post(
        "/save-item/",
        json={"item_id": item_id, "data": item_data},
    )
    assert response.status_code == 403

    monkeypatch.setattr(CONFIG, "ITEM_TYPE_ALLOW_LIST", [])
    response = admin_client.post(
        "/add-data-block/",
        json={"block_type": "comment", "item_id": item_id, "index": 0},
    )
    assert response.status_code == 403

    existing_block["freeform_comment"] = "Existing block still works"
    response = admin_client.post("/update-block/", json={"block_data": existing_block})
    assert response.status_code == 200, response.json


@pytest.mark.parametrize("batch", [False, True], ids=["single", "batch"])
def test_create_item_ignores_blocks(client, database, batch):
    """New items start without blocks: blocks sent when creating an item are not stored,
    so that, e.g., Bokeh plots (which can contain JavaScript) only come from block code.
    """
    item_id = f"create-item-ignores-blocks-{batch}"
    block_id = "generatedblock0"
    sample = {
        "item_id": item_id,
        "type": "samples",
        "display_order": [block_id],
        "blocks_obj": {
            block_id: {
                "blocktype": "comment",
                "block_id": block_id,
                "item_id": item_id,
                "freeform_comment": "keep me",
                "metadata": {"keep": "me"},
                "bokeh_plot_data": {"doc": "from the client"},
                "b64_encoded_image": {"file": "from the client"},
            }
        },
    }

    if batch:
        response = client.post("/new-samples/", json={"new_sample_datas": [sample]})
        assert response.status_code == 207, response.json
    else:
        response = client.post("/new-sample/", json=sample)
        assert response.status_code == 201, response.json

    stored_item = database.items.find_one({"item_id": item_id})
    version = database.item_versions.find_one({"refcode": stored_item["refcode"]})
    response = client.get(f"/get-item-data/{item_id}")
    assert response.status_code == 200, response.json

    for item in (stored_item, version["data"], response.json["item_data"]):
        assert not item.get("blocks_obj")
        assert not item.get("display_order")
    assert database.blocks.count_documents({"block_id": block_id}) == 0

    # Blocks can still be added afterwards in the usual way
    response = client.post(
        "/add-data-block/", json={"block_type": "comment", "item_id": item_id, "index": 0}
    )
    assert response.status_code == 200, response.json
    response = client.get(f"/get-item-data/{item_id}")
    assert len(response.json["item_data"]["blocks_obj"]) == 1


def test_unknown_item_block_types_warn_and_are_ignored(monkeypatch):
    from pydatalab.apps import warn_for_unknown_block_types
    from pydatalab.config import CONFIG, ItemTypeAllowListEntry
    from pydatalab.logger import LOGGER

    warning_messages = []
    monkeypatch.setattr(CONFIG, "BLOCK_TYPE_ALLOW_LIST", None)
    monkeypatch.setattr(
        CONFIG,
        "ITEM_TYPE_ALLOW_LIST",
        [
            ItemTypeAllowListEntry(
                type="samples",
                block_type_allow_list=["comment", "missing-plugin-block"],
            )
        ],
    )
    monkeypatch.setattr(
        LOGGER,
        "warning",
        lambda message, *args: warning_messages.append(message % args),
    )

    warn_for_unknown_block_types()

    assert warning_messages == [
        "Ignoring unknown block types for item type 'samples' in ITEM_TYPE_ALLOW_LIST: "
        "missing-plugin-block"
    ]


def test_uvvis_block_lifecycle(admin_client, default_sample_dict, example_data_dir):
    block_type = "uv-vis"

    sample_id = f"test_sample_with_files-{block_type}-lifecycle"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": sample_id,
            "index": 0,
        },
    )

    assert response.status_code == 200, f"Failed to add {block_type} block: {response.json}"
    assert response.json["status"] == "success"

    block_data = response.json["new_block_obj"]
    block_id = block_data["block_id"]

    uvvis_folder = example_data_dir / "UV-Vis"

    example_files = uvvis_folder.glob("*")
    example_file_ids = []

    for example_file in example_files:
        with open(example_file, "rb") as f:
            response = admin_client.post(
                "/upload-file/",
                buffered=True,
                content_type="multipart/form-data",
                data={
                    "item_id": sample_id,
                    "file": [(f, example_file.name)],
                    "type": "application/octet-stream",
                    "replace_file": "null",
                    "relativePath": "null",
                },
            )
            assert response.status_code == 201, f"Failed to upload {example_file.name}"
            assert response.json["status"] == "success"
            file_id = response.json["file_id"]
            example_file_ids.append(file_id)

    assert len(example_file_ids) == 3

    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200
    item_data = response.json["item_data"]
    block_data = item_data["blocks_obj"][block_id]
    block_data["file_id"] = example_file_ids[0]
    block_data["selected_file_order"] = example_file_ids

    response = admin_client.post("/update-block/", json={"block_data": block_data})

    assert response.status_code == 200
    web_block = response.json["new_block_data"]
    assert web_block["file_id"] == example_file_ids[0]
    assert "bokeh_plot_data" in web_block
    assert web_block.get("errors") is None


def test_echem_block_lifecycle(
    admin_client, default_sample_dict, example_data_dir, files_directory, database
):
    block_type = "cycle"

    sample_id = f"test_sample_with_files-{block_type}-lifecycle"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": sample_id,
            "index": 0,
        },
    )

    assert response.status_code == 200, f"Failed to add {block_type} block: {response.json}"
    assert response.json["status"] == "success"

    block_data = response.json["new_block_obj"]
    block_id = block_data["block_id"]

    # Upload multiple echem files
    echem_folder = example_data_dir / "echem"
    example_files = list(echem_folder.glob("*.mpr"))[:2]
    example_file_ids = []

    for example_file in example_files:
        with open(example_file, "rb") as f:
            response = admin_client.post(
                "/upload-file/",
                buffered=True,
                content_type="multipart/form-data",
                data={
                    "item_id": sample_id,
                    "file": [(f, example_file.name)],
                    "type": "application/octet-stream",
                    "replace_file": "null",
                    "relativePath": "null",
                },
            )
            assert response.status_code == 201, f"Failed to upload {example_file.name}"
            assert response.json["status"] == "success"
            file_ids = response.json["file_id"]
            example_file_ids.append(file_ids)

    assert len(example_file_ids) == 2

    # Update block with multiple file_ids
    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200
    item_data = response.json["item_data"]
    block_data = item_data["blocks_obj"][block_id]
    block_data["mode"] = "multi"
    block_data["file_ids"] = example_file_ids

    response = admin_client.post("/update-block/", json={"block_data": block_data})
    assert response.status_code == 200
    web_block = response.json["new_block_data"]

    assert "bokeh_plot_data" in web_block
    assert web_block["bokeh_plot_data"] is not None
    assert web_block.get("errors") is None

    # Update block with comparison files (use single mode + comparison_file_ids)
    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200
    item_data = response.json["item_data"]
    block_data = item_data["blocks_obj"][block_id]
    block_data["mode"] = "single"
    block_data["file_ids"] = [example_file_ids[0]]
    block_data["comparison_file_ids"] = [example_file_ids[1]]

    response = admin_client.post("/update-block/", json={"block_data": block_data})
    assert response.status_code == 200
    web_block = response.json["new_block_data"]

    assert "bokeh_plot_data" in web_block
    assert web_block["bokeh_plot_data"] is not None
    assert web_block.get("errors") is None

    # Test for only one file_id
    block_data["mode"] = "single"
    block_data["file_ids"] = [example_file_ids[0]]

    response = admin_client.post("/update-block/", json={"block_data": block_data})
    assert response.status_code == 200
    web_block = response.json["new_block_data"]
    assert "bokeh_plot_data" in web_block
    assert web_block["bokeh_plot_data"] is not None
    assert web_block.get("errors") is None

    # Now back to single mode on a single file
    block_data = item_data["blocks_obj"][block_id]
    block_data["mode"] = "single"
    block_data["file_ids"] = [example_file_ids[0]]
    block_data["comparison_file_ids"] = []

    response = admin_client.post("/update-block/", json={"block_data": block_data})
    assert response.status_code == 200
    web_block = response.json["new_block_data"]

    # Check the cache exists
    expected_cache_loc = (
        files_directory
        / example_file_ids[0]
        / (str(example_files[0].stem.removesuffix(".mpr") + "_cached.bdf.parquet"))
    )
    assert expected_cache_loc.exists()
    mtime = expected_cache_loc.stat().st_mtime
    update = database.files.update_one(
        {"_id": ObjectId(example_file_ids[0])},
        {"$set": {"last_modified": datetime.datetime.now(tz=datetime.timezone.utc).isoformat()}},
    )
    assert update.modified_count == 1, "Failed to update file last_modified in database"

    # Try to update the block again with the same file - should trigger a cache refresh and update the mtime
    block_data = item_data["blocks_obj"][block_id]
    block_data["mode"] = "single"
    block_data["file_ids"] = [example_file_ids[0]]
    block_data["comparison_file_ids"] = []

    response = admin_client.post("/update-block/", json={"block_data": block_data})
    assert response.status_code == 200
    web_block = response.json["new_block_data"]

    # Check the cache exists
    assert expected_cache_loc.exists()
    new_mtime = expected_cache_loc.stat().st_mtime
    assert new_mtime > mtime, "Cache file was not updated on block update with same file"


def test_xrd_block_lifecycle(admin_client, client, user_id, default_sample_dict, example_data_dir):
    from pydatalab.apps.xrd import XRDBlock

    block_type = "xrd"

    sample_id = f"test_sample_with_files-{block_type}-lifecycle"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    refcode = response.json["sample_list_entry"]["refcode"]

    response = admin_client.patch(
        f"/items/{refcode}/permissions", json={"creators": [{"immutable_id": str(user_id)}]}
    )

    assert response.status_code == 200

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": sample_id,
            "index": 0,
        },
    )

    assert response.status_code == 200, f"Failed to add {block_type} block: {response.json}"
    assert response.json["status"] == "success"

    block_data = response.json["new_block_obj"]
    block_id = block_data["block_id"]

    block_file = "XRD/cod_9004112.cif"

    example_file = example_data_dir / block_file

    with open(example_file, "rb") as f:
        response = admin_client.post(
            "/upload-file/",
            buffered=True,
            content_type="multipart/form-data",
            data={
                "item_id": sample_id,
                "file": [(f, example_file.name)],
                "type": "application/octet-stream",
                "replace_file": "null",
                "relativePath": "null",
            },
        )

    assert response.status_code == 201, f"Failed to upload {example_file.name}"
    assert response.json["status"] == "success"
    file_id = response.json["file_id"]

    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200
    item_data = response.json["item_data"]
    block_data = item_data["blocks_obj"][block_id]
    block_data["file_id"] = file_id
    block_data["wavelength"] = 2.0

    response = admin_client.post("/update-block/", json={"block_data": block_data})

    web_block = response.json["new_block_data"]
    assert "bokeh_plot_data" in web_block
    assert "computed" in web_block
    assert web_block["wavelength"] == 2.0
    assert "peak_data" in web_block["computed"]
    assert "file_id" in web_block
    assert web_block["file_id"] == file_id
    assert web_block.get("errors") is None

    # Check a non-admin creator can also see the block
    response = client.post("/update-block/", json={"block_data": block_data})

    assert "new_block_data" in response.json
    web_block = response.json["new_block_data"]
    assert "bokeh_plot_data" in web_block
    assert "computed" in web_block
    assert web_block["wavelength"] == 2.0
    assert "peak_data" in web_block["computed"]
    assert "file_id" in web_block
    assert web_block["file_id"] == file_id
    assert web_block.get("errors") is None

    block = XRDBlock.from_web(web_block)
    db = block.to_db()
    # 'computed' keys should be dropped when loading from web
    assert "bokeh_plot_data" not in db
    assert "computed" not in db
    assert db["wavelength"] == 2.0

    # But they should still be in the database
    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200

    item_data = response.json["item_data"]
    assert response.json["status"] == "success"
    assert "blocks_obj" in item_data
    block = item_data["blocks_obj"][block_id]
    assert "computed" in block
    assert "peak_data" in block["computed"]
    assert block["wavelength"] == 2.0

    # Now check that an event can also change the wavelength
    response = admin_client.post(
        "/update-block/",
        json={
            "block_data": {"block_id": block_id, "item_id": sample_id, "blocktype": "xrd"},
            "event_data": {
                "block_id": block_id,
                "event_name": "set_wavelength",
                "wavelength": "1.5",
            },
        },
    )
    assert response.status_code == 200

    # But they should still be in the database
    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200

    item_data = response.json["item_data"]
    assert response.json["status"] == "success"
    assert "blocks_obj" in item_data
    block = item_data["blocks_obj"][block_id]
    assert "computed" in block
    assert "peak_data" in block["computed"]
    assert block["wavelength"] == 1.5


def test_comment_block_manipulation(admin_client, default_sample_dict, database):
    """Create a test sample with a comment block and test it for
    dealing with unhandled data."""

    block_type = "comment"

    sample_id = "test_sample_with_files-comment"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": sample_id,
            "index": 0,
        },
    )

    assert response.status_code == 200, f"Failed to add {block_type} block: {response.json}"
    assert response.json["status"] == "success"

    block_data = response.json["new_block_obj"]
    block_id = block_data["block_id"]
    block_data["freeform_comment"] = "This is a test comment block."
    block_data["title"] = "Test Comment Block"
    block_data["errors"] = ["Test Network Failure"]

    response = admin_client.post("/update-block/", json={"block_data": block_data})
    assert response.status_code == 200
    assert response.json["status"] == "success"
    assert response.json["new_block_data"]["blocktype"] == block_type
    assert response.json["new_block_data"]["freeform_comment"] == "This is a test comment block."
    assert response.json["new_block_data"]["title"] == "Test Comment Block"
    assert response.json["new_block_data"].get("errors") is None

    # Check that this result was actually stored
    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200
    item_data = response.json["item_data"]
    assert response.json["status"] == "success"
    assert (
        response.json["item_data"]["blocks_obj"][block_id]["freeform_comment"]
        == "This is a test comment block."
    )
    assert "errors" not in response.json["item_data"]["blocks_obj"][block_id]

    # Try to add some bad data
    block_data["bokeh_plot_data"] = {"bokeh": "json"}
    block_data["random_new_key"] = "test new key"
    block_data["freeform_comment"] = "This is a test comment block with extra data."
    response = admin_client.post("/update-block/", json={"block_data": block_data})
    assert response.status_code == 200
    assert response.json["status"] == "success"
    assert response.json["new_block_data"]["blocktype"] == block_type
    assert (
        response.json["new_block_data"]["freeform_comment"]
        == "This is a test comment block with extra data."
    )
    assert response.json["new_block_data"]["title"] == "Test Comment Block"
    assert "bokeh_plot_data" not in response.json["new_block_data"]

    # Extra random keys will be in the response (in case they are parameters for the block that are not yet handled,
    # but they will not be stored in the database)
    assert "random_new_key" in response.json["new_block_data"]

    raw_item = database.items.find_one({"item_id": sample_id})
    assert raw_item
    raw_block = raw_item["blocks_obj"][block_id]
    assert "bokeh_plot_data" not in raw_block
    # assert "random_new_key" not in raw_block
    assert "errors" not in raw_block

    # Finally, try to update using the save-item endpoint, and make sure any bad data gets stripped out
    item_data["blocks_obj"][block_id]["bokeh_plot_data"] = {"bokeh": "json"}
    item_data["blocks_obj"][block_id]["random_new_key"] = "test new key again"
    item_data["blocks_obj"][block_id]["freeform_comment"] = "This is the latest test comment."

    admin_client.post("/save-item/", json={"item_id": sample_id, "data": item_data})
    assert response.status_code == 200

    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200
    assert response.json["status"] == "success"
    item_data = response.json["item_data"]
    block = item_data["blocks_obj"][block_id]

    assert block["freeform_comment"] == "This is the latest test comment."
    assert block.get("bokeh_plot_data") is None
    assert block["random_new_key"] == "test new key again"


@pytest.mark.parametrize(
    "block_type, block_file",
    [
        ("tabular", "csv/simple.csv"),
        ("cycle", "echem/jdb11-1_c3_gcpl_5cycles_2V-3p8V_C-24_data_C09.mpr"),
        ("ftir", "FTIR/2024-10-10_FeSO4_ref.asp"),
        ("nmr", "NMR/1.zip"),
        ("raman", "raman/raman_example.txt"),
        ("ms", "TGA-MS/20221128 134958 TGA MS Megan.asc"),
        ("xrd", "XRD/Scan_C4.xrdml"),
        ("media", "media/grey_group_logo.tif"),
    ],
)
def test_create_sample_with_example_files(
    block_type, block_file, admin_client, example_data_dir, default_sample_dict, database
):
    """Create a test sample with a block with file uploaded and test for errors."""

    sample_id = f"test_sample_with_files-{block_type}"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": sample_id,
            "index": 0,
        },
    )

    assert response.status_code == 200, f"Failed to add {block_type} block: {response.json}"
    assert response.json["status"] == "success"

    block_data = response.json["new_block_obj"]
    block_id = block_data["block_id"]

    example_file = example_data_dir / block_file

    with open(example_file, "rb") as f:
        response = admin_client.post(
            "/upload-file/",
            buffered=True,
            content_type="multipart/form-data",
            data={
                "item_id": sample_id,
                "file": [(f, example_file.name)],
                "type": "application/octet-stream",
                "replace_file": "null",
                "relativePath": "null",
            },
        )

    assert response.status_code == 201, f"Failed to upload {example_file.name}"
    assert response.json["status"] == "success"
    file_id = response.json["file_id"]

    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200
    item_data = response.json["item_data"]
    block_data = item_data["blocks_obj"][block_id]
    block_data["file_id"] = file_id

    # For cycle blocks, need to set mode and file_ids rather than file_id
    if block_type == "cycle":
        block_data["mode"] = "single"
        block_data["file_ids"] = [file_id]

    response = admin_client.post("/update-block/", json={"block_data": block_data})
    assert response.status_code == 200
    assert response.json["status"] == "success"
    assert response.json["new_block_data"]["blocktype"] == block_type

    # Some specific checks for different block types:
    if block_type != "media":
        assert response.json["new_block_data"]["bokeh_plot_data"] is not None

    if block_type == "xrd":
        assert response.json["new_block_data"]["computed"]["peak_data"] is not None

    # For the media block, check that a TIF image is present and can be saved correctly
    if block_type == "media":
        block_data = response.json["new_block_data"]
        assert "b64_encoded_image" in block_data

        response = admin_client.get(f"/get-item-data/{sample_id}")
        assert response.status_code == 200
        item_data = response.json["item_data"]

        item_data["blocks_obj"][block_id] = block_data
        response = admin_client.post("/save-item/", json={"item_id": sample_id, "data": item_data})
        assert response.status_code == 200

    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200
    assert response.json["status"] == "success"

    item_data = response.json["item_data"]
    assert "blocks_obj" in item_data

    if block_type == "xrd":
        # Newly created blocks are stored as `{"immutable_id": ...}` references to
        # the `blocks` collection, so follow the reference to check the stored payload.
        doc = database.items.find_one({"item_id": sample_id}, projection={"blocks_obj": 1})
        stored_entry = doc["blocks_obj"][block_id]
        assert set(stored_entry) == {"immutable_id"}
        block_doc = database.blocks.find_one({"_id": stored_entry["immutable_id"]})
        assert block_doc["data"]["computed"]["peak_data"] is not None


@pytest.fixture()
def create_large_xye_file(tmpdir):
    """Create a relatively large .xye file for testing tabular block serialization and memory usage,
    as a separate fixture to avoid it being counted in memray profile."""

    fname = Path(tmpdir / "large_table.xye")

    # Make a dataframe of ~3 columns and 1,000,000 rows
    # totalling ~2.4 MB (raw floats), so maybe 3 MB as a dataframe
    import numpy as np
    import pandas as pd

    N = 50_000

    pd.DataFrame(
        {
            "two_theta": np.array(np.linspace(5, 85, N), dtype=np.float64),
            "intensity": np.array(np.random.rand(N), dtype=np.float64),
            "error": np.array(0.1 * np.random.rand(N), dtype=np.float64),
        }
    ).to_csv(fname, sep=",", index=False)

    yield fname


@pytest.mark.skipif(sys.platform == "win32", reason="pytest-memray is unavailable on Windows")
@pytest.mark.limit_memory("110MB")
def test_large_fake_xrd_data_block_serialization(
    admin_client, default_sample_dict, tmpdir, create_large_xye_file
):
    """Make a fake xye file with relatively large data and test serialization
    memory usage in particular.

    As of the time of writing, we get a breakdown like:

        > Allocation results for tests/server/test_blocks.py::test_large_fake_xrd_data_block_serialization at the high watermark
        >
        > 📦 Total memory allocated: 128.4MiB
        > 📏 Total allocations: 382
        > 📊 Histogram of allocation sizes: |▁▃█  |
        > 🥇 Biggest allocating functions:
        >	- lstsq:./pydatalab/.venv/lib/python3.11/site-packages/numpy/linalg/linalg.py:2326 -> 32.0MiB
        >	- raw_decode:/home/mevans/.local/share/uv/python/cpython-3.11.10-linux-x86_64-gnu/lib/python3.11/json/decoder.py:353 -> 20.3MiB
        >	- raw_decode:/home/mevans/.local/share/uv/python/cpython-3.11.10-linux-x86_64-gnu/lib/python3.11/json/decoder.py:353 -> 19.3MiB
        >	- encode:/home/mevans/.local/share/uv/python/cpython-3.11.10-linux-x86_64-gnu/lib/python3.11/json/encoder.py:203 -> 14.0MiB
        >	- _iterencode_list:/home/mevans/.local/share/uv/python/cpython-3.11.10-linux-x86_64-gnu/lib/python3.11/json/encoder.py:303 -> 14.0MiB

    """
    import gc

    gc.collect()
    gc.collect()

    block_type = "xrd"

    sample_id = "test_sample_with_large_table"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id

    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201, f"Failed to create sample for {block_type}: {response.json}"
    assert response.json["status"] == "success"

    with open(create_large_xye_file, "rb") as f:
        response = admin_client.post(
            "/upload-file/",
            buffered=True,
            content_type="multipart/form-data",
            data={
                "item_id": sample_id,
                "file": [(f, create_large_xye_file.name)],
                "type": "application/octet-stream",
                "replace_file": "null",
                "relativePath": "null",
            },
        )
        assert response.status_code == 201, f"Failed to upload {create_large_xye_file}"
        assert response.json["status"] == "success"
        file_id = response.json["file_id"]

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": block_type,
            "item_id": sample_id,
            "index": 0,
        },
    )

    assert response.status_code == 200, f"Failed to create XRD block: {response.json}"

    gc.collect()

    response = admin_client.post(
        "/add-data-block/",
        json={
            "block_type": "tabular",
            "item_id": sample_id,
            "index": 0,
        },
    )
    assert response.status_code == 200, f"Failed to create tabular block: {response.json}"
    block_id = response.json["new_block_obj"]["block_id"]

    gc.collect()

    # `/add-data-block/` does not attach files, so attach the file via an update
    # of the same (tabular) block, which triggers the plot serialization
    response = admin_client.post(
        "/update-block/",
        json={
            "block_data": {
                "blocktype": "tabular",
                "item_id": sample_id,
                "file_id": file_id,
                "block_id": block_id,
            },
        },
    )
    assert response.status_code == 200, f"Failed to update tabular block: {response.json}"
    assert response.json["new_block_data"]["bokeh_plot_data"]

    gc.collect()


INVALID_BLOCK_IDS = [
    "probe' + (window[\"__datalab_blockid_probe\"]=1337) + '",
    "probe</script>",
    "$where",
    "blocks.evil",
    "a" * 65,
]


@pytest.mark.parametrize("bad_block_id", INVALID_BLOCK_IDS)
def test_invalid_block_ids_rejected(admin_client, default_sample_dict, database, bad_block_id):
    """Block IDs that are not in the expected format must be rejected by every route that
    accepts them from the client, so that they can never be persisted and later
    interpolated into generated JavaScript or MongoDB field paths."""

    sample_id = f"test_sample_invalid_block_ids_{INVALID_BLOCK_IDS.index(bad_block_id)}"
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = sample_id
    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 201

    response = admin_client.post(
        "/add-data-block/", json={"block_type": "xrd", "item_id": sample_id, "index": 0}
    )
    assert response.status_code == 200
    good_block = response.json["new_block_obj"]
    good_block_id = good_block["block_id"]

    response = admin_client.get(f"/get-item-data/{sample_id}")
    assert response.status_code == 200
    item_data = response.json["item_data"]

    # 1. /save-item/ with a malicious `blocks_obj` key and matching inner `block_id`
    bad_block = {**good_block, "block_id": bad_block_id}
    data = {
        **item_data,
        "blocks_obj": {**item_data["blocks_obj"], bad_block_id: bad_block},
        "display_order": [good_block_id],
    }
    response = admin_client.post("/save-item/", json={"item_id": sample_id, "data": data})
    assert response.status_code == 400, response.json

    # 2. /save-item/ with a valid key but a malicious inner `block_id`
    data = {
        **item_data,
        "blocks_obj": {good_block_id: {**good_block, "block_id": bad_block_id}},
        "display_order": [good_block_id],
    }
    response = admin_client.post("/save-item/", json={"item_id": sample_id, "data": data})
    assert response.status_code == 400, response.json

    # 3. /save-item/ with a malicious entry in `display_order`
    data = {**item_data, "display_order": [good_block_id, bad_block_id]}
    response = admin_client.post("/save-item/", json={"item_id": sample_id, "data": data})
    assert response.status_code == 400, response.json

    # 4. /update-block/
    response = admin_client.post("/update-block/", json={"block_data": bad_block})
    assert response.status_code == 400, response.json

    # 5. /delete-block/
    response = admin_client.post(
        "/delete-block/", json={"item_id": sample_id, "block_id": bad_block_id}
    )
    assert response.status_code == 400, response.json

    # Nothing malicious was persisted, and the original block is intact
    raw_item = database.items.find_one({"item_id": sample_id})
    assert list(raw_item["blocks_obj"].keys()) == [good_block_id]
    assert raw_item["display_order"] == [good_block_id]
    assert database.blocks.count_documents({"block_id": bad_block_id}) == 0

    response = admin_client.post("/delete-sample/", json={"item_id": sample_id})
    assert response.status_code == 200


@pytest.mark.parametrize("bad_block_id", INVALID_BLOCK_IDS)
def test_invalid_block_ids_rejected_on_item_creation(
    admin_client, default_sample_dict, bad_block_id
):
    sample_data = default_sample_dict.copy()
    sample_data["item_id"] = (
        f"test_sample_invalid_block_ids_creation_{INVALID_BLOCK_IDS.index(bad_block_id)}"
    )
    sample_data["blocks_obj"] = {bad_block_id: {"block_id": bad_block_id, "blocktype": "comment"}}
    response = admin_client.post("/new-sample/", json=sample_data)
    assert response.status_code == 400, response.json


@pytest.mark.parametrize(
    "chosen_id", ["__proto__", "constructor", "my-block", "mermaid-0", "A" * 15]
)
def test_new_blocks_must_use_generated_ids(client, database, insert_default_sample, chosen_id):
    """Blocks that already exist can keep an ID in another format, but new ones cannot use one."""
    item_id = insert_default_sample.item_id
    block = {"item_id": item_id, "block_id": chosen_id, "blocktype": "comment"}

    def save():
        item_data = client.get(f"/get-item-data/{item_id}").json["item_data"]
        item_data["blocks_obj"] = {chosen_id: block}
        item_data["display_order"] = [chosen_id]
        return client.post("/save-item/", json={"item_id": item_id, "data": item_data})

    response = save()
    assert response.status_code == 400, response.json
    assert "for new block" in response.json["message"]

    database.items.update_one(
        {"item_id": item_id},
        {"$set": {"blocks_obj": {chosen_id: block}, "display_order": [chosen_id]}},
    )
    response = save()
    assert response.status_code == 200, response.json


@pytest.mark.parametrize(
    "block_type,folder,pattern",
    [("cycle", "echem", "*.mpr"), ("tabular", "csv", "simple.csv")],
)
def test_block_cannot_use_files_from_other_items(
    client, another_client, user_id, files_directory, example_data_dir, block_type, folder, pattern
):
    """Blocks run as whoever is viewing the item, so must not be able to read files from other
    items that the viewer has access to, but that the author of the block may not."""
    example_files = sorted((example_data_dir / folder).glob(pattern))
    shared_id, other_id = f"shared-{block_type}", f"not-shared-{block_type}"

    def _upload(cli, item_id, path):
        with open(path, "rb") as f:
            response = cli.post(
                "/upload-file/",
                buffered=True,
                content_type="multipart/form-data",
                data={
                    "item_id": item_id,
                    "file": [(f, path.name)],
                    "type": "application/octet-stream",
                    "replace_file": "null",
                    "relativePath": "null",
                },
            )
        assert response.status_code == 201
        return response.json["file_id"]

    # One user has an item that they have not shared
    response = client.post("/new-sample/", json={"type": "samples", "item_id": other_id})
    assert response.status_code == 201
    other_file_id = _upload(client, other_id, example_files[0])

    # Another user shares an item with them, containing a block that refers to that file
    response = another_client.post(
        "/new-sample/",
        json={
            "type": "samples",
            "item_id": shared_id,
            "creators": [{"immutable_id": str(user_id)}],
        },
    )
    assert response.status_code == 201
    assert another_client.get(f"/get-item-data/{other_id}").status_code == 404
    shared_file_id = _upload(another_client, shared_id, example_files[-1])

    response = another_client.post(
        "/add-data-block/", json={"block_type": block_type, "item_id": shared_id, "index": 0}
    )
    assert response.status_code == 200
    block_data = response.json["new_block_obj"]
    block_data["file_id"] = other_file_id
    if block_type == "cycle":
        block_data["mode"] = "multi"
        block_data["file_ids"] = [shared_file_id, other_file_id]

    # The block fails for both users, even though the first can read both files
    for cli in (another_client, client):
        response = cli.post("/update-block/", json={"block_data": block_data})
        assert response.status_code == 200
        web_block = response.json["new_block_data"]
        assert "could not find file" in web_block["errors"][0]
        assert not web_block.get("bokeh_plot_data")

    # and nothing derived from the files was left next to the shared file
    assert len(list((files_directory / shared_file_id).iterdir())) == 1

    # The same block works with a file from its own item
    block_data["file_id"] = shared_file_id
    if block_type == "cycle":
        block_data["file_ids"] = [shared_file_id]
    response = client.post("/update-block/", json={"block_data": block_data})
    assert response.status_code == 200
    assert not response.json["new_block_data"].get("errors")
    assert response.json["new_block_data"]["bokeh_plot_data"]
