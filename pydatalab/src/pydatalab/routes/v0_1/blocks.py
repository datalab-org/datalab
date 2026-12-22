# This file was edited with the assistance of an AI model and requires human review from the contributor.
import contextlib
import json
import time
import traceback
import uuid
from datetime import datetime, timedelta, timezone

import gridfs
from flask import Blueprint, jsonify, request
from flask_login import current_user, login_user
from pymongo import ReturnDocument
from werkzeug.exceptions import BadRequest, Forbidden, NotFound, NotImplemented

from pydatalab.apps import BLOCK_TYPES, is_block_type_available
from pydatalab.blocks import store
from pydatalab.blocks.base import DataBlock
from pydatalab.config import CONFIG
from pydatalab.logger import LOGGER
from pydatalab.login import get_by_id
from pydatalab.models.tasks import BlockProcessingTaskSpec, Task, TaskStage, TaskStatus, TaskType
from pydatalab.models.utils import BLOCK_ID_REGEX, is_valid_block_id
from pydatalab.mongo import flask_mongo, get_database
from pydatalab.permissions import active_users_or_get_only, get_default_permissions
from pydatalab.scheduler import task_scheduler
from pydatalab.utils import CustomJSONEncoder

_app = None
"""Module-level reference to the Flask app, set once at blueprint registration.
Used by background tasks that need an app/request context but run outside of
a real HTTP request (e.g. APScheduler jobs).
"""


def _process_block_async(
    task_id: str,
    block_data: dict,
    event_data: dict | None,
    creator_id: str | None = None,
    persist: bool = True,
):
    """Processes a block asynchronously in a background thread.

    This is the entry point for block processing jobs scheduled via APScheduler.
    It sets up a Flask app and request context so that ``current_user`` (and
    therefore ``get_default_permissions``) works within the block processing
    pipeline, even though there is no real HTTP request.

    The generated block data (which can be very large, e.g. full bokeh plots
    with embedded datasets) is written to a GridFS transfer buffer keyed by
    ``task_id``. The status endpoint reads this buffer once and deletes it on
    delivery — the GridFS data is ephemeral and only exists to bridge the async
    worker and the client's next status poll.

    Block state is also persisted to the item's ``blocks_obj`` in the normal
    way via ``_save_block_to_db``, so the GridFS data is not the source of
    truth — just the transport mechanism for the immediate response.
    When ``persist`` is ``False`` (the requesting user can read but not write
    the item), the block is processed and returned but nothing is saved.
    """
    app_ctx = _app.app_context() if _app else contextlib.nullcontext()
    req_ctx = _app.test_request_context(method="POST") if _app else contextlib.nullcontext()

    def add_stage(message: str, level: str = "info", traceback: str | None = None):
        stage = TaskStage(
            timestamp=datetime.now(tz=timezone.utc), message=message, level=level, detail=traceback
        )
        flask_mongo.db.tasks.update_one(
            {"task_id": task_id}, {"$push": {"spec.stages": stage.model_dump()}}
        )

    start = time.perf_counter()
    log_context = {
        "task_id": task_id,
        "block_type": block_data.get("blocktype"),
        "item_id": block_data.get("item_id"),
    }

    with app_ctx, req_ctx:
        if creator_id:
            user = get_by_id(str(creator_id))
            if user:
                login_user(user)

        try:
            LOGGER.info(
                "Task %s: starting processing",
                task_id,
                extra={**log_context, "task_status": TaskStatus.PROCESSING.value},
            )
            flask_mongo.db.tasks.update_one(
                {"task_id": task_id}, {"$set": {"status": TaskStatus.PROCESSING}}
            )
            add_stage("Processing started")

            block_type = block_data["blocktype"]
            add_stage(f"Loading {block_type} block from database")

            stored_item = flask_mongo.db.items.find_one(
                {"item_id": block_data["item_id"], **get_default_permissions(user_only=False)},
                projection={f"blocks_obj.{block_data['block_id']}": 1},
            )
            stored_blocks = store.load_blocks_obj(stored_item or {})
            stored_block_data = stored_blocks.get(block_data["block_id"])

            block = BLOCK_TYPES[block_type].from_web(block_data, stored_data=stored_block_data)

            if event_data:
                add_stage("Processing block events")
                try:
                    block.process_events(event_data)
                except NotImplementedError:
                    pass

            if persist:
                add_stage("Saving block state to database")
                _save_block_to_db(block)

            add_stage("Generating visualization data")
            web_data = block.to_web()

            bucket = gridfs.GridFSBucket(get_database(), bucket_name="block_data")
            block_data_bytes = json.dumps(web_data, cls=CustomJSONEncoder).encode("utf-8")
            bucket.upload_from_stream(task_id, block_data_bytes)

            if persist:
                add_stage("Saving final results to database")
                _save_block_to_db(block)
            else:
                add_stage("Results not saved: read-only access to this item")

            LOGGER.info(
                "Task %s: completed successfully",
                task_id,
                extra={
                    **log_context,
                    "task_status": TaskStatus.READY.value,
                    "duration_ms": round(1000 * (time.perf_counter() - start), 3),
                },
            )
            add_stage("Processing completed successfully", level="info")
            flask_mongo.db.tasks.update_one(
                {"task_id": task_id},
                {
                    "$set": {
                        "status": TaskStatus.READY,
                        "completed_at": datetime.now(tz=timezone.utc),
                    }
                },
            )

        except Exception as e:
            LOGGER.exception(
                "Task %s: failed with error: %s",
                task_id,
                e,
                extra={
                    **log_context,
                    "task_status": TaskStatus.ERROR.value,
                    "duration_ms": round(1000 * (time.perf_counter() - start), 3),
                },
            )
            add_stage(
                f"Error during processing: {str(e)}",
                level="error",
                traceback=traceback.format_exc(),
            )
            flask_mongo.db.tasks.update_one(
                {"task_id": task_id},
                {
                    "$set": {
                        "status": TaskStatus.ERROR,
                        "error_message": str(e),
                        "completed_at": datetime.now(tz=timezone.utc),
                    }
                },
            )


TASK_MAX_AGE_HOURS = 6
TASK_TIMEOUT_HOURS = 1


def _cleanup_stale_tasks():
    """Periodic cleanup of stale block processing tasks and their GridFS data.

    Runs on an interval via APScheduler. Handles two cases:
    - Tasks stuck in PENDING/PROCESSING for longer than the timeout: marked as ERROR.
    - Completed/errored tasks older than the max age: deleted along with any
      associated GridFS transfer buffer data.
    """
    app_ctx = _app.app_context() if _app else contextlib.nullcontext()

    with app_ctx:
        now = datetime.now(tz=timezone.utc)
        timeout_cutoff = now - timedelta(hours=TASK_TIMEOUT_HOURS)
        age_cutoff = now - timedelta(hours=TASK_MAX_AGE_HOURS)

        # Mark timed-out tasks as errors
        timed_out = flask_mongo.db.tasks.update_many(
            {
                "type": TaskType.BLOCK_PROCESSING,
                "status": {"$in": [TaskStatus.PENDING, TaskStatus.PROCESSING]},
                "created_at": {"$lt": timeout_cutoff},
            },
            {
                "$set": {
                    "status": TaskStatus.ERROR,
                    "error_message": f"Task timed out after {TASK_TIMEOUT_HOURS} hour(s)",
                    "completed_at": now,
                }
            },
        )
        if timed_out.modified_count:
            LOGGER.warning("Marked %d timed-out block tasks as errored", timed_out.modified_count)

        # Find old completed/errored tasks to purge
        old_tasks = flask_mongo.db.tasks.find(
            {
                "type": TaskType.BLOCK_PROCESSING,
                "status": {"$in": [TaskStatus.READY, TaskStatus.ERROR]},
                "created_at": {"$lt": age_cutoff},
            },
            {"task_id": 1},
        )

        task_ids = [t["task_id"] for t in old_tasks]
        if not task_ids:
            return

        # Delete associated GridFS files
        bucket = gridfs.GridFSBucket(get_database(), bucket_name="block_data")
        deleted_files = 0
        for task_id in task_ids:
            for grid_file in bucket.find({"filename": task_id}):
                try:
                    bucket.delete(grid_file._id)
                    deleted_files += 1
                except Exception as e:
                    LOGGER.error("Error deleting GridFS file for task %s: %s", task_id, str(e))

        # Delete the task documents
        result = flask_mongo.db.tasks.delete_many(
            {"task_id": {"$in": task_ids}, "type": TaskType.BLOCK_PROCESSING}
        )

        LOGGER.info(
            "Cleaned up %d old block tasks and %d GridFS files",
            result.deleted_count,
            deleted_files,
        )


BLOCKS = Blueprint("blocks", __name__)


@BLOCKS.record_once
def _register_cleanup_job(state):
    global _app
    _app = state.app

    task_scheduler.add_periodic_job(
        func=_cleanup_stale_tasks,
        job_id="block_task_cleanup",
        hours=TASK_MAX_AGE_HOURS,
    )
    LOGGER.info("Registered block task cleanup job (every %d hours)", TASK_MAX_AGE_HOURS)


@BLOCKS.before_request
@active_users_or_get_only
def _(): ...


@BLOCKS.route("/add-data-block/", methods=["POST"])
@BLOCKS.route("/blocks/", methods=["PUT"])
def add_data_block():
    """Call with AJAX to add a block to the sample"""

    request_json = request.get_json()

    # pull out required arguments from json
    block_type = request_json["block_type"]
    item_id = request_json["item_id"]
    insert_index = request_json["index"]

    if block_type not in BLOCK_TYPES:
        raise NotImplemented(  # noqa
            f"Invalid block type {block_type!r}, must be one of {BLOCK_TYPES.keys()}"
        )

    # Check the item exists and the user has write access before creating the
    # block document, to avoid orphaning it below.
    item = flask_mongo.db.items.find_one(
        {"item_id": item_id, **get_default_permissions(user_only=True)}, {"_id": 1, "type": 1}
    )
    if not item:
        raise BadRequest(f"Update failed. {item_id=} is probably incorrect.")

    item_type = item.get("type")
    if not is_block_type_available(block_type, item_type):
        raise Forbidden(
            f"Block type {block_type!r} is not available in this deployment "
            f"for item type {item_type!r}."
        )

    block = BLOCK_TYPES[block_type](item_id=item_id)

    if insert_index:
        display_order_update = {
            "$each": [block.block_id],
            "$position": insert_index,
        }
    else:
        display_order_update = block.block_id

    # New blocks are born as separate documents in the `blocks` collection;
    # the item only stores a reference to them. No version is committed until
    # the next item version snapshot.
    block_immutable_id = store.create_block_document(block)

    result = flask_mongo.db.items.update_one(
        {"item_id": item_id, **get_default_permissions(user_only=True)},
        {
            "$push": {"display_order": display_order_update},
            "$set": {f"blocks_obj.{block.block_id}": {"immutable_id": block_immutable_id}},
        },
    )

    if result.modified_count < 1:
        store.delete_block_document(block_immutable_id)
        raise BadRequest(f"Update failed. {item_id=} is probably incorrect.")

    # get the new display_order:
    display_order_result = flask_mongo.db.items.find_one(
        {"item_id": item_id, **get_default_permissions(user_only=True)}, {"display_order": 1}
    )

    return jsonify(
        status="success",
        new_block_obj=block.to_web(),
        new_block_insert_index=insert_index
        if insert_index is None
        else len(display_order_result["display_order"]) - 1,
        new_display_order=display_order_result["display_order"],
    )


def _save_block_to_db(block: DataBlock):
    """Save data for a single block within an item to the database,
    overwriting previous data saved there.

    The write is authorized against the parent item and then branches on the
    block's stored form: a referenced block updates its `blocks` document,
    while a legacy embedded block is written back into the item's `blocks_obj`
    as before (a block never changes form).

    Parameters:
        block: The instance of DataBlock to save.

    """
    updated_block = block.to_db()
    update = {"$set": {f"blocks_obj.{block.block_id}": updated_block}}

    stored_blocks_obj_value = store.authorize_and_get_blocks_data(
        block.data.get("item_id"), block.block_id
    )
    if stored_blocks_obj_value is None:
        raise BadRequest(
            f"Failed to save block, likely because block_id ({block.block_id}) wasn't found on item ({block.data.get('item_id')})"
        )

    if store.is_block_reference(stored_blocks_obj_value):
        store.update_block_document(stored_blocks_obj_value["immutable_id"], updated_block)
    else:
        match = {
            "item_id": block.data["item_id"],
            f"blocks_obj.{block.block_id}": {"$exists": True},
            **get_default_permissions(user_only=True),
        }
        result = flask_mongo.db.items.update_one(match, update)

        if result.matched_count != 1:
            raise BadRequest(
                f"Failed to save block, likely because item_id ({block.data.get('item_id')}) and/or block_id ({block.block_id}) wasn't found"
            )


@BLOCKS.route("/update-block/", methods=["POST"])
@BLOCKS.route("/blocks/", methods=["POST"])
def update_block():
    """Updates the server-side data block based on received JSON, including triggering
    any events associated with the given block type.

    """

    request_json = request.get_json()
    block_data = request_json["block_data"]
    event_data = request_json.get("event_data", None)

    block_id = block_data.get("block_id")
    if not is_valid_block_id(block_id):
        raise BadRequest(f"Invalid block ID {block_id!r}: must match {BLOCK_ID_REGEX!r}.")

    block_type = block_data["blocktype"]

    if block_type not in BLOCK_TYPES:
        raise NotImplemented(  # noqa: F901
            f"Invalid block type {block_type!r}, must be one of {BLOCK_TYPES.keys()}"
        )

    # The `item_id` stored inside a block payload is a copy taken when the block
    # was created, so it is stale if the item's ID has since changed. Prefer the
    # parent identifier given at the top level of the request (`refcode`, then
    # `item_id`), falling back to the payload's copy for older clients.
    if refcode := request_json.get("refcode"):
        if len(refcode.split(":")) != 2:
            refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"
        parent_match = {"refcode": refcode}
    elif item_id := request_json.get("item_id") or block_data.get("item_id"):
        parent_match = {"item_id": item_id}
    else:
        raise BadRequest("Invalid or missing item_id or refcode")

    item = flask_mongo.db.items.find_one(
        {**parent_match, **get_default_permissions(user_only=False)},
        projection={"item_id": 1, f"blocks_obj.{block_data['block_id']}": 1},
    )
    if not item:
        raise NotFound(f"Item {parent_match} not found or not accessible")

    # Anyone who can read the item may process its blocks (e.g., to render them,
    # or to try out different settings), but only those with write access to the
    # item persist the result. This is a second query as read access (which also
    # covers group and collection-inherited access) is broader than write access
    # (creators, managers and, for inventory items, their groups).
    can_write = (
        flask_mongo.db.items.find_one(
            {"item_id": item["item_id"], **get_default_permissions(user_only=True)}, {"_id": 1}
        )
        is not None
    )

    # Re-point the payload at the item's current ID, so that the block (and any
    # plugin code that reads `self.data["item_id"]`) sees the current ID, and so
    # the stored copy is refreshed when the block is saved.
    block_data["item_id"] = item["item_id"]

    # `blocks_obj` holds a reference for separated blocks, so the stored payload
    # has to be resolved before it can restore server-authoritative fields.
    stored_data = store.load_blocks_obj(item).get(block_data["block_id"])
    stored_type = (stored_data or {}).get("blocktype")
    if stored_type is not None and stored_type != block_type:
        raise BadRequest(
            f"Cannot change the type of existing block {block_data['block_id']!r} "
            f"from {stored_type!r} to {block_type!r}."
        )

    block = BLOCK_TYPES[block_type].from_web(block_data, stored_data=stored_data)

    use_async = block_type in CONFIG.ASYNC_BLOCK_TYPES or getattr(
        BLOCK_TYPES[block_type], "_prefers_async", False
    )

    if use_async:
        task_id = str(uuid.uuid4())

        creator_id = current_user.person.immutable_id

        LOGGER.info(
            "Scheduling asynchronous processing for block %s with task id %s",
            block.block_id,
            task_id,
        )

        block_task = Task(
            task_id=task_id,
            type=TaskType.BLOCK_PROCESSING,
            creator_id=creator_id,
            status=TaskStatus.PENDING,
            spec=BlockProcessingTaskSpec(
                item_id=block_data["item_id"],
                block_id=block_data["block_id"],
                stages=[
                    TaskStage(
                        timestamp=datetime.now(tz=timezone.utc),
                        message="Task created and scheduled for asynchronous processing",
                    )
                ],
            ),
        )

        flask_mongo.db.tasks.insert_one(block_task.model_dump())

        task_scheduler.add_job(
            func=_process_block_async,
            args=[task_id, block_data, event_data, creator_id, can_write],
            job_id=task_id,
        )

        return (
            jsonify(
                status="success",
                processing_async=True,
                task_id=task_id,
                status_url=f"/blocks/{task_id}/status",
            ),
            202,
        )
    else:
        if event_data:
            try:
                block.process_events(event_data)
            except NotImplementedError:
                pass

        # Save state from UI, if the user is allowed to
        if can_write:
            _save_block_to_db(block)

        # Reload the block with new UI state
        new_block_data = block.to_web()

        # Save results to DB
        if can_write:
            _save_block_to_db(block)

        return (
            jsonify(status="success", saved_successfully=True, new_block_data=new_block_data),
            200,
        )


@BLOCKS.route("/delete-block/", methods=["POST"])
@BLOCKS.route("/blocks/", methods=["DELETE"])
def delete_block():
    """Completely delete a data block from the database. In the future,
    we may consider preserving data by moving it to a different array,
    or simply making it invisible"""
    request_json = request.get_json()
    item_id = request_json["item_id"]
    block_id = request_json["block_id"]
    if not is_valid_block_id(block_id):
        raise BadRequest(f"Invalid block ID {block_id!r}: must match {BLOCK_ID_REGEX!r}.")

    # Atomically remove the block from the item and read back its pre-deletion
    # state.
    doc_before = flask_mongo.db.items.find_one_and_update(
        {"item_id": item_id, **get_default_permissions(user_only=True)},
        {
            "$pull": {
                "blocks": {"block_id": block_id},
                "display_order": block_id,
            },
            "$unset": {f"blocks_obj.{block_id}": ""},
        },
        projection={f"blocks_obj.{block_id}": 1, "display_order": 1},
        return_document=ReturnDocument.BEFORE,
    )

    stored_blocks_obj_value = (
        (doc_before.get("blocks_obj") or {}).get(block_id) if doc_before else None
    )

    block_was_present = stored_blocks_obj_value is not None or (
        doc_before is not None and block_id in (doc_before.get("display_order") or [])
    )
    if not block_was_present:
        raise BadRequest(f"Update failed. The item_id probably incorrect: {item_id}")

    if store.is_block_reference(stored_blocks_obj_value):
        store.delete_block_document(stored_blocks_obj_value["immutable_id"])

    return (
        jsonify({"status": "success"}),
        200,
    )  # could try to switch to http 204 is "No Content" success with no json


@BLOCKS.route("/blocks/<string:task_id>/status", methods=["GET"])
def get_block_task_status(task_id: str):
    task = flask_mongo.db.tasks.find_one({"task_id": task_id, "type": TaskType.BLOCK_PROCESSING})

    if not task:
        raise NotFound("Task not found")

    response = {
        "status": task["status"],
        "task_id": task_id,
        "created_at": task["created_at"],
    }

    if task.get("spec", {}).get("stages"):
        response["stages"] = task["spec"]["stages"]
    if task.get("completed_at"):
        response["completed_at"] = task["completed_at"]
    if task.get("error_message"):
        response["error_message"] = task["error_message"]

    if task["status"] == TaskStatus.READY:
        item_id = task["spec"]["item_id"]
        block_id = task["spec"]["block_id"]

        item = flask_mongo.db.items.find_one(
            {"item_id": item_id, **get_default_permissions(user_only=False)},
            {f"blocks_obj.{block_id}": 1},
        )

        if item and "blocks_obj" in item and block_id in item["blocks_obj"]:
            bucket = gridfs.GridFSBucket(get_database(), bucket_name="block_data")
            try:
                stream = bucket.open_download_stream_by_name(task_id)
                response["block_data"] = json.loads(stream.read())
                # Clean up: delete the GridFS file now that the client has the data
                bucket.delete(stream._id)
            except gridfs.errors.NoFile:
                response["block_data"] = None

    return jsonify(response), 200
