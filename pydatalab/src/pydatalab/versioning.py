"""Version control utilities for item versioning, for use in item routes."""

import datetime

from flask import request
from flask_login import current_user
from pydantic import ValidationError
from werkzeug.exceptions import NotFound

from pydatalab.logger import LOGGER
from pydatalab.models import ItemVersion
from pydatalab.models.versions import VersionAction, VersionCounter
from pydatalab.mongo import flask_mongo

KNOWN_USER_AGENTS = ["Datalab Python API", "datalab-beholder", "datalab-cheminventory-plugin"]
"""User agents that are treated as special values for versioning purposes,
e.g., to identify automated saves vs. user-initiated saves.

No other agent should be stored to avoid incidental fingerprinting.

"""


def apply_protected_fields(restored_data: dict, current_item: dict) -> dict:
    """Apply protected field values from current item to restored data.

    Protected fields cannot be overwritten during restore to maintain data integrity, e.g.,

    - refcode: Immutable identifier
    - _id: Database primary key
    - immutable_id: Database ObjectId reference
    - creator_ids and group_ids: Ownership/permissions information
    - file_ObjectIds: File attachments managed separately
    - version: Always increments forward to prevent collisions

    Args:
        restored_data: The data being restored from a previous version
        current_item: The current item in the database

    Returns:
        Modified restored_data with protected fields preserved from current_item
    """
    protected_fields = [
        "refcode",
        # `item_id` is a mutable label rather than an identity, but restoring an old
        # one could collide with an item that has since taken it (unique index).
        "item_id",
        "_id",
        "immutable_id",
        "creator_ids",
        "group_ids",
        "file_ObjectIds",
        "version",
    ]

    for field in protected_fields:
        # Fields that the current item lacks must not come back from the snapshot either
        restored_data.pop(field, None)
        if field in current_item:
            restored_data[field] = current_item[field]

    return restored_data


MECHANICAL_FIELDS = {
    "last_modified",
    "version",
    "_id",
    "immutable_id",
    "refcode",
    "creators",
    "groups",
}
"""Fields ignored when deciding whether an item's content has changed.

Covers those that change on every save without reflecting a real edit (`last_modified`,
`version`); identifiers fixed for the life of an item (`_id`, `immutable_id`,
`refcode`), which cannot legitimately differ between an item and its own snapshot; and
`creators`/`groups`, which are inlined by joins for display and written inconsistently
by the creation and save paths -- item creation omits them, `/save-item/` stores
`groups` as null.

The permissions themselves (`creator_ids` and `group_ids`) are deliberately *not* here:
a change of ownership is recorded in an item's history like any other edit.

"""


def item_versions_query(item: dict) -> dict:
    """Return a query for the versions that belong to the given stored item.

    Versions are retained when their item is deleted, so a matching `refcode` alone does not
    prove that a version belongs to this item: the immutable database ID recorded in the
    snapshot must match too. Any snapshots that did not record one are matched by `refcode`.

    Args:
        item: The stored item, with at least its `_id` and `refcode`

    Returns:
        A MongoDB query for the `item_versions` collection

    """
    return {"refcode": item["refcode"], "data._id": {"$in": [item["_id"], None]}}


def get_next_version_number(refcode: str) -> int:
    """Atomically get and increment the version counter for an item.

    Uses a separate counters collection to track version numbers atomically.
    This prevents race conditions when multiple users save versions simultaneously.

    Args:
        refcode: The refcode to get the next version number for

    Returns:
        The next version number (1-indexed)

    """
    result = flask_mongo.db.version_counters.find_one_and_update(
        {"refcode": refcode},
        {"$inc": {"counter": 1}},
        upsert=True,
        return_document=True,  # Return the document after update
    )

    # Validate the result with Pydantic
    try:
        counter_doc = VersionCounter(**result)
        return counter_doc.counter
    except ValidationError as exc:
        LOGGER.error(
            "Version counter validation failed for refcode %s: %s",
            refcode,
            str(exc),
        )
        # Fallback: return raw counter value to prevent blocking saves
        # This should only happen if the document is corrupted
        return result["counter"]


def save_version_snapshot(
    refcode: str,
    action: VersionAction | None = None,
    permission_filter: dict | None = None,
) -> tuple[dict, int]:
    """Save the current state of an item as a version snapshot.

    IMPORTANT: Must be called from a Flask route handler (requires flask-login context).

    Helper function for creating version snapshots with proper audit trail.

    Args:
        refcode: The refcode of the item to save a version for
        action: The reason for saving this version (VersionAction enum): if None,
                it will be set to VersionAction.AGENT_SAVE if the user agent matches a known agent,
                or VersionAction.MANUAL_SAVE otherwise.
        permission_filter: Optional MongoDB filter to apply for permission checking.
            If None, no permission check is performed.

    Returns:
        Tuple of (response_dict, status_code)
    """
    from pydatalab import __version__
    from pydatalab.blocks.store import is_block_reference, snapshot_block_version
    from pydatalab.config import CONFIG

    if len(refcode.split(":")) != 2:
        refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

    # Build query with optional permission filter
    query = {"refcode": refcode}
    if permission_filter:
        query.update(permission_filter)

    item = flask_mongo.db.items.find_one(query)
    if not item:
        raise NotFound(f"Item {refcode} not found.")

    # Extract user information for hybrid storage approach
    user_id = None
    if current_user.is_authenticated:
        user_id = current_user.person.immutable_id

    software_version = __version__

    # Only store user agent if it matches a known agent
    _user_agent = request.headers.get("User-Agent", "unknown")
    user_agent = None
    for known_agent in KNOWN_USER_AGENTS:
        if _user_agent.startswith(known_agent):
            user_agent = _user_agent
            break
    if user_agent is not None and action is None:
        action = VersionAction.AGENT_SAVE

    action = VersionAction.MANUAL_SAVE if action is None else action

    # Cut `block_versions` entries for any *referenced* blocks whose payload has
    # changed since their last committed version, and pin each referenced
    # `blocks_obj` value to its now-current version number in this snapshot.
    # Embedded blocks are captured verbatim in the item snapshot.
    # This must happen before the de-duplication guard below so that a
    # block content change is seen as an item change.
    for block_id, blocks_obj_value in list((item.get("blocks_obj") or {}).items()):
        if not is_block_reference(blocks_obj_value):
            continue
        block_version = snapshot_block_version(
            blocks_obj_value["immutable_id"], action=action, user_id=user_id
        )
        if block_version is None:
            # There is no live block document and no committed history for
            # this reference (e.g. a dangling reference left by a crash), so
            # there is no content anywhere to snapshot: record the block as
            # absent rather than storing an unresolvable reference. Only this
            # in-memory snapshot is altered — the live item is not modified.
            LOGGER.warning(
                "Dropping dangling block reference %r (%s) from version snapshot of %s",
                block_id,
                blocks_obj_value["immutable_id"],
                refcode,
            )
            del item["blocks_obj"][block_id]
            if isinstance(item.get("display_order"), list):
                item["display_order"] = [b for b in item["display_order"] if b != block_id]
            continue
        item["blocks_obj"][block_id] = {
            "immutable_id": blocks_obj_value["immutable_id"],
            "version": block_version,
        }

    # Skip creating a new version if content is identical to the last snapshot.
    # Excludes fields that change mechanically on every save and don't reflect real edits.
    last_version = flask_mongo.db.item_versions.find_one(
        item_versions_query(item), sort=[("version", -1)]
    )
    if last_version:
        current_data = {k: v for k, v in item.items() if k not in MECHANICAL_FIELDS}
        last_data = {k: v for k, v in last_version["data"].items() if k not in MECHANICAL_FIELDS}
        if current_data == last_data:
            LOGGER.debug(
                "No changes detected for %s, skipping version save: %s", refcode, current_data
            )
            return {"status": "success", "message": "No changes detected, version not saved."}, 200

    version_entry = {
        "refcode": refcode,
        "version": 1,
        "timestamp": datetime.datetime.now(tz=datetime.timezone.utc),
        "action": action,  # Audit trail: why this version was created
        "user_id": user_id,  # ObjectId for efficient querying
        "datalab_version": software_version,
        "data": item,  # Complete snapshot of the item at this version
        "user_agent": user_agent,  # "What" changed the item
    }

    # Validate with Pydantic before inserting
    try:
        validated_version = ItemVersion(**version_entry)
    except ValidationError as exc:
        LOGGER.error(
            "Version snapshot validation failed for item %s: %s",
            refcode,
            str(exc),
        )
        return (
            {
                "status": "error",
                "message": f"Version data validation failed: {str(exc)}",
                "output": str(exc),
            },
            400,
        )

    # Only now allocate the version number: the counter is persistent and monotonic, so
    # taking a number before validation burns it whenever validation fails, leaving a
    # permanent gap in the item's version history.
    next_version_number = get_next_version_number(refcode)

    # Insert validated data, but restore the original item dict into 'data' so that
    # None-valued fields are not stripped by model_dump(exclude_none=True) recursing into it.
    version_doc = validated_version.model_dump(exclude_none=True)
    version_doc["data"] = item
    version_doc["version"] = next_version_number

    flask_mongo.db.item_versions.insert_one(version_doc)

    return (
        {"status": "success", "message": "Version saved.", "version": next_version_number},
        200,
    )


def check_version_access(refcode: str, user_only: bool = False) -> tuple[bool, dict | None]:
    """Check if the current user has access to versions of an item.

    IMPORTANT: Must be called from a Flask route handler (requires permission context).

    Args:
        refcode: The refcode of the item
        user_only: If True, check for write access (user must be a creator).
                  If False, check for read access (public items included).

    Returns:
        Returns (True, item_dict) if user has access, (False, None) otherwise

    """
    from pydatalab.config import CONFIG
    from pydatalab.permissions import get_default_permissions

    if len(refcode.split(":")) != 2:
        refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

    query = {"refcode": refcode}
    query.update(get_default_permissions(user_only=user_only))

    item = flask_mongo.db.items.find_one(query, {"refcode": 1, "_id": 1})
    if not item:
        return False, None

    return True, item
