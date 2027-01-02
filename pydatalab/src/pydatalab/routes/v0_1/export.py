# This file was edited with the assistance of an AI model and requires human review from the contributor.
import contextlib
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bson import ObjectId
from flask import Blueprint, jsonify, make_response, request, send_file
from flask_login import current_user
from werkzeug.exceptions import BadRequest, Conflict, NotFound

from pydatalab.config import CONFIG
from pydatalab.export import create_eln_file
from pydatalab.logger import LOGGER
from pydatalab.models.tasks import ExportTaskSpec, Task, TaskStage, TaskStatus, TaskType
from pydatalab.mongo import flask_mongo
from pydatalab.permissions import active_users_or_get_only
from pydatalab.scheduler import task_scheduler

EXPORT = Blueprint("export", __name__)

_app = None

EXPORT_MAX_AGE_HOURS = 24
"""Generated `.eln` files (and their export tasks) are purged this many hours
after creation by the periodic :func:`_cleanup_old_exports` job."""


def _export_dir() -> Path:
    """The directory in which generated `.eln` files are stored.

    Single source of truth shared by export generation, the cleanup job, and
    (by convention) the nginx alias in :data:`X_ACCEL_EXPORT_LOCATION`.
    """
    return Path(tempfile.gettempdir()) / "eln-exports"


def _is_export_path_safe(file_path: str, task_id: str) -> bool:
    """Whether a task's stored ``file_path`` is a legitimate generated export.

    Defends :func:`download_export` and :func:`_cleanup_old_exports` against
    serving or deleting arbitrary local files should a task document become
    corrupted or tampered with. Generated exports are always written as
    ``<export_dir>/<task_id>.eln.zip`` (see :func:`_do_export`), so the resolved
    path must match that location *exactly* — both the directory and the random
    per-task ``<task_id>.eln.zip`` basename — so a path such as
    ``/some/other/dir/<task_id>.eln.zip`` or ``/etc/passwd`` is rejected.
    """
    try:
        expected = (_export_dir() / f"{task_id}.eln.zip").resolve()
        return Path(file_path).resolve() == expected
    except (OSError, ValueError, RuntimeError):
        return False


def _check_export_dir() -> None:
    """Ensure the export directory exists and is writable, raising if not.

    Called at startup so that a misconfigured export location fails loudly,
    rather than only surfacing later as a failed export task for the user.
    """
    export_dir = _export_dir()
    try:
        export_dir.mkdir(exist_ok=True, parents=True)
    except OSError as exc:
        raise RuntimeError(f"Unable to create `.eln` export directory {export_dir}: {exc}")

    if not os.access(export_dir, os.W_OK | os.X_OK):
        raise RuntimeError(f"`.eln` export directory {export_dir} is not writable.")


@EXPORT.record_once
def _register_app(state):
    global _app
    _app = state.app

    _check_export_dir()

    task_scheduler.add_periodic_job(
        func=_cleanup_old_exports,
        job_id="export_file_cleanup",
        hours=EXPORT_MAX_AGE_HOURS,
    )
    LOGGER.info("Registered export cleanup job (every %d hours)", EXPORT_MAX_AGE_HOURS)


def _cleanup_old_exports():
    """Periodic cleanup of generated `.eln` exports older than the max age.

    Runs on an interval via APScheduler. Deletes any export task whose file is
    older than :data:`EXPORT_MAX_AGE_HOURS`, removing both the on-disk `.eln`
    file and the task document. Idempotent and safe to run per-worker.
    """
    app_ctx = _app.app_context() if _app else contextlib.nullcontext()

    with app_ctx:
        age_cutoff = datetime.now(tz=timezone.utc) - timedelta(hours=EXPORT_MAX_AGE_HOURS)

        old_tasks = flask_mongo.db.tasks.find(
            {
                "type": TaskType.EXPORT,
                "created_at": {"$lt": age_cutoff},
            },
            {"task_id": 1, "spec.file_path": 1},
        )

        deleted_files = 0
        task_ids = []
        for task in old_tasks:
            task_ids.append(task["task_id"])
            file_path = task.get("spec", {}).get("file_path")
            if file_path and not _is_export_path_safe(file_path, task["task_id"]):
                LOGGER.warning(
                    "Refusing to remove unexpected export path %s for task %s",
                    file_path,
                    task["task_id"],
                )
            elif file_path:
                try:
                    os.remove(file_path)
                    deleted_files += 1
                except FileNotFoundError:
                    pass
                except OSError as exc:
                    LOGGER.warning("Could not remove export file %s: %s", file_path, exc)

        if not task_ids:
            return

        result = flask_mongo.db.tasks.delete_many(
            {"task_id": {"$in": task_ids}, "type": TaskType.EXPORT}
        )

        LOGGER.info(
            "Cleaned up %d old export tasks and %d export files",
            result.deleted_count,
            deleted_files,
        )


@EXPORT.before_request
@active_users_or_get_only
def _(): ...


def _do_export(
    task_id: str,
    collection_id: str | None = None,
    item_id: str | None = None,
    export_type: str = "collection",
    related_item_ids: list[str] | None = None,
    collection_immutable_id: ObjectId | None = None,
    item_immutable_ids: list[ObjectId] | None = None,
):
    def add_stage(message: str, level: str = "info"):
        stage = TaskStage(timestamp=datetime.now(tz=timezone.utc), message=message, level=level)
        flask_mongo.db.tasks.update_one(
            {"task_id": task_id}, {"$push": {"spec.stages": stage.model_dump()}}
        )

    try:
        flask_mongo.db.tasks.update_one(
            {"task_id": task_id}, {"$set": {"status": TaskStatus.PROCESSING}}
        )

        export_dir = _export_dir()
        export_dir.mkdir(exist_ok=True, parents=True)

        output_path = export_dir / f"{task_id}.eln.zip"

        if export_type == "collection":
            create_eln_file(
                str(output_path),
                collection_id=collection_id,
                collection_immutable_id=collection_immutable_id,
                on_stage=add_stage,
            )
        elif export_type in ["item", "graph"]:
            create_eln_file(
                str(output_path),
                item_id=item_id,
                related_item_ids=related_item_ids,
                item_immutable_ids=item_immutable_ids,
                on_stage=add_stage,
            )

        flask_mongo.db.tasks.update_one(
            {"task_id": task_id},
            {
                "$set": {
                    "status": TaskStatus.READY,
                    "spec.file_path": str(output_path),
                    "completed_at": datetime.now(tz=timezone.utc),
                }
            },
        )

    except Exception as e:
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


def _generate_export_in_background(
    task_id: str,
    collection_id: str | None = None,
    item_id: str | None = None,
    export_type: str = "collection",
    related_item_ids: list[str] | None = None,
    collection_immutable_id: ObjectId | None = None,
    item_immutable_ids: list[ObjectId] | None = None,
):
    app_ctx = _app.app_context() if _app is not None else contextlib.nullcontext()
    with app_ctx:
        _do_export(
            task_id,
            collection_id,
            item_id,
            export_type,
            related_item_ids,
            collection_immutable_id,
            item_immutable_ids,
        )


def _quote_ids(ids: list[str], limit: int = 5) -> str:
    """Format IDs for an error message shown to the user, naming at most `limit` of them,
    e.g., `"a", "b" and 3 more`."""
    quoted = [f'"{id_}"' for id_ in ids[:limit]]
    if len(ids) > limit:
        return f"{', '.join(quoted)} and {len(ids) - limit} more"
    return ", ".join(quoted)


@EXPORT.route("/collections/<string:collection_id>/export", methods=["POST"])
def start_collection_export(collection_id: str):
    from pydatalab.permissions import get_default_permissions

    # The export includes every item in the collection, so requires direct access to it, rather
    # than via another collection, which does not give access to the items
    collection_with_perms = flask_mongo.db.collections.find_one(
        {
            "collection_id": collection_id,
            **get_default_permissions(user_only=False, inherit_from_collections=False),
        }
    )
    if not collection_with_perms:
        raise NotFound(
            f"Collection {_quote_ids([collection_id])} was not found, "
            "or you do not have access to it."
        )

    task_id = str(uuid.uuid4())

    creator_id = current_user.person.immutable_id

    export_task = Task(
        task_id=task_id,
        type=TaskType.EXPORT,
        creator_id=creator_id,
        status=TaskStatus.PENDING,
        spec=ExportTaskSpec(
            collection_id=collection_id,
            export_type="collection",
        ),
    )

    flask_mongo.db.tasks.insert_one(export_task.model_dump(exclude_none=False))

    task_scheduler.add_job(
        func=_generate_export_in_background,
        args=[task_id, collection_id, None, "collection", None, collection_with_perms["_id"]],
        job_id=f"export_{task_id}",
    )

    return jsonify(
        {"status": "success", "task_id": task_id, "status_url": f"/exports/{task_id}/status"}
    ), 202


@EXPORT.route("/exports/<string:task_id>/status", methods=["GET"])
def get_export_status(task_id: str):
    task = flask_mongo.db.tasks.find_one(
        {
            "task_id": task_id,
            "creator_id": current_user.person.immutable_id,
            "type": TaskType.EXPORT,
        }
    )

    if not task:
        raise NotFound("Export task not found")

    response = {
        "status": task["status"],
        "created_at": task["created_at"].isoformat() if task.get("created_at") else None,
    }

    if task.get("spec", {}).get("stages"):
        response["stages"] = task["spec"]["stages"]

    if task["status"] == TaskStatus.READY:
        response["download_url"] = f"/exports/{task_id}/download"
        response["completed_at"] = (
            task["completed_at"].isoformat() if task.get("completed_at") else None
        )

    if task["status"] == TaskStatus.ERROR:
        response["error_message"] = task.get("error_message")
        response["completed_at"] = (
            task["completed_at"].isoformat() if task.get("completed_at") else None
        )

    return jsonify(response), 200


# Internal nginx location that aliases the on-disk export directory (see
# `_do_export`, which writes to `<tempdir>/eln-exports/`). The matching nginx
# config marks this location `internal;` so clients cannot request it directly:
#
#     location /_protected_exports/ {
#         internal;
#         alias /tmp/eln-exports/;   # must match the export dir used in _do_export
#     }
#
# Only the basename of the export file is appended, so the alias above is the
# single source of truth for where the bytes live on disk.
X_ACCEL_EXPORT_LOCATION = "/_protected_exports"

EXPORT_MIMETYPE = "application/vnd.eln+zip"


def _serve_export_file(file_path: str, filename: str):
    """Return a response that delivers a generated export file to the client.

    When `CONFIG.USE_X_ACCEL_REDIRECT` is enabled (nginx deployments), the
    gunicorn worker does *not* stream the bytes itself: it returns an empty
    response carrying an `X-Accel-Redirect` header, and nginx serves the file
    off disk with kernel sendfile. This frees the worker the instant auth
    passes, so multi-GB downloads no longer tie up (or time out) a worker.

    Otherwise (dev/test, a non-nginx proxy, or running without a proxy) we fall
    back to streaming the file directly through Flask with `send_file`.
    """
    if CONFIG.USE_X_ACCEL_REDIRECT:
        # Map the absolute on-disk path to the internal nginx location by
        # basename; nginx's `alias` resolves it back to the real directory.
        internal_uri = f"{X_ACCEL_EXPORT_LOCATION}/{Path(file_path).name}"

        response = make_response("")
        response.headers["X-Accel-Redirect"] = internal_uri
        response.headers["Content-Type"] = EXPORT_MIMETYPE
        response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        # Deliberately omit Content-Length: nginx sets it from the file it serves.
        return response

    return send_file(
        file_path, as_attachment=True, download_name=filename, mimetype=EXPORT_MIMETYPE
    )


@EXPORT.route("/exports/<string:task_id>/download", methods=["GET"])
def download_export(task_id: str):
    current_creator_id = current_user.person.immutable_id
    task = flask_mongo.db.tasks.find_one(
        {"task_id": task_id, "creator_id": current_creator_id, "type": TaskType.EXPORT}
    )

    if not task:
        raise NotFound("Export task not found")

    if task["status"] != TaskStatus.READY:
        raise Conflict(f"Export is not ready. Current status: {task['status']}")

    spec = task.get("spec", {})
    file_path = spec.get("file_path")
    if (
        not file_path
        or not _is_export_path_safe(file_path, task_id)
        or not os.path.exists(file_path)
    ):
        raise NotFound("Export file not found")

    filename = f"{spec.get('collection_id') or spec.get('item_id')}.eln.zip"

    return _serve_export_file(file_path, filename)


@EXPORT.route("/items/<string:item_id>/export", methods=["POST"])
def start_item_export(item_id: str):
    from pydatalab.permissions import get_default_permissions

    item_data = flask_mongo.db.items.find_one(
        {"item_id": item_id, **get_default_permissions(user_only=False)}
    )
    if not item_data:
        raise NotFound(
            f"Item {_quote_ids([item_id])} was not found, or you do not have access to it."
        )

    task_id = str(uuid.uuid4())

    creator_id = current_user.person.immutable_id

    export_type = "item"
    related_item_ids = None
    item_immutable_ids = [item_data["_id"]]

    request_data = request.get_json() or {}
    if request_data.get("include_related"):
        related_item_ids = request_data.get("related_item_ids", [])
        if not related_item_ids:
            raise BadRequest("related_item_ids required when include_related is true")
        if not isinstance(related_item_ids, list) or not all(
            isinstance(related_id, str) for related_id in related_item_ids
        ):
            raise BadRequest("related_item_ids must be a list of item IDs")

        # Check that every related item is readable by the user before the job is queued.
        # Refuse the whole export if any are missing or unreadable, naming them without
        # saying which of the two applies, so that this cannot be used to tell whether
        # a private item exists.
        related_item_ids = list(dict.fromkeys(related_item_ids))
        readable_ids = {
            doc["item_id"]: doc["_id"]
            for doc in flask_mongo.db.items.find(
                {
                    "item_id": {"$in": related_item_ids},
                    **get_default_permissions(user_only=False),
                },
                projection={"item_id": 1},
            )
        }
        refused_ids = [
            related_id for related_id in related_item_ids if related_id not in readable_ids
        ]
        if refused_ids:
            raise NotFound(
                "Some related items were not found, or you do not have access to them: "
                f"{_quote_ids(refused_ids)}."
            )

        item_immutable_ids += [
            readable_ids[related_id] for related_id in related_item_ids if related_id != item_id
        ]
        export_type = "graph"

    export_task = Task(
        task_id=task_id,
        type=TaskType.EXPORT,
        creator_id=creator_id,
        status=TaskStatus.PENDING,
        spec=ExportTaskSpec(
            item_id=item_id,
            export_type=export_type,
        ),
    )

    flask_mongo.db.tasks.insert_one(export_task.model_dump(exclude_none=False))

    task_scheduler.add_job(
        func=_generate_export_in_background,
        args=[
            task_id,
            None,
            item_id,
            export_type,
            related_item_ids,
            None,
            item_immutable_ids,
        ],
        job_id=f"export_{task_id}",
    )

    return jsonify(
        {"status": "success", "task_id": task_id, "status_url": f"/exports/{task_id}/status"}
    ), 202
