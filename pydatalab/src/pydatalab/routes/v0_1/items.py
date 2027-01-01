import copy
import datetime
import json
import re
import secrets
from hashlib import sha512
from typing import Literal, get_args, get_origin

from bson import ObjectId
from bson.errors import InvalidId
from deepdiff import DeepDiff
from flask import Blueprint, jsonify, redirect, request
from flask_login import current_user
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError
from werkzeug.exceptions import (
    BadRequest,
    Conflict,
    Forbidden,
    InternalServerError,
    NotFound,
    NotImplemented,
    Unauthorized,
)

from pydatalab.apps import BLOCK_TYPES, is_block_type_available
from pydatalab.blocks import store as block_store
from pydatalab.config import CONFIG
from pydatalab.feature_flags import FEATURE_FLAGS
from pydatalab.logger import LOGGER
from pydatalab.models import (
    BUILTIN_ITEM_TYPES,
    ITEM_MODELS,
    ItemVersion,
    custom_item_fields,
    flagged_summary_fields,
    get_base_item_model,
    is_item_type_available,
)
from pydatalab.models.items import Item
from pydatalab.models.relationships import RelationshipType
from pydatalab.models.utils import (
    NEW_BLOCK_ID_REGEX,
    Constituent,
    InlineSubstance,
    construct_location_hierarchy,
    generate_unique_refcode,
    validate_block_id,
)
from pydatalab.models.versions import (
    CompareVersionsQuery,
    RestoreVersionRequest,
    VersionAction,
)
from pydatalab.mongo import (
    build_search_pipeline,
    creators_lookup,
    files_lookup,
    flask_mongo,
    get_items_fts_fields,
    groups_lookup,
    resolve_tags_for_docs,
)
from pydatalab.permissions import (
    INVENTORY_TYPES,
    AccessToken,
    access_token_or_active_users,
    active_users_or_get_only,
    can_assign_groups,
    check_access_token,
    check_creators_exist,
    find_collections_without_editors,
    get_default_permissions,
)
from pydatalab.tags import (
    authorize_added_tags,
    strip_tag_display_fields,
    tag_immutable_ids,
)
from pydatalab.versioning import (
    apply_protected_fields,
    check_version_access,
    get_next_version_number,
    item_versions_query,
    save_version_snapshot,
)

ITEMS = Blueprint("items", __name__)

# Legacy items predate `last_modified` being set on creation, so fall back to the
# creation time embedded in their ObjectId.
LAST_MODIFIED_PROJECTION = {"$ifNull": ["$last_modified", {"$toDate": "$_id"}]}


@ITEMS.before_request
@active_users_or_get_only
def _(): ...


@ITEMS.route("/items/", methods=["GET"])
def get_items(
    item_types: list[str] | None = None,
    filter: str | None = None,
    sort: tuple[str, int] | None = None,
    permissions: Literal["mine", "shared_with_me", "shared_with_my_groups", "all"] = "mine",
    page_cursor: str | None = None,
):
    # parse arguments
    # handle permissions
    # get types (cached)
    # get summary fields (cached)
    # parse filter
    # handle sorting
    # get items (paginated)
    # resolve references to other entries (blocks, collections, + others)
    raise NotImplemented(  # noqa: F901
        "get_items endpoint is not yet implemented."
    )


def _get_summary(
    types: list[str] | None = None,
    match: dict | None = None,
    project: dict | None = None,
    inherit_from_collections: bool = True,
    include_blocks: bool = True,
    include_collections: bool = True,
) -> list[dict]:
    """Return summaries of the item entries that match some criteria.

    The projected fields are those flagged with `datalab_include_field_in_summary`
    in the models of the requested item types, alongside some fields that are
    common to all summaries (type, creators, groups, last modification time) and,
    optionally, collection and block previews.

    Parameters:
        types: The item types to summarise; defaults to all registered item types.
        match: A MongoDB aggregation match query to filter the results.
        project: A MongoDB aggregation project query to filter the results, relative
            to the default included below.
        inherit_from_collections: Whether items should inherit read access from the
            collections they are members of.
        include_blocks: Whether to include block previews and block/file counts.
        include_collections: Whether to include the collections each item is in.

    """
    match = dict(match) if match else {}
    match.update(
        get_default_permissions(user_only=False, inherit_from_collections=inherit_from_collections)
    )
    if types is not None:
        match["type"] = {"$in": types}

    _project: dict = {
        "_id": 0,
        "type": 1,
        "last_modified": LAST_MODIFIED_PROJECTION,
        "creators": {
            "display_name": 1,
            "gravatar_hash": 1,
        },
        "groups": {
            "display_name": 1,
            "group_id": 1,
        },
    }
    pipeline: list[dict] = [
        {"$match": match},
        {"$lookup": creators_lookup()},
        {"$lookup": groups_lookup()},
    ]

    if include_collections:
        _project["collections"] = {"collection_id": 1, "title": 1}
        pipeline.append({"$lookup": collections_lookup()})

    if include_blocks:
        _project["blocks"] = block_store.blocks_preview_projection()
        _project["nblocks"] = {"$size": "$display_order"}
        _project["nfiles"] = {"$size": "$file_ObjectIds"}
        pipeline.extend(block_store.blocks_preview_stages())

    for field in flagged_summary_fields(types if types is not None else ITEM_MODELS):
        _project.setdefault(field, 1)

    # Cannot mix 0 and 1 keys in MongoDB project so must loop and check
    if project:
        for key in project:
            if project[key] == 0:
                _project.pop(key, None)
            else:
                _project[key] = 1

    pipeline.extend([{"$project": _project}, {"$sort": {"date": -1}}])

    return list(flask_mongo.db.items.aggregate(pipeline))


@ITEMS.route("/equipment/", methods=["GET"])
def get_equipment_summary():
    items = _get_summary(
        ["equipment"],
        inherit_from_collections=False,
        include_blocks=False,
        include_collections=False,
    )
    return jsonify({"status": "success", "items": items})


@ITEMS.route("/starting-materials/", methods=["GET"])
def get_starting_materials():
    items = _get_summary(["starting_materials"], inherit_from_collections=False)
    return jsonify({"status": "success", "items": items})


get_starting_materials.methods = ("GET",)  # type: ignore


def get_items_summary(match: dict | None = None, project: dict | None = None) -> list[dict]:
    """Return a summary of item entries of any type that match some criteria.

    Parameters:
        match: A MongoDB aggregation match query to filter the results.
        project: A MongoDB aggregation project query to filter the results, relative
            to the default included below.

    """
    return _get_summary(match=match, project=project)


def get_samples_summary(match: dict | None = None, project: dict | None = None) -> list[dict]:
    """Return a summary of samples/cells entries that match some criteria.

    Parameters:
        match: A MongoDB aggregation match query to filter the results.
        project: A MongoDB aggregation project query to filter the results, relative
            to the default included below.

    """
    # Custom/plugin item types are surfaced in the samples listing for now (a
    # `base_type`-aware split into samples/equipment/inventory can refine this later).
    custom_item_types = [t for t in ITEM_MODELS if t not in BUILTIN_ITEM_TYPES]

    project = dict(project) if project else {}
    if FEATURE_FLAGS.tags:
        project.setdefault("tags", 1)

    samples = _get_summary(
        ["samples", "cells", *custom_item_types],
        match=match,
        project=project,
        inherit_from_collections=False,
    )
    if FEATURE_FLAGS.tags:
        resolve_tags_for_docs(samples)

    return samples


def _lookup_item_reference(ref: dict, stored: dict, read_permissions: dict) -> dict | None:
    """Look up the item matching `ref` (a refcode or item_id query) and project the
    fields to inline in a reference to it, or return `None` if it does not exist."""
    deref = flask_mongo.db.items.find_one(
        {**ref, **read_permissions},
        projection={
            "name": 1,
            "item_id": 1,
            "refcode": 1,
            "chemform": 1,
            "type": 1,
            "_id": 0,
        },
    )
    if not deref:
        # If the source item exists but is inaccessible, only refresh its identifiers
        # and keep the rest of the originally stored data (e.g., name, chemform)
        identifiers = flask_mongo.db.items.find_one(
            ref, projection={"item_id": 1, "refcode": 1, "type": 1, "_id": 0}
        )
        if identifiers:
            deref = {**stored, **identifiers}
    return deref


def _lookup_nested_item_references(value, read_permissions: dict):
    """Return a copy of `value` with every item reference found at any depth (a dict
    with an item `type` and a `refcode` or `item_id`) resolved by `_lookup_item_reference`."""
    if isinstance(value, list):
        return [_lookup_nested_item_references(v, read_permissions) for v in value]
    if not isinstance(value, dict):
        return value
    if value.get("type") in ITEM_MODELS and (value.get("refcode") or value.get("item_id")):
        ref = (
            {"refcode": value["refcode"]} if value.get("refcode") else {"item_id": value["item_id"]}
        )
        deref = _lookup_item_reference(ref, value, read_permissions)
        return {**value, **deref} if deref else value
    return {k: _lookup_nested_item_references(v, read_permissions) for k, v in value.items()}


def entry_reference_lookup(item_doc: dict) -> dict:
    """Looks up any field that contains an entry reference and resolves it to the item data."""

    from pydatalab.models.utils import Constituent

    # TODO (v0.8): We hard-code this for now but should extract this from pydantic v2 schemas instead
    # Each field contains a reference like {"item": {"item_id": ..., "refcode": ..., "type": ...}},
    # or simply an inlined {"item": {"name": ..., "chemform": ...}} object without reference fields.

    # This function needs match refcode or item ID if present, and pull in the relevant item from another entry,
    # projecting the most relevant fields, e.g., name, item_id to display to the user.
    reference_fields = {
        "samples": ["synthesis_constituents"],
        "cells": ["positive_electrode", "negative_electrode", "electrolyte"],
        "starting_materials": ["synthesis_constituents"],
    }

    # Custom types also look up the reference fields of their built-in base, plus any
    # reference found in the fields they add.
    item_type = item_doc.get("type") or ""
    base_type = get_base_item_model(item_type)[0] or item_type
    custom_fields = custom_item_fields(item_type)
    if base_type not in reference_fields and not custom_fields:
        return item_doc

    # Otherwise, we need to loop do the relevant lookup
    dereferenced_fields: dict[str, list] = {}
    read_permissions = get_default_permissions(user_only=False)
    for field in reference_fields.get(base_type, []):
        preferred_refs: list[dict | None] = []
        dereferenced_fields[field] = []

        for subitem in item_doc.get(field, []):
            try:
                constituent = Constituent(**copy.deepcopy(subitem))
            except ValidationError as exc:
                # Enrichment is opportunistic — if a stored subitem can't be parsed,
                # skip the lookup and leave it untouched so the caller can still see
                # and repair it.
                LOGGER.warning(
                    "Skipping entry reference lookup for unparseable subitem in %s: %s",
                    field,
                    exc,
                )
                preferred_refs.append(None)
                continue
            if isinstance(constituent.item, InlineSubstance):
                # If no refcode or item_id, this is an inlined item, so no lookup needed
                preferred_refs.append(None)
            elif constituent.item.refcode:
                preferred_refs.append({"refcode": constituent.item.refcode})
            elif constituent.item.item_id:
                preferred_refs.append({"item_id": constituent.item.item_id})

        for ind, ref in enumerate(preferred_refs):
            deref = None
            if ref:
                deref = _lookup_item_reference(
                    ref, item_doc[field][ind].get("item", {}), read_permissions
                )

            # If the source item has been deleted or is inlined, use the original subitem data
            if not deref:
                dereferenced_fields[field].append(item_doc[field][ind])
                continue

            dereferenced_fields[field].append(
                {
                    **item_doc[field][ind],
                    "item": deref,
                }
            )

    for field in custom_fields:
        if field in item_doc:
            dereferenced_fields[field] = _lookup_nested_item_references(
                item_doc[field], read_permissions
            )

    item_doc.update(dereferenced_fields)

    return item_doc


def collections_lookup() -> dict:
    """Looks inside the relationships of the item, searches for IDs in the collections
    table and then projects only the collection ID and name for the response.

    """

    return {
        "from": "collections",
        "let": {"collection_ids": "$relationships.immutable_id"},
        "pipeline": [
            {
                "$match": {
                    "$expr": {
                        "$in": ["$_id", {"$ifNull": ["$$collection_ids", []]}],
                    },
                    "type": "collections",
                    **get_default_permissions(user_only=False),
                }
            },
            {"$project": {"_id": 1, "collection_id": 1}},
        ],
        "as": "collections",
    }


def _collection_identity_query(collection: dict) -> dict | None:
    """Build a query that identifies a collection by its ID only.

    Collection references sent by the client may carry other fields (e.g., `title`
    or a defaulted `relationships`) that do not necessarily match the stored
    document, so these must not be used as query filters.

    """
    if collection.get("immutable_id"):
        return {"_id": ObjectId(collection["immutable_id"])}
    if collection.get("collection_id"):
        return {"collection_id": collection["collection_id"]}
    return None


def _check_collections(sample_dict: dict) -> list[dict[str, str]]:
    """Loop through the provided collection metadata for the sample and
    return the list of references to store (i.e., just the `immutable_id`
    of the collection).

    Raises:
        ValueError: if any of the linked collections cannot be found in
        the database.

    Returns:
        A list of dictionaries with singular key `immutable_id` returning
        the database ID of the collection.

    """
    if sample_dict.get("collections", []):
        for ind, c in enumerate(sample_dict.get("collections", [])):
            query = _collection_identity_query(c)
            if query is None:
                raise ValueError(f"Collection reference must have an ID: {c}")
            result = flask_mongo.db.collections.find_one({**query, **get_default_permissions()})
            if not result:
                raise ValueError(f"No collection found matching request: {c}")
            sample_dict["collections"][ind] = {"immutable_id": result["_id"]}

    return sample_dict.get("collections", []) or []


def _scrub_collections_for_save(sample_dict: dict) -> list[dict[str, str]]:
    """Scrub collection data to only include collections the user has access to.

    This allows users to save items that are part of private collections they don't control.
    Collections the user doesn't have access to are silently ignored.

    Returns:
        A list of dictionaries with singular key `immutable_id` for accessible collections only.
    """
    accessible_collections = []

    if sample_dict.get("collections", []):
        for c in sample_dict.get("collections", []):
            query = _collection_identity_query(c)
            if query is None:
                continue

            result = flask_mongo.db.collections.find_one({**query, **get_default_permissions()})

            if result:
                accessible_collections.append({"immutable_id": result["_id"]})

    return accessible_collections


@ITEMS.route("/samples/", methods=["GET"])
def get_samples():
    return jsonify({"status": "success", "samples": list(get_samples_summary())})


@ITEMS.route("/search-items/", methods=["GET"])
def search_items():
    """Perform free text search on items and return the top results.
    GET parameters:
        query: String with the search terms.
        nresults: Maximum number of  (default 100)
        types: If None, search all types of items. Otherwise, a list of strings
               giving the types to consider. (e.g. ["samples","starting_materials"])

    Returns:
        response list of dictionaries containing the matching items in order of
        descending match score.

    """
    query = request.args.get("query", type=str)
    nresults = request.args.get("nresults", default=100, type=int)
    types = request.args.get("types", default=None)
    if isinstance(types, str):
        types = types.split(",")

    if not query:
        raise BadRequest("No query provided.")

    permissions = get_default_permissions(user_only=False)
    pipeline = build_search_pipeline(query, get_items_fts_fields(), permissions)

    if types is not None:
        if pipeline and "$match" in pipeline[0]:
            if "$and" in pipeline[0]["$match"]:
                pipeline[0]["$match"]["$and"].append({"type": {"$in": types}})
            else:
                pipeline[0]["$match"] = {"$and": [pipeline[0]["$match"], {"type": {"$in": types}}]}
        else:
            pipeline.insert(0, {"$match": {"type": {"$in": types}}})

    pipeline.append({"$limit": nresults})
    pipeline.append(
        {
            "$project": {
                "_id": 0,
                "type": 1,
                "item_id": 1,
                "name": 1,
                "chemform": 1,
                "refcode": 1,
                "status": 1,
                "location": 1,
                "date": 1,
            }
        }
    )

    cursor = flask_mongo.db.items.aggregate(pipeline)
    return jsonify({"status": "success", "items": list(cursor)}), 200


def _copyable_constituent_fields(item_type: str) -> tuple[str, ...]:
    """Return the names of the fields of the item model that are lists of `Constituent`s
    (or subclasses thereof, e.g., `CellComponent`).

    """
    fields: tuple[str, ...] = ()
    for name, info in ITEM_MODELS[item_type].model_fields.items():
        args = get_args(info.annotation)
        if (
            get_origin(info.annotation) is list
            and args
            and isinstance(args[0], type)
            and issubclass(args[0], Constituent)
        ):
            fields += (name,)
    return fields


def _copy_sample_from_id(sample_dict: dict, copy_from_item_id: str) -> dict:
    copied_doc = flask_mongo.db.items.find_one(
        {"item_id": copy_from_item_id, **get_default_permissions(user_only=False)}
    )

    LOGGER.debug("Copying from pre-existing item %s with data:\n%s", copy_from_item_id, copied_doc)
    if not copied_doc:
        raise NotFound(
            f"Request to copy item with id {copy_from_item_id} failed because item could not be found."
        )

    # the provided item_id, name, and date take precedence over the copied parameters, if provided
    try:
        copied_doc["item_id"] = sample_dict["item_id"]
    except KeyError:
        raise BadRequest(
            f"Request to copy item with id {copy_from_item_id} to new item failed because the target new item_id was not provided."
        )

    copied_doc["name"] = sample_dict.get("name")
    copied_doc["date"] = sample_dict.get("date")

    copied_doc.pop("blocks_obj", None)
    copied_doc.pop("display_order", None)
    copied_doc.pop("blocks", None)
    copied_doc.pop("file_ObjectIds", None)

    requested_type = sample_dict.get("type")
    if requested_type and requested_type != copied_doc["type"]:
        raise BadRequest(
            f"Request to copy item with id {copy_from_item_id} of type {copied_doc['type']!r} "
            f"into a new item of different type {requested_type!r} is not supported."
        )

    # any provided constituents will be added to the relevant constituent tables in
    # addition to the constituents copied from the copy_from_item_id, avoiding duplicates
    # (matched by either item_id or refcode).
    for component in _copyable_constituent_fields(copied_doc["type"]):
        if not isinstance(copied_doc.get(component), list):
            continue
        existing_constituent_ids = {
            identifier
            for constituent in copied_doc[component]
            for identifier in (
                constituent["item"].get("item_id"),
                constituent["item"].get("refcode"),
            )
            if identifier
        }
        copied_doc[component] += [
            constituent
            for constituent in sample_dict.get(component, [])
            if not {constituent["item"].get("item_id"), constituent["item"].get("refcode")}
            & existing_constituent_ids
        ]

    original_collections = sample_dict.get("collections", [])
    sample_dict = copied_doc

    if original_collections:
        sample_dict["collections"] = original_collections

    return sample_dict


def _check_incoming_block_types(
    blocks_obj: dict,
    item_type: str,
    stored_payloads: dict | None = None,
) -> None:
    """Validate the block types of an incoming `blocks_obj` against the stored blocks
    and the deployment's block availability settings.

    - Every block ID (both the `blocks_obj` key and the block's own `block_id`, which
      must agree) must match `BLOCK_ID_REGEX`, and those of new blocks must also match
      `NEW_BLOCK_ID_REGEX` (400 otherwise).
    - Every block must be a dict with a string `blocktype` (400 otherwise).
    - Existing blocks (those in `stored_payloads`) may not change their `blocktype` (400).
    - Existing blocks otherwise remain editable if their type becomes unavailable.
    - New blocks of an installed type must be allowed globally and for the item type (403).
    - New blocks of an uninstalled type are only let through, to be stored as `notsupported`
      blocks, when neither `BLOCK_TYPE_ALLOW_LIST` nor `ITEM_TYPE_ALLOW_LIST` is set (403
      otherwise).

    """
    if not isinstance(blocks_obj, dict):
        raise BadRequest("`blocks_obj` must be a mapping of block IDs to block data.")

    stored_payloads = stored_payloads or {}
    for block_id, block_data in blocks_obj.items():
        try:
            validate_block_id(block_id)
        except ValueError as exc:
            raise BadRequest(str(exc)) from exc
        if not isinstance(block_data, dict) or not isinstance(block_data.get("blocktype"), str):
            raise BadRequest(f"Block {block_id!r} must be an object with a string 'blocktype'.")
        if block_data.get("block_id", block_id) != block_id:
            raise BadRequest(
                f"Block ID {block_data.get('block_id')!r} does not match its key {block_id!r}."
            )

        block_type = block_data["blocktype"]
        stored_block = stored_payloads.get(block_id)
        if stored_block is not None:
            stored_type = stored_block.get("blocktype")
            if stored_type is not None and stored_type != block_type:
                raise BadRequest(
                    f"Cannot change the type of existing block {block_id!r} "
                    f"from {stored_type!r} to {block_type!r}."
                )
            continue

        if not re.fullmatch(NEW_BLOCK_ID_REGEX, block_id):
            raise BadRequest(
                f"Invalid ID {block_id!r} for new block: must match {NEW_BLOCK_ID_REGEX!r}."
            )

        if block_type not in BLOCK_TYPES:
            if CONFIG.BLOCK_TYPE_ALLOW_LIST is not None or CONFIG.ITEM_TYPE_ALLOW_LIST is not None:
                raise Forbidden(
                    f"Block type {block_type!r} is not installed and cannot be added "
                    "while block or item type allow lists are configured."
                )
            continue

        if not is_block_type_available(block_type, item_type):
            raise Forbidden(
                f"Block type {block_type!r} is not available in this deployment "
                f"for item type {item_type!r}."
            )


def _create_sample(
    sample_dict: dict,
    copy_from_item_id: str | None = None,
    generate_id_automatically: bool = False,
) -> tuple[dict, int]:
    sample_dict["item_id"] = sample_dict.get("item_id")

    if generate_id_automatically and sample_dict["item_id"]:
        raise BadRequest(
            f"Request to create item with {generate_id_automatically=} is incompatible with the provided item data, which has an item_id included (id: {sample_dict['item_id']})"
        )

    if copy_from_item_id:
        sample_dict = _copy_sample_from_id(sample_dict, copy_from_item_id)

    try:
        # If passed collection data, dereference it and check if the collection exists
        sample_dict["collections"] = _check_collections(sample_dict)
    except ValueError as exc:
        raise NotFound(
            f"Unable to create new item {sample_dict['item_id']!r} inside non-existent collection(s) {exc}"
        ) from exc

    sample_dict.pop("refcode", None)  # Refcodes cannot be set manually
    # Check type
    type_ = sample_dict["type"]
    if type_ not in ITEM_MODELS:
        raise BadRequest(f"Invalid type {type_!r}, must be one of {ITEM_MODELS.keys()}")
    if not is_item_type_available(type_):
        raise Forbidden(f"Item type {type_!r} is not available in this deployment.")

    model = ITEM_MODELS[type_]

    new_sample = sample_dict.copy()
    _check_incoming_block_types(new_sample.get("blocks_obj") or {}, type_)

    # Strip several keys that we do not want to be stored here
    for field in ("blocks_obj", "display_order", "blocks", "file_ObjectIds", "files"):
        new_sample.pop(field, None)

    if type_ in INVENTORY_TYPES:
        # starting_materials and equipment are open to all in the deployment (or to the
        # groups they are restricted to, set below), so no creators are assigned
        new_sample["creator_ids"] = []
        new_sample["creators"] = []

    else:
        new_sample["creator_ids"] = [current_user.person.immutable_id]
        new_sample["creators"] = [
            {
                "display_name": current_user.person.display_name,
                "gravatar_hash": current_user.person.gravatar_hash,
            }
        ]

    # Check for initialised sharing options, e.g., groups and other creators
    if sample_dict.get("creators"):
        additional_creator_ids = [ObjectId(c["immutable_id"]) for c in sample_dict["creators"]]
        check_creators_exist(additional_creator_ids)
        new_sample["creator_ids"].extend(additional_creator_ids)

    if sample_dict.get("groups"):
        new_sample["group_ids"] = []
        for g in sample_dict["groups"]:
            new_sample["group_ids"].append(ObjectId(g["immutable_id"]))

    if (
        type_ in INVENTORY_TYPES
        and CONFIG.UNGROUPED_INVENTORY == "error"
        and not new_sample.get("group_ids")
    ):
        raise BadRequest(
            f"Items of type {type_!r} must be assigned to at least one group in this deployment."
        )

    if type_ in INVENTORY_TYPES and not can_assign_groups(new_sample.get("group_ids", [])):
        raise Forbidden(
            f"Items of type {type_!r} can only be assigned to groups you are a member of."
        )

    # Generate a unique refcode for the sample
    new_sample["refcode"] = generate_unique_refcode()
    if generate_id_automatically:
        new_sample["item_id"] = new_sample["refcode"].split(":")[1]

    # Check to make sure that item_id isn't taken already
    if flask_mongo.db.items.find_one({"item_id": str(sample_dict["item_id"])}):
        raise Conflict(f"Chosen {sample_dict['item_id']=} already exists in database.")

    # Set creation timestamp to now if not provided
    new_sample["date"] = new_sample.get("date", datetime.datetime.now(tz=datetime.timezone.utc))

    # Always stamp the real creation time; `date` may be backdated or copied
    new_sample["last_modified"] = datetime.datetime.now(tz=datetime.timezone.utc)

    # Try to deserialize the item data into the appropriate model
    try:
        # Check on relationship fields and prefill
        new_sample = entry_reference_lookup(new_sample)
        data_model: Item = model(**new_sample)

    except ValidationError as error:
        raise BadRequest(
            f"Unable to create new item with ID {new_sample['item_id']}: {new_sample} / {error}"
        )

    # Do not store the fields `collections` or `creators` in the database as these should be populated
    # via joins for a specific query.
    # TODO: encode this at the model level, via custom schema properties or hard-coded `.store()` methods
    # the `Entry` model.
    try:
        to_store = data_model.model_dump(exclude={"creators", "collections", "groups"})
        authorize_added_tags(to_store.get("tags"), set())
        strip_tag_display_fields(to_store)
        result = flask_mongo.db.items.insert_one(to_store)
    except DuplicateKeyError as error:
        raise Conflict(f"Duplicate key error: {str(error)}.")

    if not result.acknowledged:
        raise BadRequest(f"Failed to add new item {new_sample['item_id']!r} to database.")

    # Save initial version snapshot after successful item creation
    refcode = data_model.refcode
    if not isinstance(refcode, str):
        raise InternalServerError(f"Invalid refcode generated for new item: {refcode!r}")
    try:
        version_resp, version_status = save_version_snapshot(
            refcode,
            action=VersionAction.CREATED,  # type: ignore
        )
        if version_status != 200:
            LOGGER.error(
                "Failed to save initial version for item %s after creation: %s",
                data_model.item_id,
                version_resp,
            )
        elif "version" in version_resp:
            flask_mongo.db.items.update_one(
                {"item_id": data_model.item_id},
                {"$set": {"version": version_resp["version"]}},
            )
    except Exception as e:
        # Log but don't fail the request since item was already created successfully
        LOGGER.error(
            "Failed to save initial version for item %s after creation: %s",
            data_model.item_id,
            str(e),
        )

    data = {
        "status": "success",
        "item_id": data_model.item_id,
        "sample_list_entry": data_model.model_dump(),
    }

    return (data, 201)  # 201 Created


@ITEMS.route("/new-sample/", methods=["POST", "PUT"])
def create_sample():
    request_json = request.get_json()  # noqa: F821 pylint: disable=undefined-variable
    if "new_sample_data" in request_json:
        response, http_code = _create_sample(
            sample_dict=request_json["new_sample_data"],
            copy_from_item_id=request_json.get("copy_from_item_id"),
            generate_id_automatically=request_json.get("generate_id_automatically", False),
        )
    else:
        response, http_code = _create_sample(request_json)

    return jsonify(response), http_code


@ITEMS.route("/new-samples/", methods=["POST", "PUT"])
def create_samples():
    """attempt to create multiple samples at once.
    Because each may result in success or failure, 207 is returned along with a
    json field containing all the individual http_codes"""

    request_json = request.get_json()  # noqa: F821 pylint: disable=undefined-variable

    sample_jsons = request_json["new_sample_datas"]

    if len(sample_jsons) > CONFIG.MAX_BATCH_CREATE_SIZE:
        raise BadRequest(
            f"Batch size limit exceeded. Maximum allowed: {CONFIG.MAX_BATCH_CREATE_SIZE}, requested: {len(sample_jsons)}"
        )

    copy_from_item_ids = request_json.get("copy_from_item_ids")
    generate_ids_automatically = request_json.get("generate_ids_automatically")

    if copy_from_item_ids is None:
        copy_from_item_ids = [None] * len(sample_jsons)

    outputs = [
        _create_sample(
            sample_dict=sample_json,
            copy_from_item_id=copy_from_item_id,
            generate_id_automatically=generate_ids_automatically,
        )
        for sample_json, copy_from_item_id in zip(sample_jsons, copy_from_item_ids)
    ]
    responses, http_codes = zip(*outputs)

    statuses = [response["status"] for response in responses]
    nsuccess = statuses.count("success")
    nerror = statuses.count("error")

    return (
        jsonify(
            nsuccess=nsuccess,
            nerror=nerror,
            responses=responses,
            http_codes=http_codes,
        ),
        207,
    )  # 207: multi-status


def _process_item_permissions(
    refcode: str, request_json: dict, append_mode: bool = False
) -> tuple[dict, int]:
    creator_ids: list[ObjectId] = []
    group_ids: list[ObjectId] = []

    if len(refcode.split(":")) != 2:
        refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

    current_item = flask_mongo.db.items.find_one(
        {"refcode": refcode, **get_default_permissions(user_only=True)},
        {"_id": 1, "type": 1, "creator_ids": 1, "group_ids": 1, "relationships": 1},
    )

    if not current_item:
        raise NotFound(f"No valid item found with the given {refcode=}.")

    current_creator_ids = current_item.get("creator_ids", [])
    current_group_ids = current_item.get("group_ids", [])

    creators_requested = False
    groups_requested = False

    if "creators" in request_json and request_json["creators"] is not None:
        creators_requested = True
        new_creators = request_json["creators"]
        if not isinstance(new_creators, list):
            raise BadRequest("Invalid creators list provided in request.")

        creator_ids = [
            ObjectId(creator.get("immutable_id", None))
            for creator in request_json["creators"]
            if creator.get("immutable_id", None) is not None
        ]

    if "groups" in request_json and request_json["groups"] is not None:
        groups_requested = True
        new_groups = request_json["groups"]
        if not isinstance(new_groups, list):
            raise BadRequest("Invalid groups list provided in request.")

        group_ids = [
            ObjectId(group.get("immutable_id", None))
            for group in request_json["groups"]
            if group.get("immutable_id", None) is not None
        ]

    if not groups_requested and not creators_requested:
        raise BadRequest("No valid creator or group IDs found in the request.")

    # Creators can delete an item and keep access to it whichever groups it is restricted to, so
    # being able to edit an inventory item (as most users can) is not enough to change its creators
    if creators_requested and current_item.get("type") in INVENTORY_TYPES:
        requested_creator_ids = set(creator_ids)
        if append_mode:
            requested_creator_ids |= set(current_creator_ids)

        if requested_creator_ids == set(current_creator_ids):
            if not groups_requested:
                return {"status": "success", "message": "No changes needed"}, 200
            creators_requested = False

        elif not flask_mongo.db.items.find_one(
            {
                "_id": current_item["_id"],
                **get_default_permissions(user_only=True, deleting=True),
            },
            {"_id": 1},
        ):
            raise Forbidden(
                f"Only admins and existing creators can change the creators of items of type {current_item['type']!r}."
            )

    if (
        groups_requested
        and not group_ids
        and not append_mode
        and current_item.get("type") in INVENTORY_TYPES
        and CONFIG.UNGROUPED_INVENTORY == "error"
    ):
        raise BadRequest(
            f"Items of type {current_item['type']!r} must be assigned to at least one group in this deployment."
        )

    # Existing groups can be kept, but inventory items can only be newly assigned to groups the user is in
    if (
        groups_requested
        and current_item.get("type") in INVENTORY_TYPES
        and not can_assign_groups(list(set(group_ids) - set(current_group_ids)))
    ):
        raise Forbidden(
            f"Items of type {current_item['type']!r} can only be assigned to groups you are a member of."
        )

    # Validate all creator IDs are present in the database
    check_creators_exist(creator_ids, current_creator_ids)

    if group_ids:
        # Validate all group IDs are present in the database
        found_group_ids = [
            d for d in flask_mongo.db.groups.find({"_id": {"$in": group_ids}}, {"_id": 1})
        ]
        if len(found_group_ids) != len(group_ids):
            raise BadRequest("One or more group IDs not found in the database.")

    if append_mode:
        if creators_requested:
            creator_ids = list(set(current_creator_ids + creator_ids))
        if groups_requested:
            group_ids = list(set(current_group_ids + group_ids))

    # Whenever creators are requested, the requester and base owner are always kept, so an empty
    # (or ID-less) creators list cannot orphan an item and make it public. Items that already have
    # no creators (e.g., group-managed inventory) are left as they are.
    if creators_requested and (creator_ids or current_creator_ids):
        # Make sure a user cannot remove their own access to an item
        current_user_id = current_user.person.immutable_id
        try:
            creator_ids.remove(current_user_id)
        except ValueError:
            pass
        creator_ids.insert(0, current_user_id)

        # The first ID in the creator list takes precedence; always make sure this is included to avoid orphaned items
        if current_creator_ids:
            base_owner = current_creator_ids[0]
            try:
                creator_ids.remove(base_owner)
            except ValueError:
                pass
            creator_ids.insert(0, base_owner)

    no_changes = False
    if creators_requested and not groups_requested:
        if set(creator_ids) == set(current_creator_ids):
            no_changes = True
    elif groups_requested and not creators_requested:
        if set(group_ids) == set(current_group_ids):
            no_changes = True
    elif creators_requested and groups_requested:
        if set(creator_ids) == set(current_creator_ids) and set(group_ids) == set(
            current_group_ids
        ):
            no_changes = True

    if no_changes:
        return {"status": "success", "message": "No changes needed"}, 200

    LOGGER.warning(
        "Setting permissions for item %s to %s (creators) / %s (groups)",
        refcode,
        creator_ids,
        group_ids,
    )

    set_op = {}
    if creators_requested:
        set_op["creator_ids"] = creator_ids
    if groups_requested:
        set_op["group_ids"] = group_ids

    update: dict = {"$set": set_op}

    lost_collection_ids = find_collections_without_editors(
        current_item,
        creator_ids=creator_ids if creators_requested else current_creator_ids,
        group_ids=group_ids if groups_requested else current_group_ids,
    )
    if lost_collection_ids:
        LOGGER.info(
            "Removing item %s from collections %s, as their creators can no longer edit it",
            refcode,
            lost_collection_ids,
        )
        update["$pull"] = {
            "relationships": {"type": "collections", "immutable_id": {"$in": lost_collection_ids}}
        }

    LOGGER.debug("Updating item %s with: %s", refcode, update)

    result = flask_mongo.db.items.update_one(
        {"refcode": refcode, **get_default_permissions(user_only=True)}, update
    )

    if result.modified_count != 1:
        raise BadRequest(
            "Failed to update permissions: you cannot remove yourself or the base owner as a creator."
        )

    # Record the new ownership in the item's history as a version
    version_response, version_status = save_version_snapshot(
        refcode, action=VersionAction.PERMISSIONS_UPDATE
    )
    if version_status != 200:
        LOGGER.error(
            "Failed to save version for item %s after updating permissions: %s",
            refcode,
            version_response,
        )
    elif "version" in version_response:
        flask_mongo.db.items.update_one(
            {"refcode": refcode}, {"$set": {"version": version_response["version"]}}
        )

    return {"status": "success"}, 200


@ITEMS.route("/items/<refcode>/permissions", methods=["PATCH"])
def update_item_permissions(refcode: str):
    """Update the permissions of an item with the given refcode."""
    request_json = request.get_json()
    response, status_code = _process_item_permissions(refcode, request_json, append_mode=False)
    return jsonify(response), status_code


@ITEMS.route("/items/<refcode>/permissions", methods=["PUT"])
def append_item_permissions(refcode: str):
    """Append permissions to an item with the given refcode."""
    request_json = request.get_json()
    response, status_code = _process_item_permissions(refcode, request_json, append_mode=True)
    return jsonify(response), status_code


@ITEMS.route("/items/<refcode>/issue-access-token", methods=["POST"])
def issue_physical_token(refcode: str):
    """Issue a token that will give semi-permanent access to an
    item with this refcode. This should be used when generating
    physical labels to attach to a container.

    """

    if len(refcode.split(":")) != 2:
        refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

    current_item = flask_mongo.db.items.find_one(
        {"refcode": refcode, **get_default_permissions(user_only=True)},
        {"refcode": 1},
    )

    if not current_item:
        raise NotFound

    token = secrets.token_urlsafe(16)
    access_document = AccessToken(
        token=sha512(token.encode("utf-8")).hexdigest(),
        refcode=refcode,
        user=ObjectId(current_user.id),
        active=True,
        created_at=datetime.datetime.now(tz=datetime.timezone.utc),
        expires_at=None,
        version=1,
    )

    try:
        result = flask_mongo.db.api_keys.insert_one(access_document.model_dump())
    except Exception as e:
        LOGGER.error("Error inserting access token: %s", e)
        raise InternalServerError("Database error generating token for item.") from e

    if not result.inserted_id:
        raise InternalServerError("Unknown error generating token for item.")

    return jsonify({"status": "success", "token": token}), 201


@ITEMS.route("/delete-sample/", methods=["POST"])
def delete_sample():
    request_json = request.get_json()  # noqa: F821 pylint: disable=undefined-variable
    item_id = request_json["item_id"]

    item = flask_mongo.db.items.find_one(
        {"item_id": item_id, **get_default_permissions(user_only=True, deleting=True)},
        {"refcode": 1, "blocks_obj": 1},
    )

    if not item:
        raise NotFound(f"No valid item found with {item_id=} and current authorization.")

    result = flask_mongo.db.items.delete_one(
        {"item_id": item_id, **get_default_permissions(user_only=True, deleting=True)}
    )

    if result.deleted_count != 1:
        raise BadRequest(f"Failed to delete item with {item_id=}.")

    # Deleting an item removes the live documents of its referenced blocks, but
    # their `block_versions` history is retained.
    referenced_block_ids = [
        blocks_obj_value["immutable_id"]
        for blocks_obj_value in (item.get("blocks_obj") or {}).values()
        if block_store.is_block_reference(blocks_obj_value)
    ]
    if referenced_block_ids:
        flask_mongo.db.blocks.delete_many({"_id": {"$in": referenced_block_ids}})

    flask_mongo.db.api_keys.delete_many({"refcode": item["refcode"], "type": "access_token"})

    return jsonify({"status": "success"}), 200


@ITEMS.route("/items/<refcode>", methods=["GET"])
@access_token_or_active_users
def get_item_by_refcode(refcode: str, elevate_permissions: bool = False):
    return get_item_data(refcode=refcode, elevate_permissions=elevate_permissions)


@ITEMS.route("/get-item-data/<item_id>", methods=["GET"])
@active_users_or_get_only
def get_item_by_id(item_id: str):
    return get_item_data(item_id=item_id, elevate_permissions=False)


def get_item_data(
    item_id: str | None = None, refcode: str | None = None, elevate_permissions: bool = False
):
    """Generates a JSON response for the item with the given `item_id`,
    or `refcode` additionally resolving relationships to files and other items.
    """

    redirect_to_ui = bool(request.args.get("redirect-to-ui", default=False, type=json.loads))
    access_token = request.args.get("at")
    if refcode and redirect_to_ui and CONFIG.APP_URL:
        redirect_url = f"{CONFIG.APP_URL}/items/{refcode}"
        if access_token:
            redirect_url += f"?at={access_token}"
        return redirect(redirect_url, code=307)

    if item_id:
        match = {"item_id": item_id}
    elif refcode:
        if len(refcode.split(":")) != 2:
            refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"
        match = {"refcode": refcode}
    else:
        raise BadRequest("No item_id or refcode provided.")

    # retrieve the entry from the database:
    cursor = flask_mongo.db.items.aggregate(
        [
            {
                "$match": {
                    **match,
                    **get_default_permissions(
                        user_only=False, elevate_permissions=elevate_permissions
                    ),
                }
            },
            {"$lookup": creators_lookup()},
            {"$lookup": groups_lookup()},
            {"$lookup": collections_lookup()},
            {"$lookup": files_lookup()},
        ],
    )

    try:
        doc = list(cursor)[0]

    except IndexError:
        doc = None

    if not doc:
        raise NotFound

    # See LAST_MODIFIED_PROJECTION: same backfill, applied outside an aggregation
    if not doc.get("last_modified") and isinstance(doc.get("_id"), ObjectId):
        doc["last_modified"] = doc["_id"].generation_time

    # determine the item type and validate according to the appropriate schema
    try:
        ItemModel = ITEM_MODELS[doc["type"]]
    except KeyError:
        if "type" in doc:
            raise BadRequest(f"Item {item_id=} has invalid type: {doc['type']}")
        else:
            raise BadRequest(f"Item {item_id=} has no type field in document.")

    # Resolve any referenced blocks into full payloads so the response keeps
    # the legacy `blocks_obj` shape (the item read above was already permission-filtered).
    if doc.get("blocks_obj"):
        doc["blocks_obj"] = block_store.load_blocks_obj(doc)
        # A block's stored copy of its parent's ID is stale if the item's ID has
        # changed since the block was last saved; always serve the current one.
        for block_data in doc["blocks_obj"].values():
            if isinstance(block_data, dict):
                block_data["item_id"] = doc["item_id"]

    try:
        doc = entry_reference_lookup(doc)
        # Resolve tag references for display only (a read-time concern): inline
        # current tag names and drop references to deleted tags.
        resolve_tags_for_docs([doc])
        doc = ItemModel(**doc)
    except ValidationError as error:
        # The stored document doesn't validate against its declared schema.
        # This is a server-side data integrity problem, not a bad request,
        # so surface it as a 500 with a clear message rather than blaming the caller.
        LOGGER.error(
            "Stored item %s failed to validate against schema for type %s: %s",
            item_id,
            doc["type"],
            error,
        )
        raise InternalServerError(
            f"Item {item_id=} is stored in a state that does not validate "
            f"against the expected schema for its type {doc['type']}: {error}"
        )

    # find any documents with relationships that mention this document,
    # that the user also has permission to see
    legacy_item_id_match = {"item_id": doc.item_id, "refcode": None}
    relationships_query_results = flask_mongo.db.items.find(
        filter={
            "$and": [
                {
                    "$or": [
                        {"relationships.refcode": doc.refcode},
                        {"relationships.immutable_id": doc.immutable_id},
                        # Only trust `item_id` for legacy relationships without a refcode:
                        # a stored `item_id` may be stale, or now belong to another item.
                        {"relationships": {"$elemMatch": legacy_item_id_match}},
                    ]
                },
                get_default_permissions(user_only=False),
            ]
        },
        projection={
            "item_id": 1,
            "refcode": 1,
            "relationships": {
                "$elemMatch": {
                    "$or": [
                        {"refcode": doc.refcode},
                        {"immutable_id": doc.immutable_id},
                        legacy_item_id_match,
                    ],
                },
            },
        },
    )

    # loop over and collect all 'outer' relationships presented by other items
    incoming_relationships: dict[RelationshipType, set] = {}
    for d in relationships_query_results:
        for k in d["relationships"]:
            if k["relation"] not in incoming_relationships:
                incoming_relationships[k["relation"]] = set()
            incoming_relationships[k["relation"]].add(
                d["item_id"] or d["refcode"] or d["immutable_id"]
            )

    # loop over and aggregate all 'inner' relationships presented by this item
    inlined_relationships: dict[RelationshipType, set] = {}
    if doc.relationships is not None:
        # The `item_id` stored in a relationship is a copy that is stale if the
        # related item's ID has changed, so look up the current one by refcode.
        related_refcodes = [d.refcode for d in doc.relationships if d.refcode]
        current_item_ids: dict[str, str] = {}
        if related_refcodes:
            current_item_ids = {
                related["refcode"]: related["item_id"]
                for related in flask_mongo.db.items.find(
                    {
                        "refcode": {"$in": related_refcodes},
                        **get_default_permissions(user_only=False),
                    },
                    projection={"refcode": 1, "item_id": 1},
                )
            }
        inlined_relationships = {
            relation: {
                current_item_ids.get(d.refcode or "") or d.item_id or d.refcode or d.immutable_id
                for d in doc.relationships
                if d.relation == relation
            }
            for relation in RelationshipType
        }

    # reunite parents and children from both directions of the relationships field
    parents = incoming_relationships.get(RelationshipType.CHILD, set()).union(
        inlined_relationships.get(RelationshipType.PARENT, set())
    )
    children = incoming_relationships.get(RelationshipType.PARENT, set()).union(
        inlined_relationships.get(RelationshipType.CHILD, set())
    )

    # Must be exported to JSON first to apply the custom pydantic JSON encoders
    return_dict = doc.model_dump(mode="json", exclude_unset=True)

    if item_id is None:
        item_id = return_dict["item_id"]

    return jsonify(
        {
            "status": "success",
            "item_id": item_id,
            "item_data": return_dict,
            "child_items": sorted(children),
            "parent_items": sorted(parents),
        }
    )


@ITEMS.route("/items/<refcode>/versions/", methods=["GET"])
def list_versions(refcode):
    """List all saved versions for an item, with metadata.

    Requires read access to the item.
    """
    # Check if user has access to the item (read access)
    has_access, item = check_version_access(refcode, user_only=False)
    if not has_access or item is None:
        raise NotFound

    if len(refcode.split(":")) != 2:
        refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

    versions = list(
        flask_mongo.db.item_versions.aggregate(
            [
                {"$match": item_versions_query(item)},
                {
                    "$lookup": {
                        "from": "users",
                        "as": "creator",
                        "let": {"user_id": "$user_id"},
                        "pipeline": [
                            {"$match": {"$expr": {"$eq": ["$_id", "$$user_id"]}}},
                            {"$project": {"_id": 0, "display_name": 1, "gravatar_hash": 1}},
                        ],
                    }
                },
                # $lookup always yields an array; collapse the (0 or 1) match
                # to a single-valued creator, leaving it null when absent.
                {"$set": {"creator": {"$arrayElemAt": ["$creator", 0]}}},
                {
                    "$project": {
                        "_id": 1,
                        "timestamp": 1,
                        "creator": 1,
                        "datalab_version": 1,
                        "version": 1,
                        "action": 1,
                        "restored_from_version": 1,
                        "data.version": 1,
                        "user_agent": 1,
                    }
                },
                {"$sort": {"version": -1}},
            ]
        )
    )
    return jsonify({"status": "success", "versions": versions}), 200


@ITEMS.route("/items/<refcode>/versions/<version_id>/", methods=["GET"])
def get_version(refcode, version_id):
    """Get the full snapshot of an item at a specific version.

    Requires read access to the item.
    """
    # Check if user has access to the item (read access)
    has_access, item = check_version_access(refcode, user_only=False)
    if not has_access or item is None:
        raise NotFound

    if len(refcode.split(":")) != 2:
        refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

    try:
        version_object_id = ObjectId(version_id)
    except (InvalidId, TypeError):
        raise BadRequest(f"Invalid version_id: {version_id}")

    version = list(
        flask_mongo.db.item_versions.aggregate(
            [
                {"$match": {"_id": version_object_id, **item_versions_query(item)}},
                # Lookup from user_id from users collection and fill in creator info
                {
                    "$lookup": {
                        "from": "users",
                        "as": "creator",
                        "let": {"user_id": "$user_id"},
                        "pipeline": [
                            {"$match": {"$expr": {"$eq": ["$_id", "$$user_id"]}}},
                            {"$project": {"_id": 0, "display_name": 1, "gravatar_hash": 1}},
                        ],
                    }
                },
                {"$set": {"creator": {"$arrayElemAt": ["$creator", 0]}}},
            ]
        )
    )

    if len(version) >= 1:
        version = version[0]

    if not version:
        raise NotFound

    # Resolve any version-pinned block references in the snapshot into full
    # payloads so the response keeps the pre-separation `blocks_obj` shape
    # (access was already checked against the parent item).
    if version.get("data", {}).get("blocks_obj"):
        version["data"]["blocks_obj"] = block_store.resolve_snapshot_blocks_obj(version["data"])

    return jsonify({"status": "success", "version": version}), 200


@ITEMS.route("/items/<refcode>/compare-versions/", methods=["GET"])
def compare_versions(refcode):
    """Compare two versions of an item and return their differences, including version numbers.

    Requires read access to the item.
    """
    # Check if user has access to the item (read access)
    has_access, item = check_version_access(refcode, user_only=False)
    if not has_access or item is None:
        raise NotFound

    if len(refcode.split(":")) != 2:
        refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

    # Validate query parameters using Pydantic model
    try:
        query_params = CompareVersionsQuery(
            v1=request.args.get("v1", ""), v2=request.args.get("v2", "")
        )
    except ValidationError as exc:
        raise BadRequest(f"Invalid query parameters: {exc}")

    v1 = flask_mongo.db.item_versions.find_one(
        {"_id": query_params.v1, **item_versions_query(item)}
    )
    v2 = flask_mongo.db.item_versions.find_one(
        {"_id": query_params.v2, **item_versions_query(item)}
    )
    if not v1 or not v2:
        raise NotFound("One or both versions not found")

    # Resolve any block references so the diff shows block content changes.
    for v in (v1, v2):
        if v.get("data", {}).get("blocks_obj"):
            v["data"]["blocks_obj"] = block_store.resolve_snapshot_blocks_obj(v["data"])

    # Use DeepDiff for proper nested structure comparison
    # This handles nested dicts, lists, type changes, and provides detailed change information
    deep_diff = DeepDiff(
        v1["data"],
        v2["data"],
        ignore_order=False,  # Preserve list order in comparisons
        verbose_level=2,  # Include detailed change information
    )

    # Convert DeepDiff result to a JSON-serializable dict
    diff = json.loads(deep_diff.to_json()) if deep_diff else {}

    return jsonify(
        {
            "status": "success",
            "diff": diff,
            "v1_version": v1.get("version"),
            "v2_version": v2.get("version"),
            "v1_timestamp": v1.get("timestamp"),
            "v2_timestamp": v2.get("timestamp"),
        }
    ), 200


@ITEMS.route("/items/<refcode>/restore-version/", methods=["POST"])
def restore_version(refcode):
    """Restore an item to a previous version.

    Protected fields that cannot be restored (to maintain data integrity):
    - refcode: Immutable identifier
    - _id: Database primary key
    - immutable_id: Database ObjectId reference
    - creator_ids and group_ids: Ownership/permissions information
    - file_ObjectIds: File attachments managed separately
    - version: Always increments forward to prevent collisions

    Collection membership is also kept as it is now, as it gives access to the item.
    """
    if len(refcode.split(":")) != 2:
        refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

    # Validate request body using Pydantic model
    try:
        restore_request = RestoreVersionRequest(**request.get_json())
    except ValidationError as exc:
        raise BadRequest(f"Invalid request body: {exc}")

    try:
        version_object_id = ObjectId(restore_request.version_id)
    except (InvalidId, TypeError):
        raise BadRequest(f"Invalid version_id: {restore_request.version_id}")

    # Check permissions - user must have write access
    current_item = flask_mongo.db.items.find_one(
        {"refcode": refcode, **get_default_permissions(user_only=True)}
    )
    if not current_item:
        raise NotFound

    version = flask_mongo.db.item_versions.find_one(
        {"_id": version_object_id, **item_versions_query(current_item)}
    )
    if not version:
        raise NotFound

    restored_data = version["data"].copy()

    # Protect critical fields from being overwritten during restore
    restored_data = apply_protected_fields(restored_data, current_item)

    # Ensure type consistency
    if restored_data.get("type") != current_item.get("type"):
        raise BadRequest(
            f"Cannot restore version with different type. Current: {current_item.get('type')}, Version: {restored_data.get('type')}"
        )

    # Atomically get the next version number (used for both version in item_versions and item.version)
    next_version_number = get_next_version_number(refcode)

    # Update metadata to reflect the restore action
    restored_data["version"] = next_version_number
    restored_data["last_modified"] = datetime.datetime.now(tz=datetime.timezone.utc)

    # Older snapshots may lack the refcodes of their constituents, and the `item_id`s they
    # hold may be out of date
    restored_data = entry_reference_lookup(restored_data)

    # Validate restored data against the item model
    item_type = current_item["type"]
    if item_type not in ITEM_MODELS:
        raise BadRequest(f"Invalid item type: {item_type}")

    try:
        # Validate using the appropriate model. Version-pinned block references
        # do not validate as block payloads, so validate a *resolved* copy while
        # keeping each blocks_obj value's original form for the writes below.
        validation_data = {
            **restored_data,
            "blocks_obj": block_store.resolve_snapshot_blocks_obj(restored_data),
        }
        validated_item = ITEM_MODELS[item_type](**validation_data)
    except ValidationError as exc:
        raise BadRequest(
            f"Restored data failed validation against schema for type {item_type}: {exc}"
        )

    # Store the relationships derived by the model (e.g., the parents of the items
    # referenced by synthesis constituents or custom fields), which an older snapshot may
    # lack. Collection relationships are always those of the current item, as collections
    # share the items inside them.
    if "relationships" in restored_data:
        restored_data["relationships"] = [
            rel
            for rel in validated_item.model_dump(include={"relationships"}, exclude_unset=True).get(
                "relationships", []
            )
            if rel.get("type") != "collections"
        ] + [
            rel
            for rel in current_item.get("relationships") or []
            if rel.get("type") == "collections"
        ]

    # Extract user information for hybrid storage approach
    user_id = None
    if current_user.is_authenticated:
        user_id = current_user.person.immutable_id

    # Apply each snapshotted blocks_obj value in its own form: embedded payloads
    # are written back inline as before, while the references get
    # the payload from the `block_versions` and becomes the new current `blocks`
    # state, plus a new RESTORED `block_versions` entry.
    restored_block_pins: dict[str, dict] = {}
    if "blocks_obj" in restored_data:
        live_blocks_obj = {}
        for block_id, blocks_obj_value in (restored_data.get("blocks_obj") or {}).items():
            if not block_store.is_block_reference(blocks_obj_value):
                live_blocks_obj[block_id] = blocks_obj_value
                continue
            # Snapshot references should always be version-pinned.
            # An unpinned one is not restorable.
            pinned_version = blocks_obj_value.get("version")
            new_block_version = (
                block_store.restore_block_version(
                    blocks_obj_value["immutable_id"], pinned_version, user_id=user_id
                )
                if pinned_version is not None
                else None
            )
            if new_block_version is None:
                # No block_versions entry to restore from (should not happen):
                # drop the entry rather than leaving a dangling reference.
                LOGGER.error(
                    "Dropping unrestorable block reference %s (%s) while restoring %s",
                    block_id,
                    blocks_obj_value,
                    refcode,
                )
                if isinstance(restored_data.get("display_order"), list):
                    restored_data["display_order"] = [
                        b for b in restored_data["display_order"] if b != block_id
                    ]
                continue
            live_blocks_obj[block_id] = {"immutable_id": blocks_obj_value["immutable_id"]}
            restored_block_pins[block_id] = {
                "immutable_id": blocks_obj_value["immutable_id"],
                "version": new_block_version,
            }
        restored_data["blocks_obj"] = live_blocks_obj

        # Referenced blocks on the current item that are absent from the restored
        # snapshot disappear from the item (as the legacy blocks), so remove
        # their live documents too.
        for block_id, blocks_obj_value in (current_item.get("blocks_obj") or {}).items():
            if block_store.is_block_reference(blocks_obj_value) and block_id not in live_blocks_obj:
                block_store.delete_block_document(blocks_obj_value["immutable_id"])

    # Perform the restore first
    # Permissions and files may have changed since the item was loaded, so check access again and
    # never write back the loaded copy
    result = flask_mongo.db.items.update_one(
        {"refcode": refcode, **get_default_permissions(user_only=True)},
        {
            "$set": {
                k: v
                for k, v in restored_data.items()
                if k not in ("creator_ids", "group_ids", "file_ObjectIds")
            }
        },
    )
    if result.matched_count != 1:
        raise NotFound

    # Get the software version
    from pydatalab import __version__

    software_version = __version__

    # The RESTORED snapshot pins its referenced blocks_obj entries to the
    # new RESTORED block version numbers, so that this snapshot can be
    # restored later.
    restored_snapshot_data = restored_data
    if restored_block_pins:
        restored_snapshot_data = {
            **restored_data,
            "blocks_obj": {**restored_data["blocks_obj"], **restored_block_pins},
        }

    # Save the RESTORED state as a new version snapshot (after restore)
    restored_version_entry = {
        "refcode": refcode,
        "version": next_version_number,
        "timestamp": datetime.datetime.now(tz=datetime.timezone.utc),
        "action": VersionAction.RESTORED,  # Audit trail: this is a restored version
        # Track which version was restored from (ObjectId)
        "restored_from_version": version_object_id,
        "user_id": user_id,  # ObjectId for efficient querying
        "datalab_version": software_version,
        "data": restored_snapshot_data,  # Store the complete snapshot of the restored state
    }

    # Validate with Pydantic before inserting
    try:
        validated_restored_version = ItemVersion(**restored_version_entry)
    except ValidationError as exc:
        LOGGER.error(
            "Restored version validation failed for item %s: %s",
            refcode,
            str(exc),
        )
        raise BadRequest(f"Restored version data validation failed: {exc}")

    # Insert validated data, restoring the original snapshot dict into 'data' so None-valued
    # fields are not stripped by model_dump(exclude_none=True) recursing into the dict.
    restored_version_doc = validated_restored_version.model_dump(exclude_none=True)
    restored_version_doc["data"] = restored_snapshot_data
    flask_mongo.db.item_versions.insert_one(restored_version_doc)

    return jsonify(
        {
            "status": "success",
            "restored_version": restore_request.version_id,
            "new_version_number": next_version_number,
        }
    ), 200


@ITEMS.route("/items/<refcode>/versions/<version_id>/", methods=["DELETE"])
def delete_version(refcode, version_id):
    """Delete a specific version.

    Requires write access to the item.
    """
    # Check if user has write access to the item (write access required)
    has_access, item = check_version_access(refcode, user_only=True)
    if not has_access or item is None:
        raise NotFound

    if len(refcode.split(":")) != 2:
        refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

    try:
        version_object_id = ObjectId(version_id)
    except (InvalidId, TypeError):
        raise BadRequest(f"Invalid version_id: {version_id}")

    result = flask_mongo.db.item_versions.delete_one(
        {"_id": version_object_id, **item_versions_query(item)}
    )
    if result.deleted_count == 1:
        return jsonify({"status": "success"}), 200
    else:
        raise NotFound


@ITEMS.route("/items/<refcode>/save-version/", methods=["POST"])
def save_version(refcode):
    """Manually save the current state of an item as a version snapshot with an incremental version number.

    Requires write access to the item.
    """
    response, status_code = save_version_snapshot(
        refcode,
        action=None,  # let the function determine the appropriate action (e.g. AGENT_SAVE vs MANUAL_SAVE) based on user-agent
        permission_filter=get_default_permissions(user_only=True),
    )
    if status_code != 200:
        raise BadRequest(response["message"])

    if "version" in response:
        if len(refcode.split(":")) != 2:
            full_refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"
        else:
            full_refcode = refcode
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode},
            {"$set": {"version": response["version"]}},
        )
    return jsonify(response), status_code


@ITEMS.route("/save-item/", methods=["POST"])
def save_item():
    """Update an existing item with new data provided in the request body."""

    request_json = request.get_json()  # noqa: F821 pylint: disable=undefined-variable

    if "item_id" not in request_json:
        raise BadRequest(
            "`/save-item/` endpoint requires 'item_id' to be passed in JSON request body"
        )

    if "data" not in request_json:
        raise BadRequest("`/save-item/` endpoint requires 'data' to be passed in JSON request body")

    item_id = str(request_json["item_id"])
    updated_data = request_json["data"]

    # These keys should not be updated here and cannot be modified by the user through this endpoint.
    # `blocks` is not a field of any item model at all: it is a flattened copy of `blocks_obj`
    # sent by the webapp, and is dropped here rather than being silently ignored by the model.
    for k in (
        "_id",
        "immutable_id",
        "file_ObjectIds",
        "files",
        "creators",
        "creator_ids",
        "groups",
        "group_ids",
        "item_id",
        "relationships",
        "last_modified",
        "blocks",
    ):
        if k in updated_data:
            del updated_data[k]

    # `refcode` is the immutable identifier of an item: it is also the key for the item's
    # version history and access tokens, so it can never be changed after creation.
    # The webapp sends the full item back on save, so an unchanged refcode is accepted
    # (and ignored), but any attempt to change it is rejected outright.
    requested_refcode = updated_data.pop("refcode", None)

    # Inventory items (starting materials and equipment) are editable by their groups,
    # or by anyone if unrestricted; this is handled by the default permissions
    item = flask_mongo.db.items.find_one(
        {"item_id": item_id, **get_default_permissions(user_only=True)}
    )

    if not item:
        raise NotFound

    # Store refcode for version saving after successful update
    refcode = item.get("refcode")
    if not refcode:
        raise InternalServerError(
            f"Item {item_id} does not have a refcode; please report this issue."
        )

    if requested_refcode is not None and requested_refcode != refcode:
        raise BadRequest(
            f"The refcode of an item cannot be changed (current refcode: {refcode!r})."
        )

    # Reconcile the incoming blocks against their stored form (the request
    # always carries full payloads, so the form is only knowable from the stored
    # item): referenced blocks are written to the `blocks` collection, legacy
    # embedded blocks stay inline in the item, and unknown block IDs are born
    # referenced. A block never changes form. The block-document writes are
    # deferred until the item payload has passed validation below.
    stored_blocks_obj = item.get("blocks_obj") or {}
    block_reference_map: dict[str, dict] = {}
    pending_block_creations: dict[str, object] = {}
    pending_block_updates: list[tuple[ObjectId, dict]] = []
    pending_block_deletions: list[ObjectId] = []

    if "display_order" in updated_data:
        display_order = updated_data["display_order"]
        try:
            if not isinstance(display_order, list) or not all(
                validate_block_id(b) for b in display_order
            ):
                raise BadRequest("`display_order` must be a list of valid block IDs")
        except ValueError as exc:
            raise BadRequest(f"`display_order` must be a list of valid block IDs: {exc}") from exc

    if "blocks_obj" in updated_data:
        incoming_blocks = updated_data["blocks_obj"] or {}
        # Server-authoritative fields (`metadata`, `computed`, ...) never come back
        # from the web, so they have to be restored from the stored payload; for a
        # referenced block that payload lives in the `blocks` collection, not in
        # the item's `blocks_obj` entry.
        stored_payloads = block_store.load_blocks_obj(item) if stored_blocks_obj else {}
        _check_incoming_block_types(incoming_blocks, item["type"], stored_payloads)
        for block_id, block_data in incoming_blocks.items():
            blocktype = block_data["blocktype"]
            block = BLOCK_TYPES.get(blocktype, BLOCK_TYPES["notsupported"]).from_web(
                block_data, stored_data=stored_payloads.get(block_id)
            )
            # Refresh the block's copy of its parent's ID, which is stale if
            # the item's ID has changed since the block was created.
            block.data["item_id"] = item["item_id"]
            incoming_blocks[block_id] = block.to_db()

            blocks_obj_value = stored_blocks_obj.get(block_id)
            if blocks_obj_value is None:
                pending_block_creations[block_id] = block
            elif block_store.is_block_reference(blocks_obj_value):
                pending_block_updates.append(
                    (blocks_obj_value["immutable_id"], incoming_blocks[block_id])
                )
                block_reference_map[block_id] = {"immutable_id": blocks_obj_value["immutable_id"]}
            # else: legacy embedded block — the payload is kept inline as before

        # A stored referenced block missing from the payload is treated as a
        # deletion, avoiding orphaned `blocks` documents.
        for block_id, blocks_obj_value in stored_blocks_obj.items():
            if block_id not in incoming_blocks and block_store.is_block_reference(blocks_obj_value):
                pending_block_deletions.append(blocks_obj_value["immutable_id"])
    elif any(
        block_store.is_block_reference(blocks_obj_value)
        for blocks_obj_value in stored_blocks_obj.values()
    ):
        # The client did not send blocks_obj, so the stored blocks are untouched,
        # but referenced values must be resolved into full payloads for the item
        # validation below and swapped back before the final write.
        for block_id, blocks_obj_value in stored_blocks_obj.items():
            if block_store.is_block_reference(blocks_obj_value):
                block_reference_map[block_id] = blocks_obj_value
        item["blocks_obj"] = block_store.load_blocks_obj(item)

    if "collections" in updated_data:
        existing = [
            {"immutable_id": rel["immutable_id"]}
            for rel in item.get("relationships", [])
            if rel.get("type") == "collections"
        ]
        editable_ids = {
            c["immutable_id"] for c in _scrub_collections_for_save({"collections": existing})
        }
        requested = _scrub_collections_for_save(updated_data)
        requested_ids = {c["immutable_id"] for c in requested}

        # Always keep existing collections that this user cannot edit, whether or not they were
        # included in the request
        kept = [c for c in existing if c["immutable_id"] not in editable_ids]

        # If the request also includes any other collections that could not be found, then it is
        # unclear what should be removed, so keep everything
        kept_ids = {str(c["immutable_id"]) for c in kept}
        unknown = [
            c
            for c in updated_data["collections"] or []
            if str(c.get("immutable_id")) not in kept_ids
            and not _scrub_collections_for_save({"collections": [c]})
        ]
        if unknown:
            kept = [c for c in existing if c["immutable_id"] not in requested_ids]

        updated_data["collections"] = kept + requested

    item_type = item["type"]

    # Without a `collections` key, the model would drop the item's collection
    # relationships, so the stored ones are restored after validation.
    original_collection_relationships = (
        [rel for rel in item.get("relationships", []) if rel.get("type") == "collections"]
        if "collections" not in updated_data
        else None
    )

    # Snapshot the tags already on the item so we only authorize newly added
    # tags below.
    existing_tag_ids = tag_immutable_ids(item.get("tags"))

    item.update(updated_data)

    try:
        item = entry_reference_lookup(item)
        item = ITEM_MODELS[item_type](**item).model_dump(
            exclude_unset=True,
            exclude={"collections", "creators", "immutable_id"},
        )

    except ValidationError as exc:
        raise BadRequest(f"Unable to update item {item_id=} ({item_type=}): {exc}")

    if original_collection_relationships is not None:
        item["relationships"] = [
            rel for rel in item.get("relationships", []) if rel.get("type") != "collections"
        ] + original_collection_relationships

    # remove collections and creators and any other reference fields
    item.pop("collections", None)
    item.pop("creators", None)
    item.pop("immutable_id", None)
    item.pop("files", None)

    # `last_modified` is controlled by the versioning branch below: only bump it when a
    # snapshot is actually saved, so re-submitting identical data leaves it untouched.
    existing_last_modified = item.pop("last_modified", None)
    if isinstance(existing_last_modified, datetime.datetime):
        existing_last_modified = existing_last_modified.isoformat()

    # A user may not add another user's user-defined tag.
    authorize_added_tags(item.get("tags"), existing_tag_ids)

    # Now that the item payload has passed validation, apply the deferred block
    # document writes and swap `{"immutable_id": ...}` references back into the
    # document in place of the full payloads of referenced blocks.
    for block_id, block in pending_block_creations.items():
        new_block_immutable_id = block_store.create_block_document(block)  # type: ignore[arg-type]
        block_reference_map[block_id] = {"immutable_id": new_block_immutable_id}
    for block_immutable_id, block_payload in pending_block_updates:
        block_store.update_block_document(block_immutable_id, block_payload)
    for block_immutable_id in pending_block_deletions:
        block_store.delete_block_document(block_immutable_id)

    if block_reference_map:
        item.setdefault("blocks_obj", {})
        item["blocks_obj"].update(block_reference_map)

    # Store tag references minimally; see `strip_tag_display_fields`.
    strip_tag_display_fields(item)

    # Permissions and files are managed by other endpoints and may have changed since the item was
    # loaded, so never write back the loaded copy
    for k in ("creator_ids", "group_ids", "file_ObjectIds"):
        item.pop(k, None)

    # Update the item FIRST (transaction safety: item update before version save)
    result = flask_mongo.db.items.update_one(
        {"item_id": item_id, **get_default_permissions(user_only=True)},
        {"$set": item},
    )

    if result.matched_count != 1:
        raise BadRequest(f"{item_id} item update failed. no subdocument matched")

    # Now save a version AFTER successful item update.
    # Only increment item.version and bump last_modified when content actually changed
    # (i.e., a snapshot was minted). If this fails, we log but don't fail the request
    # since the item was already saved.
    new_last_modified = None

    save_version_resp_dict, save_version_status = save_version_snapshot(refcode)

    if save_version_status != 200:
        LOGGER.error(
            "Failed to save version for item %s after successful update: %s",
            item_id,
            save_version_resp_dict,
        )
    elif "version" in save_version_resp_dict:
        new_last_modified = datetime.datetime.now(tz=datetime.timezone.utc).isoformat()
        flask_mongo.db.items.update_one(
            {"item_id": item_id},
            {
                "$set": {
                    "version": save_version_resp_dict["version"],
                    "last_modified": new_last_modified,
                }
            },
        )

    # Report the freshly-minted timestamp when content changed. If no version was minted
    # the item was unchanged, so flag it as a no-op and echo back the existing timestamp
    if new_last_modified:
        return jsonify(status="success", last_modified=new_last_modified), 200

    return jsonify(status="success", unchanged=True, last_modified=existing_last_modified), 200


@ITEMS.route("/items/<refcode>/access-token-info", methods=["GET"])
def get_access_token_info(refcode: str):
    """Get information about existing access token for this item (if any).

    Returns token info (with masked token) if user has permissions to this item.
    """
    access_token = request.args.get("at")
    if access_token and check_access_token(refcode, access_token):
        pass
    elif not (current_user.is_authenticated):
        raise Unauthorized("Authentication required.")

    if len(refcode.split(":")) != 2:
        refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

    current_item = flask_mongo.db.items.find_one(
        {"refcode": refcode, **get_default_permissions(user_only=True)},
        {"refcode": 1},
    )

    if not current_item:
        raise NotFound

    existing_token = flask_mongo.db.api_keys.find_one(
        {"refcode": refcode, "active": True, "type": "access_token"},
        {"token": 1, "created_at": 1, "user": 1},
    )

    if existing_token:
        token_hash = existing_token["token"]
        masked_token = token_hash[:8] + "..." + token_hash[-8:]

        user_info = None
        if existing_token.get("user"):
            user_doc = flask_mongo.db.users.find_one(
                {"_id": existing_token["user"]}, {"display_name": 1, "gravatar_hash": 1}
            )
            if user_doc:
                user_info = {
                    "display_name": user_doc.get("display_name"),
                    "gravatar_hash": user_doc.get("gravatar_hash"),
                }

        return jsonify(
            {
                "status": "success",
                "has_token": True,
                "token_info": {
                    "token": masked_token,
                    "created_at": existing_token["created_at"],
                    "created_by": str(existing_token["user"]),
                    "created_by_info": user_info,
                },
            }
        ), 200
    else:
        return jsonify({"status": "success", "has_token": False}), 200


@ITEMS.route("/locations", methods=["GET"])
def get_locations_for_items():
    """List all distinct locations that the current user has access to, whether via
    items at those locations, or pre-defined locations for the overall deployment.

    """
    locations = set(
        flask_mongo.db.items.distinct(
            "location",
            {
                "location": {"$ne": None},
                **get_default_permissions(user_only=False),
            },
        )
    )

    locations |= CONFIG.PREDEFINED_LOCATIONS

    try:
        nested_locations = construct_location_hierarchy(locations)
    except Exception as exc:
        LOGGER.error("Error constructing location hierarchy for %s: %s", locations, exc)
        nested_locations = {}

    return jsonify(
        {
            "data": {"flat_locations": list(locations), "nested_locations": nested_locations},
            "status": "success",
        }
    ), 200
