import io
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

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
    database.tasks.insert_one(task.dict())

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
    database.tasks.insert_one(task.dict())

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
    database.tasks.insert_one(task.dict())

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
    database.tasks.insert_one(task.dict())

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
    database.tasks.insert_one(task.dict())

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
    database.tasks.insert_one(task.dict())

    response = client.get(f"/exports/{task_id}/download")
    assert response.status_code == 400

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
    database.tasks.insert_one(task.dict())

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
    database.tasks.insert_one(task.dict())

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
    database.tasks.insert_one(task.dict())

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
    database.tasks.insert_one(task.dict())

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
    database.tasks.insert_one(old_task.dict())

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
    database.tasks.insert_one(recent_task.dict())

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
    database.tasks.insert_one(task.dict())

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
    database.tasks.insert_one(task.dict())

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

    for related_item_ids in (
        [related_export_items["private"]],
        # One readable and one unreadable item is still refused as a whole
        [related_export_items["shared"], related_export_items["private"]],
    ):
        response = _export_related(another_client, root_id, related_item_ids)
        assert response.status_code == 404
        assert response.json["message"] == "Item not found"

    # Nothing was queued or recorded for the refused exports
    assert not mock_scheduler.add_job.called
    assert database.tasks.count_documents({}) == tasks_before


def test_item_export_unreadable_and_missing_related_items_look_the_same(
    another_client, related_export_items, mock_scheduler
):
    root_id = related_export_items["root"]

    private = _export_related(another_client, root_id, [related_export_items["private"]])
    missing = _export_related(another_client, root_id, ["export_related_does_not_exist"])
    missing_root = _export_related(
        another_client, "export_root_does_not_exist", [related_export_items["shared"]]
    )

    assert private.status_code == missing.status_code == missing_root.status_code == 404
    assert private.json == missing.json == missing_root.json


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


@pytest.fixture
def same_name_collections(client, another_client, database):
    """Two collections with the same `collection_id`, as may exist in databases from before the
    unique index was added. The first belongs to `another_client` and the second to `client`, and
    each contains one of its owner's items."""
    from pydatalab.mongo import create_default_indices

    collection_id = "same_name_collection"
    index_name = "unique collection ID"
    if index_name in database.collections.index_information():
        database.collections.drop_index(index_name)

    for c, name in ((another_client, "theirs"), (client, "mine")):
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

    for name in ("theirs", "mine"):
        database.collections.update_one(
            {"collection_id": f"{collection_id}_{name}"}, {"$set": {"collection_id": collection_id}}
        )

    yield collection_id

    database.items.delete_many(
        {"item_id": {"$in": ["same_name_item_theirs", "same_name_item_mine"]}}
    )
    database.collections.delete_many({"collection_id": collection_id})
    create_default_indices()


def test_collection_export_uses_the_collection_that_was_checked(
    client, another_client, database, mock_scheduler, same_name_collections
):
    """The background job must export the collection that the user's access was checked for, even
    if there is another with the same name."""
    for c, name in ((client, "mine"), (another_client, "theirs")):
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

        exported = {n for n in ("mine", "theirs") if any(f"same_name_item_{n}" in p for p in names)}
        assert exported == {name}


def test_startup_with_same_name_collections(database, same_name_collections, caplog):
    """Existing duplicates must not stop the server from starting, but should be reported."""
    from pydatalab.mongo import create_default_indices

    create_default_indices()
    assert "unique collection ID" not in database.collections.index_information()
    assert "unique task ID" in database.tasks.index_information()
    assert same_name_collections in caplog.text


def test_saving_a_collection_leaves_others_with_the_same_name(
    client, another_client, database, same_name_collections
):
    """Saving must update the collection that the user's access was checked for, and never its
    creators or groups."""
    query = {"collection_id": same_name_collections}
    theirs, mine = database.collections.find(query).sort("_id", 1)

    response = client.patch(
        f"/collections/{same_name_collections}", json={"data": {"title": "New title"}}
    )
    assert response.status_code == 200

    assert database.collections.find_one({"_id": theirs["_id"]}) == theirs
    saved = database.collections.find_one({"_id": mine["_id"]})
    assert saved["title"] == "New title"
    assert saved["creator_ids"] == mine["creator_ids"]
    assert client.get("/get-item-data/same_name_item_theirs").status_code == 404


def _assert_error(response, status_code: int, title: str, message: str = ""):
    assert response.status_code == status_code, response.get_data(as_text=True)
    assert response.json["status"] == "error"
    assert message in response.json["message"]


@pytest.mark.parametrize("padded_id", ["{} ", " {}", "\t{}\n"])
def test_collection_id_is_unique_after_stripping(client, another_client, database, padded_id):
    collection_id = f"stripped-collection-{len(padded_id)}-{padded_id.index('{')}"
    response = client.put("/collections", json={"data": {"collection_id": collection_id}})
    assert response.status_code == 201

    for c in (client, another_client):
        _assert_error(
            c.put(
                "/collections", json={"data": {"collection_id": padded_id.format(collection_id)}}
            ),
            409,
            "Conflict",
            "already exists in database",
        )
    assert database.collections.count_documents({"collection_id": collection_id}) == 1


def test_collection_id_must_be_a_string(client, another_client):
    response = client.put("/collections", json={"data": {"collection_id": "string-collection"}})
    assert response.status_code == 201

    for collection_id in (
        {"$regex": "^string-coll"},
        {"$regex": "^no-such-coll"},
        {"$ne": None},
        ["string-collection"],
        None,
    ):
        _assert_error(
            another_client.put("/collections", json={"data": {"collection_id": collection_id}}),
            400,
            "BadRequest",
            "Unable to create new collection",
        )

    _assert_error(
        another_client.put("/collections", json={"data": {"title": "No ID"}}),
        400,
        "BadRequest",
        "Unable to create new collection",
    )


def test_collection_id_is_unique_in_database(client, database):
    """Two requests that both pass the check for existing IDs cannot both be stored."""
    response = client.put("/collections", json={"data": {"collection_id": "raced-collection"}})
    assert response.status_code == 201

    with pytest.raises(DuplicateKeyError):
        database.collections.insert_one({"collection_id": "raced-collection"})

    with patch("pydatalab.routes.v0_1.collections.flask_mongo") as mock_mongo:
        mock_mongo.db.collections.find_one.return_value = None
        mock_mongo.db.collections.insert_one = database.collections.insert_one
        _assert_error(
            client.put("/collections", json={"data": {"collection_id": "raced-collection"}}),
            409,
            "Conflict",
            "already exists in database",
        )
    assert database.collections.count_documents({"collection_id": "raced-collection"}) == 1
