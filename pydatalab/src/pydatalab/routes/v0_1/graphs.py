from flask import Blueprint, jsonify, request

from pydatalab.blocks.store import is_block_reference
from pydatalab.mongo import flask_mongo
from pydatalab.permissions import (
    INVENTORY_TYPES,
    active_users_or_get_only,
    get_default_permissions,
)

GRAPHS = Blueprint("graphs", __name__)

HIDDEN_UNCONNECTED_TYPES = ("starting_materials", "equipment")
"""Item types that are only shown in the graph when connected to something."""

_GRAPH_PROJECTION = {
    "item_id": 1,
    "refcode": 1,
    "name": 1,
    "type": 1,
    "relationships": 1,
    "blocks_obj": 1,
    "creator_ids": 1,
}


def _relationship_target_query(relationship: dict) -> dict | None:
    """Return a query for the item that a relationship points at.

    Relationships store a copy of the related item's `item_id`, which goes
    stale if that item's ID changes, so the immutable identifiers are preferred
    and `item_id` is only used for legacy relationships that have neither.

    """
    if relationship.get("refcode"):
        return {"refcode": relationship["refcode"]}
    if relationship.get("immutable_id"):
        return {"_id": relationship["immutable_id"]}
    if relationship.get("item_id"):
        return {"item_id": relationship["item_id"]}
    return None


def _incoming_relationships_query(document: dict) -> dict:
    """Return a query for items with a relationship pointing at `document`."""
    alternatives: list[dict] = [{"item_id": document["item_id"], "refcode": None}]
    if document.get("refcode"):
        alternatives.append({"refcode": document["refcode"]})
    if document.get("_id"):
        alternatives.append({"immutable_id": document["_id"]})
    return {"relationships": {"$elemMatch": {"$or": alternatives}}}


def _get_user_elements(documents: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return a node for each creator of the given items, and edges linking them to
    the items they created.

    Inventory items are shared across the deployment, so are not linked to whoever
    happened to register them.

    """
    owned_documents = [d for d in documents if d["type"] not in INVENTORY_TYPES]
    creator_ids = {_id for d in owned_documents for _id in d.get("creator_ids") or []}
    if not creator_ids:
        return [], []

    users = {
        user["_id"]: user
        for user in flask_mongo.db.users.find(
            {"_id": {"$in": list(creator_ids)}}, {"display_name": 1, "gravatar_hash": 1}
        )
    }

    nodes = [
        {
            "data": {
                "id": f"User: {_id}",
                "name": user.get("display_name") or "Unnamed user",
                "type": "users",
                "gravatar_hash": user.get("gravatar_hash"),
            }
        }
        for _id, user in users.items()
    ]
    edges = [
        {
            "data": {
                "id": f"User: {_id}->{document['item_id']}",
                "source": f"User: {_id}",
                "target": document["item_id"],
                "type": "creator",
                "value": 1,
            }
        }
        for document in owned_documents
        for _id in dict.fromkeys(document.get("creator_ids") or [])
        if _id in users
    ]
    return nodes, edges


@GRAPHS.before_request
@active_users_or_get_only
def _(): ...


@GRAPHS.route("/item-graph", methods=["GET"])
@GRAPHS.route("/item-graph/<item_id>", methods=["GET"])
def get_graph_cy_format(
    item_id: str | None = None,
    collection_id: str | None = None,
    hide_collections: bool = True,
    max_depth: int = 1,
):
    collection_id = request.args.get("collection_id", type=str)
    hide_collections = request.args.get(
        "hide_collections", default=True, type=lambda v: v.lower() == "true"
    )
    max_depth = request.args.get("max_depth", default=1, type=int)
    show_users = request.args.get("show_users", default=False, type=lambda v: v.lower() == "true")

    if item_id is None:
        if collection_id is not None:
            collection_immutable_id = flask_mongo.db.collections.find_one(
                {"collection_id": collection_id, **get_default_permissions(user_only=False)},
                projection={"_id": 1},
            )
            if not collection_immutable_id:
                return (
                    jsonify(
                        status="error", message=f"No collection found with ID {collection_id!r}"
                    ),
                    404,
                )
            collection_immutable_id = collection_immutable_id["_id"]
            query = {
                "$and": [
                    {"relationships.immutable_id": collection_immutable_id},
                    {"relationships.type": "collections"},
                ]
            }
        else:
            query = {}
        all_documents = list(
            flask_mongo.db.items.find(
                {**query, **get_default_permissions(user_only=False)},
                projection=_GRAPH_PROJECTION,
            )
        )
        node_ids: set[str] = {document["item_id"] for document in all_documents}

    else:
        main_item = flask_mongo.db.items.find_one(
            {
                "item_id": item_id,
                **get_default_permissions(user_only=False),
            },
            projection=_GRAPH_PROJECTION,
        )

        if not main_item:
            return (
                jsonify(status="error", message=f"Item {item_id} not found or no permission"),
                404,
            )

        node_ids = {item_id}
        all_documents = [main_item]

        def add_related_items(current_item: dict, current_depth: int):
            if current_depth > max_depth:
                return

            for relationship in current_item.get("relationships", []) or []:
                if relationship.get("type") == "collections":
                    continue
                target_query = _relationship_target_query(relationship)
                if target_query is None:
                    continue
                related_item = flask_mongo.db.items.find_one(
                    {**target_query, **get_default_permissions(user_only=False)},
                    projection=_GRAPH_PROJECTION,
                )
                if related_item and related_item["item_id"] not in node_ids:
                    node_ids.add(related_item["item_id"])
                    all_documents.append(related_item)
                    add_related_items(related_item, current_depth + 1)

            incoming_items = list(
                flask_mongo.db.items.find(
                    {
                        **_incoming_relationships_query(current_item),
                        **get_default_permissions(user_only=False),
                    },
                    projection=_GRAPH_PROJECTION,
                )
            )

            for incoming_item in incoming_items:
                if incoming_item["item_id"] not in node_ids:
                    node_ids.add(incoming_item["item_id"])
                    all_documents.append(incoming_item)
                    add_related_items(incoming_item, current_depth + 1)

        add_related_items(main_item, 1)

    # Map every identifier of the drawn items onto its current `item_id`, which
    # is used as the node ID, so that edges can be resolved from relationships.
    current_ids_by_refcode = {d["refcode"]: d["item_id"] for d in all_documents if d.get("refcode")}
    current_ids_by_immutable_id = {d["_id"]: d["item_id"] for d in all_documents}

    def _resolve_relationship_source(relationship: dict) -> str | None:
        if relationship.get("refcode"):
            return current_ids_by_refcode.get(relationship["refcode"])
        if relationship.get("immutable_id"):
            return current_ids_by_immutable_id.get(relationship["immutable_id"])
        return relationship.get("item_id")

    nodes = []
    edges = []

    # Resolve the blocktype of referenced blocks_obj values in one batched query.
    referenced_block_ids = {
        blocks_obj_value["immutable_id"]
        for document in all_documents
        for blocks_obj_value in (document.get("blocks_obj") or {}).values()
        if is_block_reference(blocks_obj_value)
    }
    referenced_blocktypes: dict = {}
    if referenced_block_ids:
        referenced_blocktypes = {
            doc["_id"]: doc.get("blocktype", "unknown")
            for doc in flask_mongo.db.blocks.find(
                {"_id": {"$in": list(referenced_block_ids)}}, {"blocktype": 1}
            )
        }

    # Collect the elements that have already been added to the graph, to avoid duplication
    drawn_elements = set()
    node_collections: set[str] = set()
    for document in all_documents:
        # for some reason, document["relationships"] is sometimes equal to None, so we
        # need this `or` statement.
        for relationship in document.get("relationships") or []:
            # only considering child-parent relationships
            if relationship.get("type") == "collections" and not collection_id:
                if hide_collections:
                    continue
                collection_data = flask_mongo.db.collections.find_one(
                    {
                        "_id": relationship["immutable_id"],
                        **get_default_permissions(user_only=False),
                    },
                    projection={"collection_id": 1, "title": 1, "type": 1},
                )
                if collection_data:
                    if relationship["immutable_id"] not in node_collections:
                        _id = f"Collection: {collection_data['collection_id']}"
                        if _id not in drawn_elements:
                            nodes.append(
                                {
                                    "data": {
                                        "id": _id,
                                        "name": collection_data["title"],
                                        "type": collection_data["type"],
                                        "shape": "triangle",
                                    }
                                }
                            )
                            node_collections.add(relationship["immutable_id"])
                            drawn_elements.add(_id)

                    source = f"Collection: {collection_data['collection_id']}"
                    target = document.get("item_id")
                    if target in node_ids:
                        edges.append(
                            {
                                "data": {
                                    "id": f"{source}->{target}",
                                    "source": source,
                                    "target": target,
                                    "value": 1,
                                }
                            }
                        )
                continue

        for relationship in document.get("relationships") or []:
            # only considering child-parent relationships:
            if relationship.get("relation") not in ("parent", "is_part_of"):
                continue

            target = document["item_id"]
            resolved_source = _resolve_relationship_source(relationship)
            if resolved_source is None or resolved_source not in node_ids or target not in node_ids:
                continue
            source = resolved_source
            edge_id = f"{source}->{target}"
            if edge_id not in drawn_elements:
                drawn_elements.add(edge_id)
                edges.append(
                    {
                        "data": {
                            "id": edge_id,
                            "source": source,
                            "target": target,
                            "value": 1,
                        }
                    }
                )

        if document["item_id"] not in drawn_elements:
            drawn_elements.add(document["item_id"])
            nodes.append(
                {
                    "data": {
                        "id": document["item_id"],
                        "name": document.get("name")
                        if document.get("name")
                        else document["item_id"],
                        "type": document["type"],
                        "special": document["item_id"] == item_id,
                    }
                }
            )

        # Add block nodes and edges for this item
        for block_id, block_data in (document.get("blocks_obj") or {}).items():
            if block_id not in drawn_elements:
                drawn_elements.add(block_id)
                if is_block_reference(block_data):
                    blocktype = referenced_blocktypes.get(block_data["immutable_id"], "unknown")
                else:
                    blocktype = block_data.get("blocktype", "unknown")
                nodes.append(
                    {
                        "data": {
                            "id": block_id,
                            "name": blocktype,
                            "type": "blocks",
                            "shape": "rectangle",
                            "parent_item_id": document["item_id"],
                        }
                    }
                )
            edge_id = f"{document['item_id']}->{block_id}"
            if edge_id not in drawn_elements:
                drawn_elements.add(edge_id)
                edges.append(
                    {
                        "data": {
                            "id": edge_id,
                            "source": document["item_id"],
                            "target": block_id,
                            "value": 1,
                        }
                    }
                )

    whitelist = {edge["data"]["source"] for edge in edges} | {
        edge["data"]["target"] for edge in edges
    }
    if item_id:
        whitelist.add(item_id)

    # Unconnected starting materials and equipment are left out, as there are often
    # very many of them; every other item (including custom item types) is kept.
    nodes = [
        node
        for node in nodes
        if node["data"]["type"] not in HIDDEN_UNCONNECTED_TYPES
        or node["data"]["id"] in whitelist
        or node["data"]["id"].startswith("Collection:")
    ]

    # Users are added last, so that they do not count as connections in the filter above.
    if show_users:
        drawn_ids = {node["data"]["id"] for node in nodes}
        user_nodes, user_edges = _get_user_elements(
            [document for document in all_documents if document["item_id"] in drawn_ids]
        )
        nodes.extend(user_nodes)
        edges.extend(user_edges)

    return (jsonify(status="success", nodes=nodes, edges=edges), 200)
