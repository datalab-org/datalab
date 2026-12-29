import datetime
from functools import wraps
from hashlib import sha512
from typing import Any

from bson import ObjectId
from flask import g, request
from flask_login import current_user
from werkzeug.exceptions import BadRequest, Forbidden, Unauthorized

from pydatalab.config import CONFIG
from pydatalab.logger import LOGGER
from pydatalab.login import UserRole
from pydatalab.models.people import AccountStatus
from pydatalab.models.utils import BaseModel, PyObjectId
from pydatalab.mongo import flask_mongo, get_database

PUBLIC_USER_ID = ObjectId(24 * "0")

INVENTORY_TYPES = ("equipment", "starting_materials")
"""Inventory-like item types that are shared across the deployment rather than owned by creators.
These items are readable and editable by all users, unless they have been restricted to specific
groups, in which case only members of those groups can access them.
"""


class Key(BaseModel):
    user: PyObjectId
    """id that the object belongs to"""

    created_at: "datetime.datetime"
    """date that the object was created"""

    expires_at: "datetime.datetime|None"
    """date that the object expires"""

    version: int
    """version of the key"""


class AccessToken(Key):
    refcode: str
    """The reference code of the access key"""

    active: bool
    """whether the access key is active"""

    type: str = "access_token"
    """the type of access key"""

    token: str
    """The hash of the access token"""


class ApiKey(Key):
    name: str
    """The name of the API key"""

    digest: str
    """The hash of the API key"""

    type: str = "api_key"
    """The type of the API key"""

    hash: str
    """The hash of the token"""


def active_users_or_get_only(func):
    """Decorator to ensure that only active user accounts can access the route,
    unless it is a GET-route, in which case deactivated accounts can also access it.
    Now also allows read access with valid access tokens.
    """

    @wraps(func)
    def wrapped_route(*args, **kwargs):
        access_token = request.args.get("at")
        refcode = kwargs.get("refcode")

        if not refcode and access_token:
            path_parts = request.path.strip("/").split("/")
            if len(path_parts) >= 2 and path_parts[0] == "items":
                refcode = path_parts[1]

        # Access tokens only ever grant read access, so cannot replace an active account for writes
        if access_token and refcode and request.method in ("OPTIONS", "GET", "HEAD"):
            token_valid = check_access_token(refcode, access_token)
            if token_valid:
                return func(*args, **kwargs)

        if (
            current_user.is_authenticated
            and (
                current_user.account_status == AccountStatus.ACTIVE
                or request.method in ("OPTIONS", "GET")
            )
        ) or request.method in ("OPTIONS",):
            return func(*args, **kwargs)

        raise Unauthorized("Unauthorized")

    return wrapped_route


def access_token_or_active_users(func):
    """Decorator that checks for access tokens first, then falls back to normal authentication.
    If an access token is provided but invalid, the request is rejected regardless of normal permissions.
    """

    @wraps(func)
    def wrapped_route(*args, **kwargs):
        access_token = request.args.get("at")
        refcode = kwargs.get("refcode")

        if not refcode and access_token:
            path_parts = request.path.strip("/").split("/")
            if len(path_parts) >= 2 and path_parts[0] == "items":
                refcode = path_parts[1]

        if access_token:
            if refcode and check_access_token(refcode, access_token):
                return func(*args, elevate_permissions=True, **kwargs)
            else:
                raise Unauthorized("Invalid access token")

        if (
            current_user.is_authenticated
            and (
                current_user.account_status == AccountStatus.ACTIVE
                or request.method in ("OPTIONS", "GET")
            )
        ) or request.method in ("OPTIONS",):
            return func(*args, elevate_permissions=False, **kwargs)

        raise Unauthorized("Unauthorized")

    return wrapped_route


def admin_only(func):
    """Decorator to ensure that only admin user accounts can access a route."""

    @wraps(func)
    def wrapped_route(*args, **kwargs):
        if (
            current_user.is_authenticated
            and current_user.role == UserRole.ADMIN
            and current_user.account_status == AccountStatus.ACTIVE
        ) or request.method in ("OPTIONS",):
            return func(*args, **kwargs)

        if not current_user.is_authenticated:
            raise Unauthorized("Unauthorized")

        raise Forbidden("Insufficient privileges")

    return wrapped_route


def authenticate(authentication_error):
    """Decorator to ensure the client is authenticated"""

    def function_wrap(func):
        @wraps(func)
        def wrapped_route(*args, **kwargs):
            # current_user must be accessed to regenerate the api_key_session
            if not current_user.is_authenticated:
                raise Unauthorized(authentication_error)
            else:
                return func(*args, **kwargs)

        return wrapped_route

    return function_wrap


def exclude_api_key(func):
    """Decorator to ensure that ensures client using api keys cannot access a route"""

    @wraps(func)
    def wrapped_route(*args, **kwargs):
        if getattr(g, "api_key_session", True):
            raise Forbidden("You are not allowed to access this resource.")
        else:
            return func(*args, **kwargs)

    return wrapped_route


def check_access_token(refcode: str, token: str | None = None) -> bool:
    """Check whether the provided access token exists in the get_database
    and corresponds to the relevant refcode.

    Returns:
        Whether or not the token can read the item.

    """

    if not token or not refcode:
        return False

    try:
        if len(refcode.split(":")) != 2:
            refcode = f"{CONFIG.IDENTIFIER_PREFIX}:{refcode}"

        token_hash = sha512(token.encode("utf-8")).hexdigest()

        access_token_doc = flask_mongo.db.api_keys.find_one(
            {"token": token_hash, "refcode": refcode, "active": True, "type": "access_token"}
        )

        if access_token_doc and access_token_doc["expires_at"] is not None:
            raise NotImplementedError("Token expiration is not yet implemented")

        return bool(access_token_doc)

    except Exception:
        return False


def _get_base_permissions(
    user_only: bool = True, deleting: bool = False, elevate_permissions: bool = False
) -> dict[str, Any]:
    """Build the MongoDB permission filter without collection-inheritance —
    i.e., based purely on `creator_ids`/`group_ids` and the various admin/
    testing/access-token short-circuits.
    """
    # Super-user mode for admins: only activates on GET with ?sudo=1
    # For non-GET methods, admins always have full access
    if (
        current_user.is_authenticated
        and current_user.person is not None
        and current_user.account_status == AccountStatus.ACTIVE
        and current_user.role == UserRole.ADMIN
    ):
        # Non-GET methods: admin always has full access
        if request.method != "GET":
            return {}
        # GET methods: require ?sudo=1 for full access
        if request.args.get("sudo") == "1":
            return {}
        # Otherwise: treat admin as normal user (fall through)

    if elevate_permissions:
        LOGGER.warning(
            "Permissions check with elevated permissions, likely due to access token usage"
        )
        return {}

    no_group_perm = {
        "$or": [
            {"group_ids": {"$size": 0}},
            {"group_ids": {"$exists": False}},
        ]
    }

    # Items with no creators are public, unless they have been restricted to specific groups
    null_perm = {
        "$and": [
            {
                "$or": [
                    {"creator_ids": {"$size": 0}},
                    {"creator_ids": {"$in": [PUBLIC_USER_ID]}},
                    {"creator_ids": {"$exists": False}},
                ]
            },
            no_group_perm,
        ]
    }
    if current_user.is_authenticated and current_user.person is not None:
        # Group memberships and management relationships only grant access to active accounts;
        # they are retained (rather than removed) on deactivation so that access is restored
        # if the account is reactivated
        is_active = current_user.account_status == AccountStatus.ACTIVE

        # find managed users under the given user (can later be expanded to groups)
        managed_users: list = []
        if is_active:
            managed_users = list(
                get_database().users.find(
                    {"managers": {"$in": [current_user.person.immutable_id]}},
                    projection={"_id": 1},
                )
            )
        if managed_users:
            managed_users = [u["_id"] for u in managed_users]
            LOGGER.debug("Found managed users %s for user %s", managed_users, current_user.person)

        # Create user permissions conditions related to their ownership of items and managed users
        user_perm_conditions = [
            {"creator_ids": {"$in": [current_user.person.immutable_id] + managed_users}}
        ]

        user_group_ids = []
        if current_user.person.groups and is_active:
            user_group_ids = [group.immutable_id for group in current_user.person.groups]

        # If we are not restricting to user-only (i.e., writes, deletes), then also add group-based permissions
        if not user_only and user_group_ids:
            group_perm_conditions = {"group_ids": {"$in": user_group_ids}}
            user_perm_conditions.append(group_perm_conditions)

        user_perm: dict[str, Any] = {"$or": user_perm_conditions}

        # Inventory items are a special case that are readable and editable by their groups
        # (rather than just their creators), or by anyone if they have not been restricted to
        # any groups, regardless of whether they have creators (e.g., equipment maintainers)
        inventory_perm = {
            "type": {"$in": list(INVENTORY_TYPES)},
            "$or": [*no_group_perm["$or"], {"group_ids": {"$in": user_group_ids}}],
        }

        if user_only:
            # If we are trying to delete, then make sure they cannot delete items that do not match their user
            if deleting:
                return user_perm

            return {"$or": [user_perm, inventory_perm]}

        return {"$or": [user_perm, null_perm, inventory_perm]}

    elif user_only:
        return {"_id": -1}

    return null_perm


def can_assign_groups(group_ids: list[ObjectId]) -> bool:
    """Whether the current user can restrict an inventory item to the given groups,
    i.e., whether they are an admin or a member of all of the groups.
    """
    if not group_ids:
        return True

    if not current_user.is_authenticated or current_user.person is None:
        return False

    if current_user.role == UserRole.ADMIN:
        return True

    user_group_ids = {group.immutable_id for group in current_user.person.groups or []}
    return set(group_ids) <= user_group_ids


def _get_item_editor_ids(
    item_type: str, creator_ids: list[ObjectId], group_ids: list[ObjectId]
) -> set[ObjectId] | None:
    """Return the IDs of all users that could edit an item with the given type and
    permissions, or `None` if every user could.

    The status of each account is ignored, as deactivated accounts can be reactivated.

    """
    is_inventory = item_type in INVENTORY_TYPES
    if is_inventory and not group_ids:
        return None

    db = get_database()
    editor_ids = set(creator_ids)
    editor_ids.update(db.users.distinct("managers", {"_id": {"$in": creator_ids}}))
    editor_ids.update(db.roles.distinct("_id", {"role": UserRole.ADMIN}))
    if is_inventory:
        editor_ids.update(db.users.distinct("_id", {"groups.immutable_id": {"$in": group_ids}}))

    return editor_ids


def find_collections_without_editors(
    item: dict[str, Any], creator_ids: list[ObjectId], group_ids: list[ObjectId]
) -> list[ObjectId]:
    """Find the collections that an item should be removed from when its permissions change.

    Items inherit read access from their collections, so a user who can no longer edit an
    item should not be able to keep reading and sharing it via their own collection.
    These are the collections where at least one creator can edit the item with its current
    permissions, but none could with the new ones. Any other collections are left alone, e.g.,
    those that an admin added the item to on behalf of somebody else.

    Parameters:
        item: The current item, including its `type`, `creator_ids`, `group_ids` and `relationships`.
        creator_ids: The new creators of the item.
        group_ids: The new groups of the item.

    Returns:
        The database IDs of the collections.

    """
    collection_ids = [
        rel["immutable_id"]
        for rel in item.get("relationships") or []
        if rel.get("type") == "collections"
    ]
    if not collection_ids:
        return []

    old_editor_ids = _get_item_editor_ids(
        item["type"], item.get("creator_ids") or [], item.get("group_ids") or []
    )
    new_editor_ids = _get_item_editor_ids(item["type"], creator_ids, group_ids)

    def has_editor(collection: dict[str, Any], editor_ids: set[ObjectId] | None) -> bool:
        return editor_ids is None or bool(editor_ids & set(collection.get("creator_ids") or []))

    return [
        collection["_id"]
        for collection in get_database().collections.find(
            {"_id": {"$in": collection_ids}}, {"creator_ids": 1}
        )
        if has_editor(collection, old_editor_ids) and not has_editor(collection, new_editor_ids)
    ]


def check_creators_exist(
    creator_ids: list[ObjectId], current_creator_ids: list[ObjectId] | None = None
) -> None:
    """Check that all of the given creator IDs belong to users in the database.

    Deleted users cannot be newly added as creators, but any that are already present
    (in `current_creator_ids`) can be kept.

    Raises:
        BadRequest: If any of the IDs do not match a user.

    """
    if not creator_ids:
        return

    found_creator_ids = flask_mongo.db.users.distinct(
        "_id",
        {
            "_id": {"$in": creator_ids},
            "$or": [
                {"account_status": {"$ne": AccountStatus.DELETED}},
                {"_id": {"$in": current_creator_ids or []}},
            ],
        },
    )
    if set(found_creator_ids) != set(creator_ids):
        raise BadRequest("One or more creator IDs not found in the database.")


def get_default_permissions(
    user_only: bool = True,
    deleting: bool = False,
    elevate_permissions: bool = False,
    inherit_from_collections: bool = True,
) -> dict[str, Any]:
    """Return the MongoDB query terms corresponding to the current user.

    Will return open permissions if the current user is registered as an admin and has opted into super-user
    mode via `?sudo=1` (for GET requests) or is performing a write operation.

    For read paths (`user_only=False`), the filter is by default widened to
    include any document whose `relationships` link it to a collection the
    current user can read — i.e., items inherit read access from collections
    they are members of. Write paths (`user_only=True`) never inherit;
    collection membership grants read but not edit/delete on member items.

    Parameters:
        user_only: Whether to exclude items that also have no attached user (`False`),
            i.e., public items. This should be set to `False` when reading (and wanting
            to return public items), but left as `True` when modifying or removing items.
        elevate_permissions: Whether to elevate this query's permissions, i.e., in the case
            that an item-specific access token has been provided elsewhere.
        inherit_from_collections: Whether read access should be inherited from
            collections the user can read. Set this to `False` for endpoints
            that should only show items the user directly owns or is a member
            of (e.g., a "My samples" listing) — the user can still discover
            collection-shared items by navigating into the collection. Has
            no effect when `user_only=True`.

    """
    base = _get_base_permissions(
        user_only=user_only, deleting=deleting, elevate_permissions=elevate_permissions
    )
    # Inheritance is read-only, and unnecessary when the base already
    # short-circuits to a fully-open or fully-closed filter.
    if user_only or not inherit_from_collections or base == {} or base == {"_id": -1}:
        return base

    collection_ids = [
        doc["_id"]
        for doc in flask_mongo.db.collections.find(
            _get_base_permissions(user_only=False), {"_id": 1}
        )
    ]
    if not collection_ids:
        return base

    inheritance = {
        "relationships": {
            "$elemMatch": {"type": "collections", "immutable_id": {"$in": collection_ids}}
        }
    }

    if "$or" in base and len(base) == 1:
        return {"$or": [*base["$or"], inheritance]}
    return {"$or": [base, inheritance]}
