from datetime import datetime
from datetime import timedelta as td
from datetime import timezone as tz

from bson import ObjectId
from flask import Blueprint, jsonify, request
from flask_login import current_user
from pydantic import ValidationError
from werkzeug.exceptions import BadRequest, Conflict, Forbidden, Unauthorized

from pydatalab.logger import LOGGER
from pydatalab.models.people import AccountStatus, IdentityType, Person
from pydatalab.mongo import (
    USERS_FTS_FIELDS,
    build_search_pipeline,
    flask_mongo,
    gravatar_hash_for,
)
from pydatalab.permissions import active_users_or_get_only
from pydatalab.routes.v0_1.auth import (
    _generate_and_store_token,
    _release_unverified_email_claims,
    _send_magic_link_email,
    find_user_with_identity,
)

USERS = Blueprint("users", __name__)


@USERS.before_request
@active_users_or_get_only
def _(): ...


@USERS.route("/users/<user_id>", methods=["PATCH"])
def save_user(user_id):
    request_json = request.get_json()

    display_name: str | None = None
    contact_email: str | None = None
    account_status: str | None = None

    if request_json is not None:
        display_name = request_json.get("display_name", False)
        contact_email = request_json.get("contact_email", False)
        account_status = request_json.get("account_status", None)

    if not current_user.is_authenticated:
        raise Unauthorized("No user authenticated.")

    if current_user.id != user_id and current_user.role != "admin":
        raise Forbidden("Current user not allowed to edit this profile.")

    if account_status is not None and current_user.role != "admin":
        raise Forbidden("Only admins can change the status of an account.")

    if account_status == AccountStatus.DELETED:
        raise BadRequest("Accounts must be deleted via the dedicated admin endpoint.")

    if flask_mongo.db.users.find_one(
        {"_id": ObjectId(user_id), "account_status": AccountStatus.DELETED}, {"_id": 1}
    ):
        raise BadRequest("Deleted accounts cannot be modified.")

    update = {}

    if display_name:
        update["display_name"] = display_name

    if contact_email or contact_email in (None, ""):
        if contact_email in ("", None):
            update["contact_email"] = None
        else:
            update["contact_email"] = contact_email

    if account_status:
        update["account_status"] = account_status

    try:
        _ = Person(**update)
    except ValidationError as e:
        raise BadRequest(f"Invalid user data: {e.errors()}") from e

    if "contact_email" in update or "display_name" in update:
        existing = (
            flask_mongo.db.users.find_one(
                {"_id": ObjectId(user_id)}, {"contact_email": 1, "display_name": 1}
            )
            or {}
        )
        # An unchanged contact email is skipped if already verified; otherwise it is processed
        # again below so that the verification email is re-sent
        if "contact_email" in update and update["contact_email"] == existing.get("contact_email"):
            already_verified = update["contact_email"] is None or flask_mongo.db.users.find_one(
                {
                    "_id": ObjectId(user_id),
                    "identities": {
                        "$elemMatch": {
                            "identity_type": "email",
                            "identifier": update["contact_email"],
                            "verified": True,
                        }
                    },
                },
                {"_id": 1},
            )
            if already_verified:
                update.pop("contact_email")
        update["gravatar_hash"] = gravatar_hash_for(
            update.get("contact_email", existing.get("contact_email")),
            update.get("display_name", existing.get("display_name")),
        )

    trigger_email_verification = False
    if update.get("contact_email"):
        email_identity_match = {"identity_type": "email", "identifier": contact_email}

        # An email that has been verified by another account cannot be claimed; any
        # unverified claims on it by other accounts are released, as they carry no
        # proof of ownership and would otherwise block this one
        owner = find_user_with_identity(contact_email, IdentityType.EMAIL, verified_only=True)
        if owner is not None and str(owner.immutable_id) != user_id:
            raise Conflict("This email address is already in use by another account.")
        _release_unverified_email_claims(contact_email, keep_user_id=user_id)

        # Push the email as a new unverified identity only if the user does not already have it;
        # doing this in a single conditional update avoids duplicates from concurrent requests
        push_result = flask_mongo.db.users.update_one(
            {
                "_id": ObjectId(user_id),
                "account_status": {"$ne": AccountStatus.DELETED},
                "identities": {"$not": {"$elemMatch": email_identity_match}},
            },
            {
                "$push": {
                    "identities": {**email_identity_match, "name": contact_email, "verified": False}
                }
            },
        )
        if push_result.modified_count:
            trigger_email_verification = True
        else:
            # If this did exist, but is not yet verified, also trigger an email
            trigger_email_verification = bool(
                flask_mongo.db.users.find_one(
                    {
                        "_id": ObjectId(user_id),
                        "identities": {"$elemMatch": {**email_identity_match, "verified": False}},
                    }
                )
            )

        if trigger_email_verification:
            token = _generate_and_store_token(
                email=contact_email,
                intent="verify",
                user_id=user_id,
            )
            try:
                _send_magic_link_email(
                    email=contact_email,
                    token=token,
                    purpose="verify",
                )
            except RuntimeError as e:
                trigger_email_verification = False
                LOGGER.critical("Unable to send verification email on this deployment: %s", e)

    if not update:
        return jsonify({"status": "success", "message": "No update to perform."}), 200

    # The account may have been deleted since it was checked above
    update_result = flask_mongo.db.users.update_one(
        {"_id": ObjectId(user_id), "account_status": {"$ne": AccountStatus.DELETED}},
        {"$set": update},
    )

    if update_result.matched_count != 1:
        raise BadRequest("Unable to update user.")

    if trigger_email_verification:
        return (
            jsonify(
                {"message": f"Verification email sent to {contact_email}", "status": "success"}
            ),
            200,
        )

    return (jsonify({"message": "User updated successfully", "status": "success"}), 200)


@USERS.route("/users/<user_id>/activity", methods=["GET"])
@active_users_or_get_only
def get_user_activity(user_id):
    """Get activity data for a specific user (creation dates)."""

    if str(current_user.person.immutable_id) != user_id and current_user.role != "admin":
        raise Forbidden("User not allowed to view this activity.")

    months = int(request.args.get("months", 12))

    start_date = datetime.now(tz=tz.utc) - td(days=30 * months)
    end_date = datetime.now(tz=tz.utc)

    try:
        user_object_id = ObjectId(user_id)
        creator_match = user_object_id
    except Exception:
        creator_match = user_id

    pipeline = [
        {"$match": {"creator_ids": creator_match, "date": {"$gte": start_date, "$lte": end_date}}},
        {
            "$group": {
                "_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$date"}},
                "count": {"$sum": 1},
            }
        },
        {"$sort": {"_id": 1}},
    ]

    activity_data = list(flask_mongo.db.items.aggregate(pipeline))

    result = {date_entry["_id"]: date_entry["count"] for date_entry in activity_data}

    return jsonify({"status": "success", "data": result}), 200


@USERS.route("/search-users/", methods=["GET"])
@USERS.route("/search/users/", methods=["GET"])
def search_users():
    """Perform free text search on users and return the top results.
    GET parameters:
        query: String with the search terms.
        nresults: Maximum number of results (default 100)

    Returns:
        response list of dictionaries containing the matching users in order of
        descending match score.
    """

    query = request.args.get("query", type=str)
    nresults = request.args.get("nresults", default=100, type=int)

    if not query:
        raise BadRequest("No query provided.")

    # Deleted accounts cannot be given access to anything, so are never offered as results
    pipeline = build_search_pipeline(
        query,
        USERS_FTS_FIELDS,
        permissions={"account_status": {"$ne": AccountStatus.DELETED}},
    )
    pipeline.append({"$limit": nresults})
    pipeline.append(
        {
            "$project": {
                "_id": 1,
                "display_name": 1,
                "gravatar_hash": 1,
            }
        }
    )

    cursor = flask_mongo.db.users.aggregate(pipeline)
    return jsonify(
        {"status": "success", "users": [Person(**d).model_dump(mode="json") for d in cursor]}
    ), 200
