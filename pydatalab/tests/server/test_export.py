# This file was edited with the assistance of an AI model and requires human review from the contributor.
import io
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from bson import ObjectId

from pydatalab.models.tasks import ExportTaskSpec, Task, TaskStatus, TaskType


@pytest.fixture
def sample_collection(database, user_id):
    collection_data = {
        "_id": ObjectId(),
        "collection_id": "test_export_collection",
        "title": "Test Export Collection",
        "description": "Collection for testing export functionality",
        "creator_ids": [user_id],
    }

    database.collections.insert_one(collection_data)

    yield collection_data

    database.collections.delete_one({"collection_id": collection_data["collection_id"]})


@pytest.fixture
def mock_scheduler():
    with patch("pydatalab.routes.v0_1.export.task_scheduler") as mock_sched:
        mock_sched.add_job = MagicMock(return_value=None)
        yield mock_sched


def test_start_collection_export_success(client, sample_collection, mock_scheduler, database):
    collection_id = sample_collection["collection_id"]

    response = client.post(f"/collections/{collection_id}/export")

    assert response.status_code == 202

    data = json.loads(response.data)
    assert data["status"] == "success"
    assert "task_id" in data
    assert "status_url" in data
    assert data["status_url"] == f"/exports/{data['task_id']}/status"

    assert mock_scheduler.add_job.called

    task = database.tasks.find_one({"task_id": data["task_id"]})
    assert task is not None
    assert task["spec"]["collection_id"] == collection_id
    assert task["status"] == TaskStatus.PENDING

    database.tasks.delete_one({"task_id": data["task_id"]})


def test_start_collection_export_not_found(client):
    response = client.post("/collections/nonexistent/export")
    assert response.status_code == 404

    data = json.loads(response.data)
    assert data["status"] == "error"
    assert "not found" in data["message"].lower()


def test_get_export_status_pending(client, user_id, database):
    task_id = "test-task-pending"
    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.PENDING,
        spec=ExportTaskSpec(
            collection_id="test_collection",
            export_type="collection",
        ),
    )
    database.tasks.insert_one(task.model_dump())

    response = client.get(f"/exports/{task_id}/status")
    assert response.status_code == 200

    data = json.loads(response.data)
    assert data["status"] == "pending"
    assert "created_at" in data

    database.tasks.delete_one({"task_id": task_id})


def test_get_export_status_ready(client, user_id, database, tmp_path):
    task_id = "test-task-ready"
    file_path = tmp_path / f"{task_id}.eln.zip"
    file_path.write_text("test content")

    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.READY,
        completed_at=datetime.now(tz=timezone.utc),
        spec=ExportTaskSpec(
            collection_id="test_collection",
            export_type="collection",
            file_path=str(file_path),
        ),
    )
    database.tasks.insert_one(task.model_dump())

    response = client.get(f"/exports/{task_id}/status")
    assert response.status_code == 200

    data = json.loads(response.data)
    assert data["status"] == "ready"
    assert data["download_url"] == f"/exports/{task_id}/download"
    assert "completed_at" in data

    database.tasks.delete_one({"task_id": task_id})


def test_get_export_status_error(client, user_id, database):
    task_id = "test-task-error"
    error_message = "Export failed due to test error"

    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.ERROR,
        error_message=error_message,
        completed_at=datetime.now(tz=timezone.utc),
        spec=ExportTaskSpec(
            collection_id="test_collection",
            export_type="collection",
        ),
    )
    database.tasks.insert_one(task.model_dump())

    response = client.get(f"/exports/{task_id}/status")
    assert response.status_code == 200

    data = json.loads(response.data)
    assert data["status"] == "error"
    assert data["error_message"] == error_message
    assert "completed_at" in data

    database.tasks.delete_one({"task_id": task_id})


def test_get_export_status_not_found(client):
    response = client.get("/exports/nonexistent-task/status")
    assert response.status_code == 404

    data = json.loads(response.data)
    assert data["status"] == "error"
    assert "not found" in data["message"].lower()


def test_download_export_success(client, user_id, database, tmp_path, monkeypatch):
    import pydatalab.routes.v0_1.export as export_routes

    # Point the export dir at tmp_path so the file passes _is_export_path_safe.
    monkeypatch.setattr(export_routes, "_export_dir", lambda: tmp_path)

    task_id = "test-download-task"
    collection_id = "test_collection"
    file_path = tmp_path / f"{task_id}.eln.zip"
    file_path.write_bytes(b"test export content")

    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.READY,
        spec=ExportTaskSpec(
            collection_id=collection_id,
            export_type="collection",
            file_path=str(file_path),
        ),
    )
    database.tasks.insert_one(task.model_dump())

    response = client.get(f"/exports/{task_id}/download")
    assert response.status_code == 200
    assert response.data == b"test export content"
    assert f"filename={collection_id}.eln.zip" in response.headers.get("Content-Disposition", "")

    database.tasks.delete_one({"task_id": task_id})


def test_not_users_export_download(client, user_id, another_client, database):
    task_id = "not-this-users-task"

    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.PROCESSING,
        spec=ExportTaskSpec(
            collection_id="test_collection",
            export_type="collection",
        ),
    )
    database.tasks.insert_one(task.model_dump())

    response = another_client.get(f"/exports/{task_id}/download")
    assert response.status_code == 404
    database.tasks.delete_one({"task_id": task_id})


def test_download_export_not_ready(client, user_id, database):
    task_id = "test-not-ready-task"

    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.PROCESSING,
        spec=ExportTaskSpec(
            collection_id="test_collection",
            export_type="collection",
        ),
    )
    database.tasks.insert_one(task.model_dump())

    response = client.get(f"/exports/{task_id}/download")
    assert response.status_code == 409

    data = json.loads(response.data)
    assert "not ready" in data["message"].lower()

    database.tasks.delete_one({"task_id": task_id})


def test_download_export_file_missing(client, user_id, database):
    task_id = "test-missing-file-task"

    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.READY,
        spec=ExportTaskSpec(
            collection_id="test_collection",
            export_type="collection",
            file_path="/nonexistent/path.eln.zip",
        ),
    )
    database.tasks.insert_one(task.model_dump())

    response = client.get(f"/exports/{task_id}/download")
    assert response.status_code == 404

    data = json.loads(response.data)
    assert "file not found" in data["message"].lower()

    database.tasks.delete_one({"task_id": task_id})


def test_do_export_success(database, sample_collection, insert_default_sample, user_id):
    from pydatalab.routes.v0_1.export import _do_export

    task_id = "direct-collection-export-test"
    collection_id = sample_collection["collection_id"]

    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.PENDING,
        spec=ExportTaskSpec(
            collection_id=collection_id,
            export_type="collection",
        ),
    )
    database.tasks.insert_one(task.model_dump())

    _do_export(task_id, collection_id=collection_id, export_type="collection")

    updated_task = database.tasks.find_one({"task_id": task_id})
    assert updated_task["status"] == TaskStatus.READY
    assert os.path.exists(updated_task["spec"]["file_path"])

    os.remove(updated_task["spec"]["file_path"])
    database.tasks.delete_one({"task_id": task_id})

    task_id = "direct-item-export-test"
    item_id = insert_default_sample.item_id

    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.PENDING,
        spec=ExportTaskSpec(
            item_id=item_id,
            export_type="item",
        ),
    )
    database.tasks.insert_one(task.model_dump())

    _do_export(task_id, item_id=item_id, export_type="item")

    updated_task = database.tasks.find_one({"task_id": task_id})
    assert updated_task["status"] == TaskStatus.READY
    assert os.path.exists(updated_task["spec"]["file_path"])

    os.remove(updated_task["spec"]["file_path"])
    database.tasks.delete_one({"task_id": task_id})


def test_do_export_error_handling(database, user_id):
    from pydatalab.routes.v0_1.export import _do_export

    task_id = "error-export-test"

    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.PENDING,
        spec=ExportTaskSpec(
            collection_id="nonexistent_collection",
            export_type="collection",
        ),
    )
    database.tasks.insert_one(task.model_dump())

    _do_export(task_id, collection_id="nonexistent_collection", export_type="collection")

    updated_task = database.tasks.find_one({"task_id": task_id})
    assert updated_task["status"] == TaskStatus.ERROR
    assert "error_message" in updated_task
    assert updated_task["completed_at"] is not None

    database.tasks.delete_one({"task_id": task_id})


def test_cleanup_old_exports(database, user_id, tmp_path, monkeypatch):
    """The periodic cleanup should delete export tasks (and their .eln files)
    older than EXPORT_MAX_AGE_HOURS, while leaving recent ones untouched."""
    from datetime import timedelta

    import pydatalab.routes.v0_1.export as export_routes
    from pydatalab.routes.v0_1.export import EXPORT_MAX_AGE_HOURS, _cleanup_old_exports

    # Point the export dir at tmp_path so files pass _is_export_path_safe.
    monkeypatch.setattr(export_routes, "_export_dir", lambda: tmp_path)

    now = datetime.now(tz=timezone.utc)

    # An old export: created beyond the max age, with a file still on disk.
    old_task_id = "old-export-to-clean"
    old_file = tmp_path / f"{old_task_id}.eln.zip"
    old_file.write_bytes(b"old export content")
    old_task = Task(
        type=TaskType.EXPORT,
        task_id=old_task_id,
        creator_id=user_id,
        status=TaskStatus.READY,
        created_at=now - timedelta(hours=EXPORT_MAX_AGE_HOURS + 1),
        spec=ExportTaskSpec(
            collection_id="test_collection",
            export_type="collection",
            file_path=str(old_file),
        ),
    )
    database.tasks.insert_one(old_task.model_dump())

    # A recent export: created within the window, must be retained.
    recent_task_id = "recent-export-to-keep"
    recent_file = tmp_path / f"{recent_task_id}.eln.zip"
    recent_file.write_bytes(b"recent export content")
    recent_task = Task(
        type=TaskType.EXPORT,
        task_id=recent_task_id,
        creator_id=user_id,
        status=TaskStatus.READY,
        created_at=now - timedelta(hours=1),
        spec=ExportTaskSpec(
            collection_id="test_collection",
            export_type="collection",
            file_path=str(recent_file),
        ),
    )
    database.tasks.insert_one(recent_task.model_dump())

    try:
        _cleanup_old_exports()

        # Old task and its file are gone.
        assert database.tasks.find_one({"task_id": old_task_id}) is None
        assert not old_file.exists()

        # Recent task and its file remain.
        assert database.tasks.find_one({"task_id": recent_task_id}) is not None
        assert recent_file.exists()

    finally:
        database.tasks.delete_one({"task_id": old_task_id})
        database.tasks.delete_one({"task_id": recent_task_id})


def test_cleanup_old_exports_missing_file(database, user_id):
    """Cleanup should still purge an old task whose .eln file is already gone."""
    from datetime import timedelta

    from pydatalab.routes.v0_1.export import EXPORT_MAX_AGE_HOURS, _cleanup_old_exports

    task_id = "old-export-missing-file"
    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.READY,
        created_at=datetime.now(tz=timezone.utc) - timedelta(hours=EXPORT_MAX_AGE_HOURS + 1),
        spec=ExportTaskSpec(
            collection_id="test_collection",
            export_type="collection",
            file_path="/nonexistent/already-deleted.eln.zip",
        ),
    )
    database.tasks.insert_one(task.model_dump())

    try:
        _cleanup_old_exports()
        assert database.tasks.find_one({"task_id": task_id}) is None
    finally:
        database.tasks.delete_one({"task_id": task_id})


def test_do_export_status_transitions(database, sample_collection, user_id):
    from pydatalab.routes.v0_1.export import _do_export

    task_id = "processing-status-test"
    collection_id = sample_collection["collection_id"]

    task = Task(
        type=TaskType.EXPORT,
        task_id=task_id,
        creator_id=user_id,
        status=TaskStatus.PENDING,
        spec=ExportTaskSpec(
            collection_id=collection_id,
            export_type="collection",
        ),
    )
    database.tasks.insert_one(task.model_dump())

    status_during_export = []

    def mock_create_eln(output_path, **kwargs):
        current_task = database.tasks.find_one({"task_id": task_id})
        status_during_export.append(current_task["status"])
        Path(output_path).write_text("test")

    with patch("pydatalab.routes.v0_1.export.create_eln_file", side_effect=mock_create_eln):
        _do_export(task_id, collection_id=collection_id, export_type="collection")

    assert TaskStatus.PROCESSING in status_during_export

    final_task = database.tasks.find_one({"task_id": task_id})
    assert final_task["status"] == TaskStatus.READY

    if final_task.get("spec", {}).get("file_path") and os.path.exists(
        final_task["spec"]["file_path"]
    ):
        os.remove(final_task["spec"]["file_path"])
    database.tasks.delete_one({"task_id": task_id})


def test_start_item_export_with_related_items(
    client, insert_default_sample, mock_scheduler, database, user_id
):
    item_id = insert_default_sample.item_id

    related_item = {
        "item_id": "related_item_for_export",
        "type": "samples",
        "creator_ids": [user_id],
        "relationships": [],
    }
    database.items.insert_one(related_item)

    request_data = {
        "include_related": True,
        "related_item_ids": [related_item["item_id"]],
    }

    response = client.post(f"/items/{item_id}/export", json=request_data)

    assert response.status_code == 202

    data = json.loads(response.data)
    task = database.tasks.find_one({"task_id": data["task_id"]})
    assert task["spec"]["export_type"] == "graph"
    assert mock_scheduler.add_job.called

    database.tasks.delete_one({"task_id": data["task_id"]})
    database.items.delete_one({"item_id": related_item["item_id"]})


@pytest.fixture
def related_export_items(database, user_id, another_user_id, group_id):
    """Items owned by different users, for checking related-item exports.

    `another_user_id` owns the root item, and `user_id` owns the others. One of those
    is shared with a group that both users are in, and one is private.
    """
    items = {
        "root": {"item_id": "export_root_other_user", "creator_ids": [another_user_id]},
        "shared": {
            "item_id": "export_related_group_shared",
            "creator_ids": [user_id],
            "group_ids": [group_id],
        },
        "private": {"item_id": "export_related_private", "creator_ids": [user_id]},
    }
    item_ids = [item["item_id"] for item in items.values()]
    try:
        # Each needs its own refcode, as refcodes have a unique index
        database.items.insert_many(
            [
                {
                    **item,
                    "refcode": f"test:{item['item_id']}",
                    "type": "samples",
                    "relationships": [],
                }
                for item in items.values()
            ]
        )
        yield {name: item["item_id"] for name, item in items.items()}
    finally:
        # Also clean up if inserting failed part of the way through
        database.items.delete_many({"item_id": {"$in": item_ids}})


def _export_related(client, root_id, related_item_ids):
    return client.post(
        f"/items/{root_id}/export",
        json={"include_related": True, "related_item_ids": related_item_ids},
    )


def test_item_export_refuses_unreadable_related_items(
    another_client, related_export_items, mock_scheduler, database
):
    root_id = related_export_items["root"]
    tasks_before = database.tasks.count_documents({})

    private_id = related_export_items["private"]
    for related_item_ids in (
        [related_export_items["private"]],
        # One readable and one unreadable item is still refused as a whole
        [related_export_items["shared"], related_export_items["private"]],
    ):
        response = _export_related(another_client, root_id, related_item_ids)
        assert response.status_code == 404
        # Only the unreadable item is named
        assert response.json["message"] == (
            f'Some related items were not found, or you do not have access to them: "{private_id}".'
        )

    # Nothing was queued or recorded for the refused exports
    assert not mock_scheduler.add_job.called
    assert database.tasks.count_documents({}) == tasks_before


def test_item_export_names_only_the_first_few_refused_related_items(
    another_client, related_export_items, mock_scheduler
):
    # The message names the first five
    missing_ids = [f"export_related_missing_{i}" for i in range(8)]
    response = _export_related(another_client, related_export_items["root"], missing_ids)

    assert response.status_code == 404
    message = response.json["message"]
    named = ", ".join(f'"{id_}"' for id_ in missing_ids[:5])
    assert message.endswith(f"{named} and 3 more.")
    assert all(f'"{id_}"' not in message for id_ in missing_ids[5:])


def test_item_export_unreadable_and_missing_related_items_look_the_same(
    another_client, related_export_items, mock_scheduler
):
    root_id = related_export_items["root"]

    private_id = related_export_items["private"]
    missing_id = "export_related_does_not_exist"

    private = _export_related(another_client, root_id, [private_id])
    missing = _export_related(another_client, root_id, [missing_id])
    assert private.status_code == missing.status_code == 404

    # The responses differ only in the ID that was asked for
    assert private_id in private.json["message"]
    assert private.json["message"].replace(private_id, missing_id) == missing.json["message"]
    assert private.json["status"] == missing.json["status"] == "error"
    assert private.json.keys() == missing.json.keys()

    # The same goes for the root item
    private_root = _export_related(another_client, private_id, [related_export_items["shared"]])
    missing_root = _export_related(another_client, missing_id, [related_export_items["shared"]])
    assert private_root.status_code == missing_root.status_code == 404
    assert private_id in private_root.json["message"]
    assert (
        private_root.json["message"].replace(private_id, missing_id) == missing_root.json["message"]
    )
    assert private_root.json.keys() == missing_root.json.keys()


def test_item_export_allows_related_items_shared_with_a_group(
    another_client, related_export_items, mock_scheduler, database
):
    root_id = related_export_items["root"]
    shared_id = related_export_items["shared"]

    # Duplicates are dropped before the export is queued
    response = _export_related(another_client, root_id, [shared_id, shared_id])
    assert response.status_code == 202

    task_id = response.json["task_id"]
    assert database.tasks.find_one({"task_id": task_id})["spec"]["export_type"] == "graph"
    assert mock_scheduler.add_job.call_args.kwargs["args"][4] == [shared_id]

    database.tasks.delete_one({"task_id": task_id})


@pytest.mark.parametrize(
    "related_item_ids", ["export_related_group_shared", [["nested"]], [{"$ne": None}], [1]]
)
def test_item_export_rejects_malformed_related_item_ids(
    another_client, related_export_items, mock_scheduler, related_item_ids
):
    response = _export_related(another_client, related_export_items["root"], related_item_ids)
    assert response.status_code == 400
    assert not mock_scheduler.add_job.called


@pytest.fixture
def sample_with_shared_inventory(client, another_client, database):
    """A sample owned by `user_id` that was made from a starting material that
    `another_user_id` added to the shared (ungrouped) inventory."""
    from pydatalab.models import Sample, StartingMaterial

    material_id = "export_shared_inventory_material"
    sample_id = "export_sample_from_inventory"

    try:
        material = StartingMaterial(item_id=material_id)
        response = another_client.post(
            "/new-sample/", json={"new_sample_data": json.loads(material.model_dump_json())}
        )
        assert response.status_code == 201, response.json

        sample = Sample(
            item_id=sample_id,
            synthesis_constituents=[
                {"item": {"item_id": material_id, "type": "starting_materials"}, "quantity": None}
            ],
        )
        response = client.post(
            "/new-sample/", json={"new_sample_data": json.loads(sample.model_dump_json())}
        )
        assert response.status_code == 201, response.json

        yield {"sample": sample_id, "material": material_id}
    finally:
        database.items.delete_many({"item_id": {"$in": [material_id, sample_id]}})


def _related_ids_as_selected_in_export_modal(client, item_id):
    """Mimic `SampleGraphExportModal.vue`, which offers every item node of the item graph
    except the root item as a related item, and selects them all by default.

    The graph also has a node for each data block, keyed by its block ID, which the modal
    must leave out (see `test_item_export_refuses_block_ids_as_related_items`).
    """
    graph = client.get(f"/item-graph/{item_id}")
    assert graph.status_code == 200
    return [
        node["data"]["id"]
        for node in graph.json["nodes"]
        if node["data"]["id"] != item_id and node["data"]["type"] != "blocks"
    ]


def test_item_export_allows_shared_inventory_related_item(
    client, sample_with_shared_inventory, mock_scheduler, database
):
    sample_id = sample_with_shared_inventory["sample"]
    material_id = sample_with_shared_inventory["material"]

    # The starting material belongs to another user, but is readable by everyone
    assert client.get(f"/get-item-data/{material_id}").status_code == 200

    response = _export_related(client, sample_id, [material_id])
    assert response.status_code == 202, response.json
    assert mock_scheduler.add_job.call_args.kwargs["args"][4] == [material_id]

    database.tasks.delete_one({"task_id": response.json["task_id"]})


def test_item_export_with_related_items_selected_from_graph(
    client, sample_with_shared_inventory, mock_scheduler, database
):
    sample_id = sample_with_shared_inventory["sample"]
    material_id = sample_with_shared_inventory["material"]

    related_item_ids = _related_ids_as_selected_in_export_modal(client, sample_id)
    assert related_item_ids == [material_id]

    response = _export_related(client, sample_id, related_item_ids)
    assert response.status_code == 202, response.json

    database.tasks.delete_one({"task_id": response.json["task_id"]})


@pytest.fixture
def sample_with_grouped_inventory(another_client, sample_with_shared_inventory, group_id):
    """As `sample_with_shared_inventory`, but with the starting material restricted to a
    group that both users are in."""
    material_id = sample_with_shared_inventory["material"]
    refcode = another_client.get(f"/get-item-data/{material_id}").json["item_data"]["refcode"]
    response = another_client.patch(
        f"/items/{refcode}/permissions", json={"groups": [{"immutable_id": str(group_id)}]}
    )
    assert response.status_code == 200, response.json
    return sample_with_shared_inventory


def test_item_export_allows_grouped_inventory_related_item(
    client, sample_with_grouped_inventory, mock_scheduler, database, group_id
):
    sample_id = sample_with_grouped_inventory["sample"]
    material_id = sample_with_grouped_inventory["material"]
    assert database.items.find_one({"item_id": material_id})["group_ids"] == [group_id]

    related_item_ids = _related_ids_as_selected_in_export_modal(client, sample_id)
    assert related_item_ids == [material_id]

    response = _export_related(client, sample_id, related_item_ids)
    assert response.status_code == 202, response.json
    assert mock_scheduler.add_job.call_args.kwargs["args"][4] == [material_id]

    database.tasks.delete_one({"task_id": response.json["task_id"]})


def test_item_export_refuses_inventory_of_another_group(
    client, sample_with_grouped_inventory, mock_scheduler, database
):
    sample_id = sample_with_grouped_inventory["sample"]
    material_id = sample_with_grouped_inventory["material"]

    # Move the material to a group that the user is not in
    database.items.update_one({"item_id": material_id}, {"$set": {"group_ids": [ObjectId()]}})
    assert client.get(f"/get-item-data/{material_id}").status_code == 404

    response = _export_related(client, sample_id, [material_id])
    assert response.status_code == 404
    assert material_id in response.json["message"]
    assert not mock_scheduler.add_job.called

    # The item can still be exported, with whatever the export modal offers alongside it
    related_item_ids = _related_ids_as_selected_in_export_modal(client, sample_id)
    assert material_id not in related_item_ids


@pytest.fixture
def sample_block_id(client, sample_with_shared_inventory):
    response = client.post(
        "/add-data-block/",
        json={
            "block_type": "comment",
            "item_id": sample_with_shared_inventory["sample"],
            "index": 0,
        },
    )
    assert response.status_code == 200, response.json
    return response.json["new_block_obj"]["block_id"]


def test_item_export_with_related_items_selected_from_graph_with_blocks(
    client, sample_with_shared_inventory, sample_block_id, mock_scheduler, database
):
    sample_id = sample_with_shared_inventory["sample"]
    material_id = sample_with_shared_inventory["material"]

    # The block is a node of the graph, but is not offered as a related item
    graph = client.get(f"/item-graph/{sample_id}").json
    assert sample_block_id in {node["data"]["id"] for node in graph["nodes"]}

    related_item_ids = _related_ids_as_selected_in_export_modal(client, sample_id)
    assert related_item_ids == [material_id]

    response = _export_related(client, sample_id, related_item_ids)
    assert response.status_code == 202, response.json

    database.tasks.delete_one({"task_id": response.json["task_id"]})


def test_item_export_refuses_block_ids_as_related_items(
    client, sample_with_shared_inventory, sample_block_id, mock_scheduler
):
    """A block ID is not an item ID, so it is refused like any other missing item.

    Before the related items were checked, the export modal sent the IDs of the block
    nodes in the item graph along with the items, and these were silently ignored.
    """
    response = _export_related(
        client,
        sample_with_shared_inventory["sample"],
        [sample_with_shared_inventory["material"], sample_block_id],
    )
    assert response.status_code == 404
    assert not mock_scheduler.add_job.called


@pytest.fixture(autouse=True)
def _set_export_app(app):
    """Ensure the module-level _app reference is set for background export tasks."""
    import pydatalab.routes.v0_1.export as export_mod

    export_mod._app = app
    yield
    export_mod._app = None


class TestEndToEndExport:
    """Integration tests that exercise the full export pipeline via HTTP:
    start export → poll status → download file, with no mocked scheduler."""

    def test_collection_export_full_lifecycle(
        self, client, sample_collection, insert_default_sample, database
    ):
        """Start a collection export, poll status until READY, then download
        the .eln file."""
        import time

        collection_id = sample_collection["collection_id"]

        # Add the default sample to the collection
        database.collections.update_one(
            {"collection_id": collection_id},
            {"$set": {"child_items": [insert_default_sample.item_id]}},
        )

        response = client.post(f"/collections/{collection_id}/export")
        assert response.status_code == 202

        data = json.loads(response.data)
        assert data["status"] == "success"
        task_id = data["task_id"]
        status_url = data["status_url"]

        # Poll the status endpoint until the task completes
        deadline = time.monotonic() + 15
        final_data = None
        while time.monotonic() < deadline:
            status_response = client.get(status_url)
            assert status_response.status_code == 200
            status_data = json.loads(status_response.data)

            if status_data["status"] in (TaskStatus.READY, TaskStatus.ERROR):
                final_data = status_data
                break
            time.sleep(0.2)

        assert final_data is not None, (
            f"Export did not complete within 15s, last status: {status_data}"
        )
        assert final_data["status"] == TaskStatus.READY
        assert "download_url" in final_data
        assert "completed_at" in final_data

        # Download the exported file
        download_response = client.get(final_data["download_url"])
        assert download_response.status_code == 200
        assert len(download_response.data) > 0
        assert f"{collection_id}.eln.zip" in download_response.headers.get(
            "Content-Disposition", ""
        )

        # Clean up the generated file
        task = database.tasks.find_one({"task_id": task_id})
        file_path = task.get("spec", {}).get("file_path")
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
        database.tasks.delete_one({"task_id": task_id})

    def test_item_export_full_lifecycle(self, client, insert_default_sample, database):
        """Start an item export, poll status until READY, then download."""
        import time

        item_id = insert_default_sample.item_id

        response = client.post(f"/items/{item_id}/export", json={})
        assert response.status_code == 202

        data = json.loads(response.data)
        task_id = data["task_id"]
        status_url = data["status_url"]

        deadline = time.monotonic() + 15
        final_data = None
        while time.monotonic() < deadline:
            status_response = client.get(status_url)
            assert status_response.status_code == 200
            status_data = json.loads(status_response.data)

            if status_data["status"] in (TaskStatus.READY, TaskStatus.ERROR):
                final_data = status_data
                break
            time.sleep(0.2)

        assert final_data is not None, (
            f"Export did not complete within 15s, last status: {status_data}"
        )
        assert final_data["status"] == TaskStatus.READY
        assert "download_url" in final_data

        download_response = client.get(final_data["download_url"])
        assert download_response.status_code == 200
        assert len(download_response.data) > 0
        assert f"{item_id}.eln.zip" in download_response.headers.get("Content-Disposition", "")

        task = database.tasks.find_one({"task_id": task_id})
        file_path = task.get("spec", {}).get("file_path")
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
        database.tasks.delete_one({"task_id": task_id})


def test_collection_export_requires_direct_access(
    client, another_client, database, group_id, mock_scheduler
):
    """Members of a collection's group can export it, but a link from one collection to another
    is not enough, as it does not give access to the items inside."""
    for c, collection_id in ((client, "linked_collection"), (another_client, "own_collection")):
        response = c.put("/collections", json={"data": {"collection_id": collection_id}})
        assert response.status_code == 201

    response = client.post(
        "/new-sample/",
        json={
            "new_sample_data": {
                "item_id": "linked_collection_item",
                "type": "samples",
                "collections": [{"collection_id": "linked_collection"}],
            }
        },
    )
    assert response.status_code == 201
    assert another_client.post("/collections/linked_collection/export").status_code == 404

    # Links can no longer be made via the API, but may already be stored
    own_collection = database.collections.find_one({"collection_id": "own_collection"})
    database.collections.update_one(
        {"collection_id": "linked_collection"},
        {
            "$set": {
                "relationships": [{"type": "collections", "immutable_id": own_collection["_id"]}]
            }
        },
    )
    assert another_client.get("/get-item-data/linked_collection_item").status_code == 404
    assert another_client.post("/collections/linked_collection/export").status_code == 404
    mock_scheduler.add_job.assert_not_called()

    # The owner is unaffected, as are those that the collection is shared with
    assert client.post("/collections/linked_collection/export").status_code == 202
    assert client.post("/collections/own_collection/export").status_code == 404
    database.collections.update_one(
        {"collection_id": "own_collection"}, {"$set": {"group_ids": [group_id]}}
    )
    assert client.post("/collections/own_collection/export").status_code == 202


@pytest.mark.parametrize("method", ["put", "patch"])
def test_collection_relationships_cannot_be_set(client, database, method):
    collection_id, target_id = f"new_collection_{method}", f"target_collection_{method}"
    client.put("/collections", json={"data": {"collection_id": target_id}})
    target = database.collections.find_one({"collection_id": target_id})
    links = [{"type": "collections", "immutable_id": str(target["_id"])}]

    data = {"collection_id": collection_id, "title": "First"}
    if method == "put":
        data["relationships"] = links
    response = client.put("/collections", json={"data": data})
    assert response.status_code == 201

    if method == "patch":
        response = client.patch(
            f"/collections/{collection_id}",
            json={"data": {"title": "Second", "relationships": links}},
        )
        assert response.status_code == 200

    stored = database.collections.find_one({"collection_id": collection_id})
    assert stored["title"] == ("Second" if method == "patch" else "First")
    assert not stored.get("relationships")


@pytest.fixture
def same_name_collections(client, another_client, database):
    """Two collections with the same `collection_id`, as may exist without the unique index. The
    first was created by `another_client` and the second by `client`, each containing one item."""
    from pydatalab.mongo import create_default_indices

    collection_id = "same_name_collection"
    index_name = "unique collection ID"
    if index_name in database.collections.index_information():
        database.collections.drop_index(index_name)

    for c, name in ((another_client, "first"), (client, "second")):
        temporary_id = f"{collection_id}_{name}"
        response = c.put("/collections", json={"data": {"collection_id": temporary_id}})
        assert response.status_code == 201
        response = c.post(
            "/new-sample/",
            json={
                "new_sample_data": {
                    "item_id": f"same_name_item_{name}",
                    "type": "samples",
                    "collections": [{"collection_id": temporary_id}],
                }
            },
        )
        assert response.status_code == 201

    for name in ("first", "second"):
        database.collections.update_one(
            {"collection_id": f"{collection_id}_{name}"}, {"$set": {"collection_id": collection_id}}
        )

    yield collection_id

    database.items.delete_many(
        {"item_id": {"$in": ["same_name_item_first", "same_name_item_second"]}}
    )
    database.collections.delete_many({"collection_id": collection_id})
    create_default_indices()


def test_collection_export_with_same_name(
    client, another_client, database, mock_scheduler, same_name_collections
):
    """Collections are exported by their database ID, rather than by name."""
    for c, name in ((client, "second"), (another_client, "first")):
        mock_scheduler.add_job.reset_mock()
        response = c.post(f"/collections/{same_name_collections}/export")
        assert response.status_code == 202
        job = mock_scheduler.add_job.call_args.kwargs
        job["func"](*job["args"])

        task = database.tasks.find_one({"task_id": response.json["task_id"]})
        assert task["status"] == TaskStatus.READY

        response = c.get(f"/exports/{task['task_id']}/download")
        assert response.status_code == 200
        assert f"{same_name_collections}.eln.zip" in response.headers["Content-Disposition"]
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            names = archive.namelist()
        os.remove(task["spec"]["file_path"])

        exported = {
            n for n in ("second", "first") if any(f"same_name_item_{n}" in p for p in names)
        }
        assert exported == {name}


def test_startup_with_same_name_collections(database, same_name_collections, caplog):
    """Existing duplicates must not stop the server from starting, but should be reported."""
    from pydatalab.mongo import create_default_indices

    create_default_indices()
    assert "unique collection ID" not in database.collections.index_information()
    assert "unique task ID" in database.tasks.index_information()
    assert same_name_collections in caplog.text


@pytest.mark.parametrize("include_related", [False, True])
def test_item_export_uses_database_ids(client, database, mock_scheduler, include_related):
    """Items are exported by their database ID, rather than by `item_id`."""
    item_ids = [f"export_by_database_id_{include_related}_{i}".lower() for i in range(3)]

    def create_items():
        for item_id in item_ids:
            response = client.post(
                "/new-sample/",
                json={"new_sample_data": {"item_id": item_id, "type": "samples"}},
            )
            assert response.status_code == 201

    def delete_items():
        for item_id in item_ids:
            response = client.post("/delete-sample/", json={"item_id": item_id})
            assert response.status_code == 200

    def start_export():
        body = {}
        if include_related:
            # The main item can also be listed as a related item
            body = {"include_related": True, "related_item_ids": item_ids}
        response = client.post(f"/items/{item_ids[0]}/export", json=body)
        assert response.status_code == 202
        return response.json["task_id"], mock_scheduler.add_job.call_args.kwargs

    create_items()
    task_id, job = start_export()
    delete_items()
    create_items()

    # The requested items no longer exist, even though others now have the same `item_id`
    job["func"](*job["args"])
    task = database.tasks.find_one({"task_id": task_id})
    assert task["status"] == TaskStatus.ERROR
    assert "not found" in task["error_message"]

    # A new export finds the new items
    task_id, job = start_export()
    job["func"](*job["args"])
    response = client.get(f"/exports/{task_id}/download")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
        exported = {Path(n).parent.name for n in archive.namelist() if n.endswith("/metadata.json")}
    assert exported == (set(item_ids) if include_related else {item_ids[0]})

    delete_items()
    for task in database.tasks.find({"spec.item_id": item_ids[0]}):
        if task["spec"].get("file_path"):
            os.remove(task["spec"]["file_path"])
    database.tasks.delete_many({"spec.item_id": item_ids[0]})
