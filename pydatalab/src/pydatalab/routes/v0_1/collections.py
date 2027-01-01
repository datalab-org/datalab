import datetime
import json

from bson import ObjectId
from flask import Blueprint, jsonify, request
from flask_login import current_user
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError
from pymongo.results import InsertOneResult, UpdateResult

from pydatalab.config import CONFIG
from pydatalab.logger import LOGGER, logged_route
from pydatalab.models.collections import Collection
from pydatalab.mongo import COLLECTIONS_FTS_FIELDS, build_search_pipeline, flask_mongo
from pydatalab.permissions import active_users_or_get_only, get_default_permissions
from pydatalab.routes.v0_1.items import creators_lookup, get_items_summary, groups_lookup

COLLECTIONS = Blueprint("collections", __name__)


@COLLECTIONS.before_request
@active_users_or_get_only
def _(): ...


@COLLECTIONS.route("/collections")
def get_collections():
    collections = flask_mongo.db.collections.aggregate(
        [
            {"$match": get_default_permissions(user_only=False)},
            {"$lookup": creators_lookup()},
            {"$lookup": groups_lookup()},
            {"$project": {"_id": 0}},
            {"$sort": {"_id": -1}},
        ]
    )

    return jsonify({"status": "success", "data": list(collections)})


@COLLECTIONS.route("/collections/<collection_id>", methods=["GET"])
def get_collection(collection_id):
    cursor = flask_mongo.db.collections.aggregate(
        [
            {
                "$match": {
                    "collection_id": collection_id,
                    **get_default_permissions(user_only=False),
                }
            },
            {"$lookup": creators_lookup()},
            {"$lookup": groups_lookup()},
            {"$sort": {"_id": -1}},
        ]
    )

    try:
        doc = list(cursor)[0]
    except IndexError:
        doc = None

    if not doc or (not current_user.is_authenticated and not CONFIG.TESTING):
        return (
            jsonify(
                {
                    "status": "error",
                    "message": f"No matching collection {collection_id=} with current authorization.",
                }
            ),
            404,
        )

    collection = Collection(**doc)

    samples = list(
        get_items_summary(
            match={
                "relationships.type": "collections",
                "relationships.immutable_id": collection.immutable_id,
            },
            project={"collections": 0},
        )
    )

    collection.num_items = len(samples)

    return jsonify(
        {
            "status": "success",
            "collection_id": collection_id,
            "data": json.loads(collection.json(exclude_unset=True)),
            "child_items": list(samples),
        }
    )


@COLLECTIONS.route("/collections", methods=["PUT"])
def create_collection():
    request_json = request.get_json()  # noqa: F821 pylint: disable=undefined-variable
    data = request_json.get("data", {})
    copy_from_id = request_json.get("copy_from_collection_id", None)
    starting_members = data.get("starting_members", [])

    if not current_user.is_authenticated and not CONFIG.TESTING:
        return (
            dict(
                status="error",
                message="Unable to create new collection without user authentication.",
                collection_id=data.get("collection_id"),
            ),
            401,
        )

    if copy_from_id:
        raise NotImplementedError("Copying collections is not yet implemented.")

    if CONFIG.TESTING:
        data["creator_ids"] = [24 * "0"]
        data["creators"] = [{"display_name": "Public testing user"}]
    else:
        data["creator_ids"] = [current_user.person.immutable_id]
        data["creators"] = [
            {
                "display_name": current_user.person.display_name,
                "gravatar_hash": current_user.person.gravatar_hash,
            }
        ]

    if data.get("additional_creators"):
        for c in data["additional_creators"]:
            creator_id = c.get("_id") or c.get("immutable_id")
            if creator_id:
                data["creator_ids"].append(ObjectId(creator_id))

    if data.get("groups"):
        data["group_ids"] = []
        for g in data["groups"]:
            group_id = g.get("_id") or g.get("immutable_id")
            if group_id:
                data["group_ids"].append(ObjectId(group_id))

    data["last_modified"] = data.get(
        "last_modified", datetime.datetime.now(datetime.timezone.utc).isoformat()
    )

    try:
        data_model = Collection(**data)

    except ValidationError as error:
        return (
            dict(
                status="error",
                message=f"Unable to create new collection with ID {data.get('collection_id')}.",
                item_id=data.get("collection_id"),
                output=str(error),
            ),
            400,
        )

    collection_id = data_model.collection_id
    if collection_id is None:
        return (
            dict(
                status="error",
                message="Unable to create new collection without a `collection_id`.",
            ),
            400,
        )

    # Check that the ID isn't taken already. This must use the validated ID, i.e., the one that will
    # be stored, rather than the raw value from the request, which may be padded or not be a string
    id_taken_response = (
        dict(
            status="error",
            message=f"collection_id_validation_error: {collection_id!r} already exists in database.",
            collection_id=collection_id,
        ),
        409,  # 409: Conflict
    )
    if flask_mongo.db.collections.find_one({"collection_id": collection_id}):
        return id_taken_response

    try:
        result: InsertOneResult = flask_mongo.db.collections.insert_one(
            data_model.dict(exclude={"creators", "groups"})
        )
    except DuplicateKeyError:
        return id_taken_response

    if not result.acknowledged:
        return (
            dict(
                status="error",
                message=f"Failed to add new collection {collection_id!r} to database.",
                collection_id=collection_id,
                output=result.raw_result,
            ),
            400,
        )

    data_model.immutable_id = result.inserted_id

    errors = []
    if starting_members:
        item_ids = {d.get("item_id") for d in starting_members}
        if None in item_ids:
            item_ids.remove(None)

        results: UpdateResult = flask_mongo.db.items.update_many(
            {
                "item_id": {"$in": list(item_ids)},
                **get_default_permissions(user_only=True),
            },
            {
                "$push": {
                    "relationships": {
                        "type": "collections",
                        "immutable_id": data_model.immutable_id,
                    }
                }
            },
        )

        data_model.num_items = results.modified_count

        if results.modified_count < len(starting_members):
            errors = [
                item_id
                for item_id in starting_members
                if item_id not in results.raw_result.get("upserted", [])
            ]

    else:
        data_model.num_items = 0

    response = {
        "status": "success",
        "data": json.loads(data_model.json()),
    }

    if errors:
        response["warnings"] = [
            f"Unable to register {errors} to new collection {data_model.collection_id}"
        ]

    return (
        jsonify(response),
        201,  # 201: Created
    )


@COLLECTIONS.route("/collections/<collection_id>", methods=["PATCH"])
@logged_route
def save_collection(collection_id):
    request_json = request.get_json()  # noqa: F821 pylint: disable=undefined-variable
    updated_data = request_json.get("data")

    if not updated_data:
        return (
            jsonify(
                status="error",
                message=f"Unable to find any data in request to update {collection_id=} with.",
            ),
            204,  # 204: No content
        )

    # These keys should not be updated here and cannot be modified by the user through this endpoint
    for k in (
        "_id",
        "file_ObjectIds",
        "creators",
        "creator_ids",
        "collection_id",
        "groups",
        "group_ids",
    ):
        if k in updated_data:
            del updated_data[k]

    updated_data["last_modified"] = datetime.datetime.now(datetime.timezone.utc).isoformat()

    collection = flask_mongo.db.collections.find_one(
        {"collection_id": collection_id, **get_default_permissions(user_only=True)}
    )

    if not collection:
        return (
            jsonify(
                status="error",
                message=f"Unable to find item with appropriate permissions and {collection_id=}.",
            ),
            400,
        )

    immutable_id = collection["_id"]
    collection.update(updated_data)

    try:
        collection = Collection(**collection).dict()
    except ValidationError as exc:
        return (
            jsonify(
                status="error",
                message=f"Unable to update item {collection_id=} with new data {updated_data}",
                output=str(exc),
            ),
            400,
        )

    # Permissions may have changed since the collection was loaded, so check them again and never
    # write back the loaded copy
    for k in ("creator_ids", "group_ids"):
        collection.pop(k, None)

    result: UpdateResult = flask_mongo.db.collections.update_one(
        {"_id": immutable_id, **get_default_permissions(user_only=True)},
        {"$set": collection},
    )

    if result.modified_count != 1:
        return (
            jsonify(
                status="error",
                message=f"Unable to update item {collection_id=} with new data {updated_data}",
                output=result.raw_result,
            ),
            400,
        )

    return jsonify(status="success"), 200


@COLLECTIONS.route("/collections/<collection_id>/permissions", methods=["PATCH"])
def update_collection_permissions(collection_id: str):
    """Update the permissions of a collection with the given collection_id."""
    request_json = request.get_json()
    creator_ids: list[ObjectId] = []
    group_ids: list[ObjectId] = []

    current_collection = flask_mongo.db.collections.find_one(
        {"collection_id": collection_id, **get_default_permissions(user_only=True)},
        {"_id": 1, "creator_ids": 1, "group_ids": 1},
    )  # type: ignore

    if not current_collection:
        return (
            jsonify(
                {
                    "status": "error",
                    "message": f"No valid collection found with the given {collection_id=}.",
                }
            ),
            401,
        )

    current_creator_ids = current_collection["creator_ids"]

    creators_requested = False
    groups_requested = False

    if "creators" in request_json and request_json["creators"] is not None:
        creators_requested = True
        new_creators = request_json["creators"]
        if not isinstance(new_creators, list):
            raise RuntimeError("Invalid creators list provided in request.")

        creator_ids = [
            ObjectId(creator.get("immutable_id", None))
            for creator in request_json["creators"]
            if creator.get("immutable_id", None) is not None
        ]

    if "groups" in request_json and request_json["groups"] is not None:
        groups_requested = True
        new_groups = request_json["groups"]
        if not isinstance(new_groups, list):
            raise RuntimeError("Invalid groups list provided in request.")

        group_ids = [
            ObjectId(group.get("immutable_id", None))
            for group in request_json["groups"]
            if group.get("immutable_id", None) is not None
        ]

    if not groups_requested and not creators_requested:
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "No valid creator or group IDs found in the request.",
                }
            ),
            400,
        )

    if creator_ids:
        found_creator_ids = [
            d for d in flask_mongo.db.users.find({"_id": {"$in": creator_ids}}, {"_id": 1})
        ]  # type: ignore
        if len(found_creator_ids) != len(creator_ids):
            return (
                jsonify(
                    {
                        "status": "error",
                        "message": "One or more creator IDs not found in the database.",
                    }
                ),
                400,
            )

    if group_ids:
        found_group_ids = [
            d for d in flask_mongo.db.groups.find({"_id": {"$in": group_ids}}, {"_id": 1})
        ]  # type: ignore
        if len(found_group_ids) != len(group_ids):
            return (
                jsonify(
                    {
                        "status": "error",
                        "message": "One or more group IDs not found in the database.",
                    }
                ),
                400,
            )

    # Whenever creators are requested, the requester and base owner are always kept, so an empty
    # (or ID-less) creators list cannot orphan a collection and make it (and its items) public
    if creators_requested and (creator_ids or current_creator_ids):
        current_user_id = current_user.person.immutable_id
        try:
            creator_ids.remove(current_user_id)
        except ValueError:
            pass
        creator_ids.insert(0, current_user_id)

        if current_creator_ids:
            base_owner = current_creator_ids[0]
            try:
                creator_ids.remove(base_owner)
            except ValueError:
                pass
            creator_ids.insert(0, base_owner)

    LOGGER.warning(
        "Setting permissions for collection %s to %s (creators) / %s (groups)",
        collection_id,
        creator_ids,
        group_ids,
    )

    set_op = {}
    if creators_requested:
        set_op["creator_ids"] = creator_ids
    if groups_requested:
        set_op["group_ids"] = group_ids

    LOGGER.debug("Updating collection %s with set op: %s", collection_id, set_op)

    result = flask_mongo.db.collections.update_one(
        {"collection_id": collection_id, **get_default_permissions(user_only=True)},
        {"$set": set_op},
    )

    if result.matched_count != 1:
        return jsonify(
            {
                "status": "error",
                "message": "Failed to update permissions: collection not found or insufficient permissions.",
            }
        ), 400

    return jsonify({"status": "success"}), 200


@COLLECTIONS.route("/collections/<collection_id>", methods=["DELETE"])
def delete_collection(collection_id: str):
    with flask_mongo.cx.start_session() as session:
        with session.start_transaction():
            collection_immutable_id = flask_mongo.db.collections.find_one(
                {"collection_id": collection_id, **get_default_permissions(user_only=True)},
                projection={"_id": 1},
            )["_id"]
            result = flask_mongo.db.collections.delete_one(
                {
                    "collection_id": collection_id,
                    **get_default_permissions(user_only=True, deleting=True),
                }
            )
            if result.deleted_count != 1:
                return (
                    jsonify(
                        {
                            "status": "error",
                            "message": f"Authorization required to attempt to delete collection with {collection_id=} from the database.",
                        }
                    ),
                    401,
                )

            # If successful, remove collection from all matching items relationships
            flask_mongo.db.items.update_many(
                {
                    "relationships": {
                        "$elemMatch": {
                            "immutable_id": collection_immutable_id,
                            "type": "collections",
                        }
                    }
                },
                {
                    "$pull": {
                        "relationships": {
                            "immutable_id": collection_immutable_id,
                            "type": "collections",
                        }
                    }
                },
            )

    return (
        jsonify(
            {
                "status": "success",
            }
        ),
        200,
    )


@COLLECTIONS.route("/search-collections/", methods=["GET"])
@COLLECTIONS.route("/search/collections/", methods=["GET"])
def search_collections():
    """Perform free text search on collections and return the top results.
    GET parameters:
        query: String with the search terms.
        nresults: Maximum number of  (default 100)

    Returns:
        response list of dictionaries containing the matching collections in order of
        descending match score.
    """
    query = request.args.get("query", type=str)
    nresults = request.args.get("nresults", default=100, type=int)

    if not query:
        return jsonify({"status": "error", "message": "No query provided."}), 400

    permissions = get_default_permissions(user_only=False)
    pipeline = build_search_pipeline(query, COLLECTIONS_FTS_FIELDS, permissions)
    pipeline.append({"$limit": nresults})

    pipeline.append(
        {
            "$project": {
                "collection_id": 1,
                "title": 1,
            }
        }
    )

    cursor = [
        json.loads(Collection(**doc).json(exclude_unset=True))
        for doc in flask_mongo.db.collections.aggregate(pipeline)
    ]

    return jsonify({"status": "success", "data": list(cursor)}), 200


@COLLECTIONS.route("/collections/<collection_id>", methods=["POST"])
def add_items_to_collection(collection_id):
    data = request.get_json()
    refcodes = data.get("data", {}).get("refcodes", [])

    collection = flask_mongo.db.collections.find_one(
        {"collection_id": collection_id, **get_default_permissions()}
    )

    if not collection:
        return jsonify({"error": "Collection not found"}), 404

    if not refcodes:
        return jsonify({"error": "No item provided"}), 400

    item_count = flask_mongo.db.items.count_documents(
        {"refcode": {"$in": refcodes}, **get_default_permissions()}
    )

    if item_count == 0:
        return jsonify({"error": "No matching items found"}), 404

    update_result = flask_mongo.db.items.update_many(
        {"refcode": {"$in": refcodes}, **get_default_permissions()},
        {
            "$addToSet": {
                "relationships": {
                    "description": "Is a member of",
                    "relation": None,
                    "type": "collections",
                    "immutable_id": ObjectId(collection["_id"]),
                    "item_id": None,
                    "refcode": None,
                }
            }
        },
    )

    if update_result.matched_count == 0:
        return (jsonify({"status": "error", "message": "Unable to add to collection."}), 400)

    if update_result.modified_count == 0:
        return (
            jsonify(
                {
                    "status": "success",
                    "message": "No update was performed",
                }
            ),
            200,
        )

    return (jsonify({"status": "success"}), 200)


@COLLECTIONS.route("/collections/<collection_id>/items", methods=["DELETE"])
def remove_items_from_collection(collection_id):
    data = request.get_json()
    refcodes = data.get("refcodes", [])

    collection = flask_mongo.db.collections.find_one(
        {"collection_id": collection_id, **get_default_permissions()}, projection={"_id": 1}
    )

    if not collection:
        return jsonify({"error": "Collection not found"}), 404

    if not refcodes:
        return jsonify({"error": "No refcodes provided"}), 400

    update_result = flask_mongo.db.items.update_many(
        {"refcode": {"$in": refcodes}, **get_default_permissions()},
        {
            "$pull": {
                "relationships": {
                    "immutable_id": ObjectId(collection["_id"]),
                    "type": "collections",
                }
            }
        },
    )

    if update_result.matched_count == 0:
        return jsonify({"status": "error", "message": "No matching items found."}), 404

    elif update_result.matched_count != len(refcodes):
        return jsonify(
            {
                "status": "partial-success",
                "message": f"Only {update_result.matched_count} items updated",
            }
        ), 207

    return jsonify({"status": "success", "removed_count": update_result.modified_count}), 200
