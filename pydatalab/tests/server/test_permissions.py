"""A set of non-exhaustive tests for user permissions in different scenarios."""

from hashlib import sha512
from io import BytesIO

import pytest
from bson import ObjectId


def test_unverified_user_permissions(unverified_client):
    """Test permissions for an unverified user."""
    client = unverified_client
    response = client.get("/samples/")
    assert response.status_code == 200

    response = client.post("/new-sample/", json={"type": "samples", "item_id": "test"})
    assert response.status_code == 401

    response = client.get("/starting-materials/")
    assert response.status_code == 200


def test_deactivated_user_permissions(deactivated_client):
    """Test permissions for a deactivated user."""
    client = deactivated_client
    response = client.get("/samples/")
    assert response.status_code == 200

    response = client.post("/new-sample/", json={"type": "samples", "item_id": "test"})
    assert response.status_code == 401

    response = client.get("/starting-materials/")
    assert response.status_code == 200


def test_unauthenticated_user_permissions(unauthenticated_client):
    """Test permissions for an unauthenticated user."""
    client = unauthenticated_client
    response = client.get("/samples/")
    assert response.status_code == 401

    response = client.post("/new-sample/", json={"type": "samples", "item_id": "test"})
    assert response.status_code == 401

    response = client.get("/starting-materials/")
    assert response.status_code == 401


def test_basic_permissions_update(admin_client, admin_user_id, client, user_id, another_client):
    """Test that an admin can share an item with a normal user."""

    response = admin_client.post(
        "/new-sample/", json={"type": "samples", "item_id": "test-admin-sample"}
    )
    assert response.status_code == 201

    response = admin_client.get("/get-item-data/test-admin-sample")
    assert response.status_code == 200
    refcode = response.json["item_data"]["refcode"]

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 404

    # Add normal user to the item
    response = admin_client.patch(
        f"/items/{refcode}/permissions", json={"creators": [{"immutable_id": str(user_id)}]}
    )
    assert response.status_code == 200

    # Check that they can now see it
    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200

    # Check that they cannot remove themselves/the admin from the creators
    client.patch(f"/items/{refcode}/permissions", json={"creators": []})
    assert response.status_code == 200

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200

    # Check that the admin can remove the user from the permissions
    response = admin_client.patch(
        f"/items/{refcode}/permissions", json={"creators": [{"immutable_id": str(admin_user_id)}]}
    )
    assert response.status_code == 200

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 404

    # but that the admin still remains the creator
    response = admin_client.get(f"/items/{refcode}")
    assert response.status_code == 200


def test_access_token_permissions(client, unauthenticated_client, admin_client, database):
    response = client.post("/new-sample/", json={"type": "samples", "item_id": "private-sample"})
    assert response.status_code == 201
    response = response.json

    refcode = response["sample_list_entry"]["refcode"]
    assert refcode

    response = client.post(f"/items/{refcode}/issue-access-token")
    response = response.json
    assert response["status"] == "success"
    token = response["token"]
    assert token

    response = unauthenticated_client.get(f"/items/{refcode}")
    assert response.status_code == 401

    response = unauthenticated_client.get(f"/items/{refcode}?at={token}")
    assert response.status_code == 200

    response = unauthenticated_client.get(f"/items/{refcode}?at={token}123")
    assert response.status_code == 401

    # Admin needs ?sudo=1 to see another user's item
    response = admin_client.get(f"/items/{refcode}")
    assert response.status_code == 404

    response = admin_client.get(f"/items/{refcode}?sudo=1")
    assert response.status_code == 200

    response = admin_client.get(f"/items/{refcode}?at={token}")
    assert response.status_code == 200

    database.api_keys.delete_many({"type": "access_token"})

    response = admin_client.get(f"/items/{refcode}?at={token}")
    assert response.status_code == 401

    response = client.get(f"/items/{refcode}?at={token}")
    assert response.status_code == 401

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200

    response = unauthenticated_client.get(f"/items/{refcode}?at={token}")
    assert response.status_code == 401


def test_manager_permissions(
    admin_client, client, another_client, user_id, another_user_id, real_mongo_client
):
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "private-sample-with-manager"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    # Add manager to the original user
    response = admin_client.patch(
        f"/users/{user_id}/managers", json={"managers": [str(another_user_id)]}
    )
    assert response.status_code == 200

    # Manager gets read access
    assert client.get(f"/items/{refcode}").status_code == 200

    # Manager gets read access
    assert another_client.get(f"/items/{refcode}").status_code == 200

    # Manager also gets write access
    assert (
        another_client.post(
            "/save-item/",
            json={"item_id": "private-sample-with-manager", "data": {"description": "set"}},
        ).status_code
        == 200
    )

    # Remove manager from the original user
    response = admin_client.patch(f"/users/{user_id}/managers", json={"managers": []})
    assert response.status_code == 200

    # Also removes read access
    assert another_client.get(f"/items/{refcode}").status_code == 404


def test_group_permissions(client, another_client, user_id, another_user_id, group_id):
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "private-sample-in-a-group"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.patch(
        f"/items/{refcode}/permissions",
        json={"groups": [{"immutable_id": str(group_id)}]},
    )

    # Group membership gives read access
    assert another_client.get(f"/items/{refcode}").status_code == 200

    # But not write access, which returns 404 Not Found as the user cannot "see" the item
    assert (
        another_client.post(
            "/save-item/", json={"item_id": "private-sample-in-a-group", "data": {"group_ids": []}}
        ).status_code
        == 404
    )
    # Removing the group removes access
    response = client.patch(
        f"/items/{refcode}/permissions",
        json={"groups": []},
    )

    assert response.status_code == 200

    # Also removes read access
    assert another_client.get(f"/items/{refcode}").status_code == 404


def test_deactivated_user_loses_group_access(
    client, another_client, deactivated_client, database, deactivated_user_id, group_id
):
    """Deactivated accounts keep their group memberships (so they can be reactivated), but
    those memberships no longer grant read access to group-shared or group-restricted items."""
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "sample-shared-with-deactivated-group"}
    )
    assert response.status_code == 201
    sample_refcode = response.json["sample_list_entry"]["refcode"]
    response = client.patch(
        f"/items/{sample_refcode}/permissions",
        json={"groups": [{"immutable_id": str(group_id)}]},
    )
    assert response.status_code == 200

    response = client.post(
        "/new-sample/",
        json={
            "type": "equipment",
            "item_id": "equipment-of-deactivated-group",
            "groups": [{"immutable_id": str(group_id)}],
        },
    )
    assert response.status_code == 201
    equipment_refcode = response.json["sample_list_entry"]["refcode"]

    database.users.update_one(
        {"_id": deactivated_user_id}, {"$set": {"groups": [{"immutable_id": group_id}]}}
    )
    try:
        for refcode in (sample_refcode, equipment_refcode):
            # Active group members can still read the items
            assert another_client.get(f"/items/{refcode}").status_code == 200
            # but the deactivated group member cannot
            assert deactivated_client.get(f"/items/{refcode}").status_code == 404

        # Reactivating the account restores access via the retained membership
        database.users.update_one(
            {"_id": deactivated_user_id}, {"$set": {"account_status": "active"}}
        )
        for refcode in (sample_refcode, equipment_refcode):
            assert deactivated_client.get(f"/items/{refcode}").status_code == 200
    finally:
        database.users.update_one(
            {"_id": deactivated_user_id},
            {"$set": {"account_status": "deactivated"}, "$unset": {"groups": ""}},
        )


def test_deactivated_manager_loses_managed_access(
    another_client, deactivated_client, database, deactivated_user_id, another_user_id
):
    """Deactivated accounts keep their management relationships (so they can be reactivated),
    but no longer get read access to the items of the users they manage."""
    response = another_client.post(
        "/new-sample/", json={"type": "samples", "item_id": "sample-of-managed-user"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    database.users.update_one(
        {"_id": another_user_id}, {"$addToSet": {"managers": deactivated_user_id}}
    )
    try:
        assert deactivated_client.get(f"/items/{refcode}").status_code == 404

        # Reactivating the account restores access via the retained relationship
        database.users.update_one(
            {"_id": deactivated_user_id}, {"$set": {"account_status": "active"}}
        )
        assert deactivated_client.get(f"/items/{refcode}").status_code == 200
    finally:
        database.users.update_one(
            {"_id": deactivated_user_id}, {"$set": {"account_status": "deactivated"}}
        )
        database.users.update_one(
            {"_id": another_user_id}, {"$pull": {"managers": deactivated_user_id}}
        )


def test_group_restricted_inventory(client, another_client, unverified_client, group_id):
    """Inventory items are open to all by default, but can be restricted to groups,
    in which case group members can both read and edit them, and others cannot see them."""
    for item_type, list_endpoint in (
        ("starting_materials", "/starting-materials/"),
        ("equipment", "/equipment/"),
    ):
        item_id = f"group-restricted-{item_type}"
        response = client.post(
            "/new-sample/",
            json={
                "type": item_type,
                "item_id": item_id,
                "groups": [{"immutable_id": str(group_id)}],
            },
        )
        assert response.status_code == 201, response.json
        refcode = response.json["sample_list_entry"]["refcode"]

        # Other group members can read and edit
        assert another_client.get(f"/items/{refcode}").status_code == 200
        response = another_client.post(
            "/save-item/", json={"item_id": item_id, "data": {"name": "edited by group member"}}
        )
        assert response.status_code == 200, response.json

        # Users outside the group cannot see the item at all
        assert unverified_client.get(f"/items/{refcode}").status_code == 404
        response = unverified_client.get(list_endpoint)
        assert response.status_code == 200
        assert item_id not in {item["item_id"] for item in response.json["items"]}

        # Removing the groups opens the item back up to everyone
        response = another_client.patch(f"/items/{refcode}/permissions", json={"groups": []})
        assert response.status_code == 200, response.json
        assert unverified_client.get(f"/items/{refcode}").status_code == 200
        response = unverified_client.get(list_endpoint)
        assert item_id in {item["item_id"] for item in response.json["items"]}


def test_ungrouped_inventory_error(client, group_id, monkeypatch):
    """When `UNGROUPED_INVENTORY` is set to "error", inventory items must be created
    with at least one group, and cannot have all their groups removed."""
    from pydatalab.config import CONFIG

    monkeypatch.setattr(CONFIG, "UNGROUPED_INVENTORY", "error")

    response = client.post(
        "/new-sample/", json={"type": "equipment", "item_id": "ungrouped-equipment"}
    )
    assert response.status_code == 400

    response = client.post(
        "/new-sample/",
        json={
            "type": "equipment",
            "item_id": "grouped-equipment",
            "groups": [{"immutable_id": str(group_id)}],
        },
    )
    assert response.status_code == 201, response.json
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.patch(f"/items/{refcode}/permissions", json={"groups": []})
    assert response.status_code == 400

    # Other item types are unaffected
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "ungrouped-sample-in-error-mode"}
    )
    assert response.status_code == 201, response.json


def test_shared_item_connections_to_inaccessible_items(client, another_client, group_id):
    """When an item is shared, connected items that the viewer cannot access should not
    leak their latest data, but their identifiers should still be kept up to date."""

    def _constituent(item_id, name):
        return {"item": {"item_id": item_id, "type": "samples", "name": name}, "quantity": 1}

    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "hidden-parent", "name": "Old name"}
    )
    assert response.status_code == 201, response.json

    response = client.post(
        "/new-sample/",
        json={
            "type": "samples",
            "item_id": "shared-child",
            "synthesis_constituents": [_constituent("hidden-parent", "Old name")],
        },
    )
    assert response.status_code == 201, response.json
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.post(
        "/new-sample/",
        json={
            "type": "samples",
            "item_id": "hidden-grandchild",
            "synthesis_constituents": [_constituent("shared-child", "Shared child")],
        },
    )
    assert response.status_code == 201, response.json

    response = client.patch(
        f"/items/{refcode}/permissions", json={"groups": [{"immutable_id": str(group_id)}]}
    )
    assert response.status_code == 200, response.json

    response = client.post(
        "/save-item/", json={"item_id": "hidden-parent", "data": {"name": "New name"}}
    )
    assert response.status_code == 200, response.json

    # The owner sees the latest data for the constituent and all connected items
    response = client.get("/get-item-data/shared-child")
    assert response.status_code == 200
    assert response.json["item_data"]["synthesis_constituents"][0]["item"]["name"] == "New name"
    assert response.json["child_items"] == ["hidden-grandchild"]

    # The group member only sees the stored data for the inaccessible constituent,
    # with refreshed identifiers, and does not see the inaccessible child item
    response = another_client.get("/get-item-data/shared-child")
    assert response.status_code == 200
    constituent = response.json["item_data"]["synthesis_constituents"][0]["item"]
    assert constituent["name"] == "Old name"
    assert constituent["item_id"] == "hidden-parent"
    assert constituent["refcode"]
    assert response.json["parent_items"] == ["hidden-parent"]
    assert response.json["child_items"] == []


def test_inventory_group_membership(
    client, admin_client, unverified_client, database, user_id, group_id
):
    """Inventory items can only be newly assigned to groups that the user is a member of
    (unless they are an admin), whereas other items can still be shared with any group."""
    from bson import ObjectId

    other_group_id = ObjectId()
    database.groups.insert_one(
        {"_id": other_group_id, "display_name": "Other Group", "group_id": "other-group"}
    )

    response = client.post(
        "/new-sample/",
        json={
            "type": "starting_materials",
            "item_id": "chemical-in-other-group",
            "groups": [{"immutable_id": str(other_group_id)}],
        },
    )
    assert response.status_code == 403

    response = client.post(
        "/new-sample/",
        json={
            "type": "starting_materials",
            "item_id": "chemical-in-own-group",
            "groups": [{"immutable_id": str(group_id)}],
        },
    )
    assert response.status_code == 201, response.json
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.put(
        f"/items/{refcode}/permissions", json={"groups": [{"immutable_id": str(other_group_id)}]}
    )
    assert response.status_code == 403

    # Admins can assign any group, and existing groups can then be kept by other users
    response = admin_client.put(
        f"/items/{refcode}/permissions", json={"groups": [{"immutable_id": str(other_group_id)}]}
    )
    assert response.status_code == 200, response.json
    response = client.patch(
        f"/items/{refcode}/permissions",
        json={"groups": [{"immutable_id": str(group_id)}, {"immutable_id": str(other_group_id)}]},
    )
    assert response.status_code == 200, response.json

    # Samples can still be shared with any group
    response = client.post(
        "/new-sample/",
        json={
            "type": "samples",
            "item_id": "sample-in-other-group",
            "groups": [{"immutable_id": str(other_group_id)}],
        },
    )
    assert response.status_code == 201, response.json

    # Group search can be restricted to the user's own groups
    response = client.get("/search/groups?query=Other")
    assert response.status_code == 200
    assert "other-group" in {g["group_id"] for g in response.json["data"]}
    response = client.get("/search/groups?query=Other&member_only=true")
    assert response.status_code == 200
    assert "other-group" not in {g["group_id"] for g in response.json["data"]}
    response = admin_client.get("/search/groups?query=Other&member_only=true")
    assert "other-group" in {g["group_id"] for g in response.json["data"]}

    # Ungrouped inventory with maintainers (creators) remains accessible to everyone
    response = client.post(
        "/new-sample/",
        json={
            "type": "equipment",
            "item_id": "maintained-equipment",
            "creators": [{"immutable_id": str(user_id)}],
        },
    )
    assert response.status_code == 201, response.json
    maintained_refcode = response.json["sample_list_entry"]["refcode"]
    assert unverified_client.get(f"/items/{maintained_refcode}").status_code == 200


def test_append_permissions_creators(client, another_client, user_id, another_user_id):
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "sample-for-append-test"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    original_creators = response.json["item_data"]["creators"]
    assert len(original_creators) == 1

    response = client.put(
        f"/items/{refcode}/permissions",
        json={"creators": [{"immutable_id": str(another_user_id)}]},
    )
    assert response.status_code == 200

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    updated_creators = response.json["item_data"]["creators"]
    assert len(updated_creators) == 2

    creator_ids = response.json["item_data"]["creator_ids"]
    assert str(user_id) in creator_ids
    assert str(another_user_id) in creator_ids


def test_append_permissions_groups(client, another_client, user_id, another_user_id, group_id):
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "sample-for-group-append-test"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    original_groups = response.json["item_data"].get("groups", [])
    assert len(original_groups) == 0

    response = client.put(
        f"/items/{refcode}/permissions",
        json={"groups": [{"immutable_id": str(group_id)}]},
    )
    assert response.status_code == 200

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    updated_groups = response.json["item_data"]["groups"]
    assert len(updated_groups) == 1

    group_ids = response.json["item_data"]["group_ids"]
    assert str(group_id) in group_ids


def test_append_permissions_no_duplicates(client, another_user_id):
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "sample-for-duplicate-test"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.put(
        f"/items/{refcode}/permissions",
        json={"creators": [{"immutable_id": str(another_user_id)}]},
    )
    assert response.status_code == 200

    response = client.put(
        f"/items/{refcode}/permissions",
        json={"creators": [{"immutable_id": str(another_user_id)}]},
    )
    assert response.status_code == 200
    assert response.json["message"] == "No changes needed"

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    creators = response.json["item_data"]["creators"]
    assert len(creators) == 2


def test_append_permissions_both_creators_and_groups(client, another_user_id, group_id):
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "sample-for-both-append-test"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.put(
        f"/items/{refcode}/permissions",
        json={
            "creators": [{"immutable_id": str(another_user_id)}],
            "groups": [{"immutable_id": str(group_id)}],
        },
    )
    assert response.status_code == 200

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    item_data = response.json["item_data"]
    assert len(item_data["creators"]) == 2
    assert len(item_data["groups"]) == 1


def test_append_permissions_invalid_user(client):
    from bson import ObjectId

    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "sample-for-invalid-user"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    fake_user_id = str(ObjectId())
    response = client.put(
        f"/items/{refcode}/permissions",
        json={"creators": [{"immutable_id": fake_user_id}]},
    )
    assert response.status_code == 400
    assert "not found in the database" in response.json["message"]


def test_patch_vs_put_permissions(client, user_id, another_user_id):
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "sample-for-patch-vs-put"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.put(
        f"/items/{refcode}/permissions",
        json={"creators": [{"immutable_id": str(another_user_id)}]},
    )
    assert response.status_code == 200

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    creators_after_put = response.json["item_data"]["creators"]
    assert len(creators_after_put) == 2

    creator_ids_after_put = response.json["item_data"]["creator_ids"]
    assert str(user_id) in creator_ids_after_put
    assert str(another_user_id) in creator_ids_after_put

    response = client.patch(
        f"/items/{refcode}/permissions",
        json={"creators": [{"immutable_id": str(user_id)}]},
    )
    assert response.status_code == 200

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    creators_after_patch = response.json["item_data"]["creators"]
    assert len(creators_after_patch) == 1

    creator_ids_after_patch = response.json["item_data"]["creator_ids"]
    assert str(user_id) in creator_ids_after_patch
    assert str(another_user_id) not in creator_ids_after_patch


def test_append_permissions_preserves_base_owner(client, another_user_id):
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "sample-for-owner-preservation"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.get(f"/items/{refcode}")
    original_owner_id = response.json["item_data"]["creator_ids"][0]

    response = client.put(
        f"/items/{refcode}/permissions",
        json={"creators": [{"immutable_id": str(another_user_id)}]},
    )
    assert response.status_code == 200

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    creator_ids_after_first_append = response.json["item_data"]["creator_ids"]
    assert len(creator_ids_after_first_append) == 2
    assert creator_ids_after_first_append[0] == original_owner_id

    response = client.put(
        f"/items/{refcode}/permissions",
        json={"creators": [{"immutable_id": str(another_user_id)}]},
    )
    assert response.status_code == 200
    assert response.json["message"] == "No changes needed"

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    creator_ids_final = response.json["item_data"]["creator_ids"]
    assert len(creator_ids_final) == 2
    assert creator_ids_final[0] == original_owner_id


def test_admin_super_user_mode(admin_client, client):
    """Test that admins must opt-in to super-user mode with ?sudo=1 for GET requests.

    - Admin GET without ?sudo=1: should only see own items (not other users' items)
    - Admin GET with ?sudo=1: should see all items
    - Non-admin GET with ?sudo=1: should only see own items (param ignored)
    - Admin non-GET methods: should always have full access (no ?sudo=1 needed)
    """
    # Create a sample as a normal user
    response = client.post("/new-sample/", json={"type": "samples", "item_id": "user-owned-sample"})
    assert response.status_code == 201
    user_refcode = response.json["sample_list_entry"]["refcode"]

    # Create a sample as an admin
    response = admin_client.post(
        "/new-sample/", json={"type": "samples", "item_id": "admin-owned-sample"}
    )
    assert response.status_code == 201
    admin_refcode = response.json["sample_list_entry"]["refcode"]

    # Admin without ?sudo=1 cannot see user's item on GET
    response = admin_client.get(f"/items/{user_refcode}")
    assert response.status_code == 404

    # Admin with ?sudo=1 can see user's item on GET
    response = admin_client.get(f"/items/{user_refcode}?sudo=1")
    assert response.status_code == 200

    # Admin can always see their own item (no ?sudo=1 needed)
    response = admin_client.get(f"/items/{admin_refcode}")
    assert response.status_code == 200

    # Normal user with ?sudo=1 still cannot see admin's item (param ignored for non-admins)
    response = client.get(f"/items/{admin_refcode}?sudo=1")
    assert response.status_code == 404

    # Normal user can see their own item
    response = client.get(f"/items/{user_refcode}")
    assert response.status_code == 200

    # Admin can still PATCH/DELETE user's item without ?sudo=1 (non-GET methods unaffected)
    response = admin_client.patch(f"/items/{user_refcode}/permissions", json={"creators": []})
    assert response.status_code == 200


def test_collection_permissions_update(admin_client, client, user_id, another_client):
    """Admin creates a collection, shares it with a normal user via the
    `/collections/<id>/permissions` endpoint, and verifies that the user can
    then access it (whilst a third user still cannot)."""

    collection_id = "shared-collection"
    response = admin_client.put(
        "/collections",
        json={
            "data": {
                "collection_id": collection_id,
                "title": "Shared collection",
                "type": "collections",
            }
        },
    )
    assert response.status_code == 201, response.json

    # Normal user cannot see it yet
    assert client.get(f"/collections/{collection_id}").status_code == 404
    # And it does not show up in their listing
    listing = client.get("/collections").json["data"]
    assert all(c["collection_id"] != collection_id for c in listing)

    # Admin shares the collection with the normal user
    response = admin_client.patch(
        f"/collections/{collection_id}/permissions",
        json={"creators": [{"immutable_id": str(user_id)}]},
    )
    assert response.status_code == 200, response.json

    # Normal user can now access it
    response = client.get(f"/collections/{collection_id}")
    assert response.status_code == 200, response.json
    assert response.json["data"]["collection_id"] == collection_id

    # And it now appears in their listing
    listing = client.get("/collections").json["data"]
    assert any(c["collection_id"] == collection_id for c in listing)

    # A third user without permission still cannot see it, nor does it show
    # up in their listing
    assert another_client.get(f"/collections/{collection_id}").status_code == 404
    listing = another_client.get("/collections").json["data"]
    assert all(c["collection_id"] != collection_id for c in listing)

    # A non-permitted user cannot grant themselves access
    response = another_client.patch(
        f"/collections/{collection_id}/permissions",
        json={"creators": [{"immutable_id": str(user_id)}]},
    )
    assert response.status_code != 200


def test_collection_create_with_inlined_groups(admin_client, database, group_id):
    """Creating a collection with an inlined `groups` payload (as the frontend
    sends) should populate `group_ids` in the stored document, but should NOT
    persist the inlined `groups` field — that is reserved for the read-time
    `$lookup` join."""

    collection_id = "collection-with-inlined-groups"
    response = admin_client.put(
        "/collections",
        json={
            "data": {
                "collection_id": collection_id,
                "title": "Collection with inlined groups",
                "type": "collections",
                "groups": [{"immutable_id": str(group_id)}],
            }
        },
    )
    assert response.status_code == 201, response.json

    stored = database.collections.find_one({"collection_id": collection_id})
    assert stored is not None
    assert stored.get("group_ids") == [group_id]
    # The inlined `groups` payload from the request must not be persisted —
    # otherwise the read-time $lookup is shadowed by stale data.
    assert "groups" not in stored or stored["groups"] is None


def test_collection_visible_via_group_membership(admin_client, client, another_client, group_id):
    """A collection shared with a group should be visible (both via the
    listing and the detail endpoint) to all members of that group, not just
    direct creators."""

    collection_id = "group-shared-collection"
    response = admin_client.put(
        "/collections",
        json={
            "data": {
                "collection_id": collection_id,
                "title": "Group-shared collection",
                "type": "collections",
                "groups": [{"immutable_id": str(group_id)}],
            }
        },
    )
    assert response.status_code == 201, response.json

    # Both group members can see it on the detail endpoint
    assert client.get(f"/collections/{collection_id}").status_code == 200
    assert another_client.get(f"/collections/{collection_id}").status_code == 200

    # And, crucially, it must show up on the listing endpoint — the listing
    # match must not be constrained to user_only permissions, otherwise
    # group-shared collections never appear.
    for c in (client, another_client):
        listing = c.get("/collections").json["data"]
        assert any(entry["collection_id"] == collection_id for entry in listing), (
            f"group-shared collection missing from /collections listing for {c}"
        )


def test_collection_permissions_update_via_group(admin_client, client, another_client, group_id):
    """Admin creates a collection, then shares it with a group via the
    `/collections/<id>/permissions` endpoint, and verifies that members of
    that group can access it (both detail and listing)."""

    collection_id = "group-shared-via-patch"
    response = admin_client.put(
        "/collections",
        json={
            "data": {
                "collection_id": collection_id,
                "title": "Group-shared via PATCH",
                "type": "collections",
            }
        },
    )
    assert response.status_code == 201, response.json

    # Group members cannot see it yet
    assert client.get(f"/collections/{collection_id}").status_code == 404
    listing = client.get("/collections").json["data"]
    assert all(c["collection_id"] != collection_id for c in listing)

    # Admin shares the collection with the group
    response = admin_client.patch(
        f"/collections/{collection_id}/permissions",
        json={"groups": [{"immutable_id": str(group_id)}]},
    )
    assert response.status_code == 200, response.json

    # Both group members now have access via detail and listing
    for c in (client, another_client):
        response = c.get(f"/collections/{collection_id}")
        assert response.status_code == 200, response.json
        assert response.json["data"]["collection_id"] == collection_id

        listing = c.get("/collections").json["data"]
        assert any(entry["collection_id"] == collection_id for entry in listing)


def test_item_inherits_collection_read_access(admin_client, client, another_client, group_id):
    """An item that is a member of a collection should be readable by anyone
    who can read the collection, even if they are not directly named on the
    item's `creator_ids` / `group_ids`. Write access does NOT inherit."""

    item_id = "inherited-access-sample"
    collection_id = "collection-with-inherited-item"

    response = admin_client.post("/new-sample/", json={"type": "samples", "item_id": item_id})
    assert response.status_code == 201, response.json
    refcode = response.json["sample_list_entry"]["refcode"]

    # Normal users cannot see it before the collection share
    assert client.get(f"/items/{refcode}").status_code == 404
    assert another_client.get(f"/items/{refcode}").status_code == 404

    response = admin_client.put(
        "/collections",
        json={
            "data": {
                "collection_id": collection_id,
                "title": "Collection that grants access",
                "type": "collections",
                "groups": [{"immutable_id": str(group_id)}],
                "starting_members": [{"item_id": item_id}],
            }
        },
    )
    assert response.status_code == 201, response.json

    # Group members can now read the item via inherited access
    for c in (client, another_client):
        response = c.get(f"/items/{refcode}")
        assert response.status_code == 200, response.json
        assert response.json["item_data"]["item_id"] == item_id

    # But the item does NOT show up in their default /samples/ listing —
    # that view is intentionally restricted to items the user directly owns
    # or has been shared on. Collection-shared items are discoverable by
    # navigating into the collection itself.
    for c in (client, another_client):
        listing = c.get("/samples/").json["samples"]
        assert all(entry["item_id"] != item_id for entry in listing), (
            f"inherited item should not appear in default /samples/ listing for {c}"
        )

    # But write access is NOT inherited
    response = client.post(
        "/save-item/", json={"item_id": item_id, "data": {"description": "hijack"}}
    )
    assert response.status_code != 200, response.json

    response = client.post("/delete-sample/", json={"item_id": item_id})
    assert response.status_code != 200, response.json


def test_item_loses_inherited_access_when_removed_from_collection(
    admin_client, client, group_id, database
):
    """Removing an item from a collection should revoke the inherited read access."""

    item_id = "soon-to-be-removed-item"
    collection_id = "collection-revoking-access"

    response = admin_client.post("/new-sample/", json={"type": "samples", "item_id": item_id})
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    response = admin_client.put(
        "/collections",
        json={
            "data": {
                "collection_id": collection_id,
                "title": "Revoking collection",
                "type": "collections",
                "groups": [{"immutable_id": str(group_id)}],
                "starting_members": [{"item_id": item_id}],
            }
        },
    )
    assert response.status_code == 201

    assert client.get(f"/items/{refcode}").status_code == 200

    database.items.update_one(
        {"item_id": item_id},
        {"$pull": {"relationships": {"type": "collections"}}},
    )

    assert client.get(f"/items/{refcode}").status_code == 404


def test_item_loses_inherited_access_when_collection_unshared(admin_client, client, group_id):
    """Revoking the group share on the collection should revoke inherited
    access to its member items."""

    item_id = "item-via-unshared-collection"
    collection_id = "collection-to-unshare"

    response = admin_client.post("/new-sample/", json={"type": "samples", "item_id": item_id})
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    response = admin_client.put(
        "/collections",
        json={
            "data": {
                "collection_id": collection_id,
                "title": "About to be unshared",
                "type": "collections",
                "groups": [{"immutable_id": str(group_id)}],
                "starting_members": [{"item_id": item_id}],
            }
        },
    )
    assert response.status_code == 201

    assert client.get(f"/items/{refcode}").status_code == 200

    response = admin_client.patch(f"/collections/{collection_id}/permissions", json={"groups": []})
    assert response.status_code == 200

    assert client.get(f"/items/{refcode}").status_code == 404


def _create_collection(client, collection_id, item_id):
    response = client.put(
        "/collections",
        json={
            "data": {
                "collection_id": collection_id,
                "title": collection_id,
                "starting_members": [{"item_id": item_id}],
            }
        },
    )
    assert response.status_code == 201, response.json
    assert response.json["data"]["num_items"] == 1


def _collection_members(client, collection_id):
    response = client.get(f"/collections/{collection_id}")
    assert response.status_code == 200, response.json
    return [item["item_id"] for item in response.json["child_items"]]


@pytest.mark.parametrize("item_type", ["starting_materials", "equipment"])
def test_restricting_inventory_removes_it_from_collections_of_others(
    client, another_client, admin_client, database, user_id, another_user_id, item_type
):
    """When an inventory item is restricted to a group, it should be removed from the collections
    of users outside the group, but members of the group can still share it via theirs."""
    group_id = ObjectId()
    database.groups.insert_one(
        {"_id": group_id, "display_name": "Restricted", "group_id": f"restricted-{item_type}"}
    )
    database.users.update_one({"_id": user_id}, {"$push": {"groups": {"immutable_id": group_id}}})

    item_id = f"collected-{item_type}"
    member_collection = f"member-{item_type}"
    outside_collection = f"outside-{item_type}"

    response = client.post("/new-sample/", json={"type": item_type, "item_id": item_id})
    assert response.status_code == 201, response.json
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.post(
        "/upload-file/",
        data={"item_id": item_id, "replace_file": "null", "file": (BytesIO(b"test"), "test.txt")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201, response.json
    file_url = f"/files/{response.json['file_id']}/test.txt"

    def statuses(c):
        return [c.get(url).status_code for url in (f"/items/{refcode}", file_url)]

    _create_collection(client, member_collection, item_id)
    _create_collection(another_client, outside_collection, item_id)
    assert statuses(another_client) == [200, 200]

    response = client.patch(
        f"/items/{refcode}/permissions", json={"groups": [{"immutable_id": str(group_id)}]}
    )
    assert response.status_code == 200, response.json
    assert statuses(client) == [200, 200]
    assert statuses(another_client) == [404, 403]
    assert _collection_members(another_client, outside_collection) == []
    assert _collection_members(client, member_collection) == [item_id]

    # The item cannot be added back by somebody who cannot edit it
    response = another_client.post(
        f"/collections/{outside_collection}", json={"data": {"refcodes": [refcode]}}
    )
    assert response.status_code == 404

    # Members of the group can still choose to share the item via a collection
    response = client.patch(
        f"/collections/{member_collection}/permissions",
        json={"creators": [{"immutable_id": str(i)} for i in (user_id, another_user_id)]},
    )
    assert response.status_code == 200, response.json
    assert statuses(another_client) == [200, 200]
    assert _collection_members(another_client, member_collection) == [item_id]

    database.users.update_one({"_id": user_id}, {"$pull": {"groups": {"immutable_id": group_id}}})


@pytest.mark.parametrize("is_manager", [False, True])
def test_removing_creator_removes_item_from_their_collections(
    client, another_client, admin_client, database, user_id, another_user_id, is_manager
):
    """When a creator is removed from an item, it should also be removed from their collections,
    unless they can still edit it as the manager of another creator."""
    item_id = f"shared-sample-{is_manager}"
    owner_collection = f"owner-{is_manager}"
    other_collection = f"other-{is_manager}"
    admin_collection = f"admin-{is_manager}"
    creators = [{"immutable_id": str(i)} for i in (user_id, another_user_id)]

    response = client.post("/new-sample/", json={"type": "samples", "item_id": item_id})
    assert response.status_code == 201, response.json
    refcode = response.json["sample_list_entry"]["refcode"]
    url = f"/items/{refcode}/permissions"
    assert client.patch(url, json={"creators": creators}).status_code == 200

    _create_collection(client, owner_collection, item_id)
    _create_collection(another_client, other_collection, item_id)
    _create_collection(admin_client, admin_collection, item_id)

    if is_manager:
        database.users.update_one({"_id": user_id}, {"$set": {"managers": [another_user_id]}})

    response = client.patch(url, json={"creators": creators[:1]})
    assert response.status_code == 200, response.json

    assert _collection_members(client, owner_collection) == [item_id]
    assert _collection_members(admin_client, admin_collection) == [item_id]
    assert _collection_members(another_client, other_collection) == ([item_id] * is_manager)
    assert another_client.get(f"/items/{refcode}").status_code == (200 if is_manager else 404)

    database.users.update_one({"_id": user_id}, {"$unset": {"managers": ""}})


def test_unrelated_sharing_changes_keep_collections(
    client, admin_client, another_client, database, user_id, another_user_id, group_id
):
    """Items should stay in a collection whose creators could not edit them in the first place,
    e.g., if they were added by an admin."""
    item_id = "sample-added-by-admin"
    collection_id = "collection-of-non-editor"

    response = client.post("/new-sample/", json={"type": "samples", "item_id": item_id})
    assert response.status_code == 201, response.json
    refcode = response.json["sample_list_entry"]["refcode"]

    response = another_client.put(
        "/collections", json={"data": {"collection_id": collection_id, "title": "Test"}}
    )
    assert response.status_code == 201, response.json
    response = admin_client.post(
        f"/collections/{collection_id}", json={"data": {"refcodes": [refcode]}}
    )
    assert response.status_code == 200, response.json

    for groups in ([{"immutable_id": str(group_id)}], []):
        response = client.patch(f"/items/{refcode}/permissions", json={"groups": groups})
        assert response.status_code == 200, response.json
        assert _collection_members(another_client, collection_id) == [item_id]


def test_copy_from_private_item_requires_read_access(client, another_client, database):
    response = client.post(
        "/new-sample/",
        json={
            "type": "samples",
            "item_id": "copy-permissions-private-source",
            "description": "private source marker",
        },
    )
    assert response.status_code == 201, response.json
    source_refcode = response.json["sample_list_entry"]["refcode"]

    assert another_client.get(f"/items/{source_refcode}").status_code == 404

    response = another_client.post(
        "/new-sample/",
        json={
            "new_sample_data": {"item_id": "copy-permissions-private-target"},
            "copy_from_item_id": "copy-permissions-private-source",
        },
    )

    assert response.status_code == 404, response.json
    assert database.items.find_one({"item_id": "copy-permissions-private-target"}) is None


def test_batch_copy_from_private_item_requires_read_access(client, another_client, database):
    response = client.post(
        "/new-sample/",
        json={
            "type": "samples",
            "item_id": "copy-permissions-private-batch-source",
            "description": "private batch source marker",
        },
    )
    assert response.status_code == 201, response.json

    response = another_client.post(
        "/new-samples/",
        json={
            "new_sample_datas": [{"item_id": "copy-permissions-private-batch-target"}],
            "copy_from_item_ids": ["copy-permissions-private-batch-source"],
        },
    )

    assert response.status_code == 404, response.json
    assert database.items.find_one({"item_id": "copy-permissions-private-batch-target"}) is None


def test_copy_from_group_shared_item_is_allowed(client, another_client, group_id):
    source_description = "group source marker"
    response = client.post(
        "/new-sample/",
        json={
            "type": "samples",
            "item_id": "copy-permissions-group-source",
            "description": source_description,
        },
    )
    assert response.status_code == 201, response.json
    source_refcode = response.json["sample_list_entry"]["refcode"]

    response = client.patch(
        f"/items/{source_refcode}/permissions",
        json={"groups": [{"immutable_id": str(group_id)}]},
    )
    assert response.status_code == 200, response.json
    assert another_client.get(f"/items/{source_refcode}").status_code == 200

    response = another_client.post(
        "/new-sample/",
        json={
            "new_sample_data": {"item_id": "copy-permissions-group-target"},
            "copy_from_item_id": "copy-permissions-group-source",
        },
    )

    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"
    assert response.json["sample_list_entry"]["description"] == source_description


def test_copy_from_collection_shared_item_is_allowed(client, another_client, group_id):
    source_item_id = "copy-permissions-collection-source"
    collection_id = "copy-permissions-collection"
    source_description = "collection source marker"

    response = client.post(
        "/new-sample/",
        json={
            "type": "samples",
            "item_id": source_item_id,
            "description": source_description,
        },
    )
    assert response.status_code == 201, response.json
    source_refcode = response.json["sample_list_entry"]["refcode"]

    response = client.put(
        "/collections",
        json={
            "data": {
                "collection_id": collection_id,
                "title": "Copy permissions collection",
                "type": "collections",
                "groups": [{"immutable_id": str(group_id)}],
                "starting_members": [{"item_id": source_item_id}],
            }
        },
    )
    assert response.status_code == 201, response.json
    assert another_client.get(f"/items/{source_refcode}").status_code == 200

    response = another_client.post(
        "/new-sample/",
        json={
            "new_sample_data": {"item_id": "copy-permissions-collection-target"},
            "copy_from_item_id": source_item_id,
        },
    )

    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"
    assert response.json["sample_list_entry"]["description"] == source_description


def _item_creator_ids(database, refcode):
    return database.items.find_one({"refcode": refcode}, {"creator_ids": 1})["creator_ids"]


def test_empty_creators_cannot_orphan_item(
    client, another_client, unverified_client, user_id, another_user_id, database
):
    """A collaborator sending an empty (or ID-less) creators list must not remove the
    original owner, nor themselves, and so must not make the item public."""
    response = client.post("/new-sample/", json={"type": "samples", "item_id": "orphan-me"})
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.patch(
        f"/items/{refcode}/permissions",
        json={"creators": [{"immutable_id": str(another_user_id)}]},
    )
    assert response.status_code == 200
    assert unverified_client.get(f"/items/{refcode}").status_code == 404

    for creators in ([], [{}], [{"immutable_id": None}]):
        response = another_client.patch(
            f"/items/{refcode}/permissions", json={"creators": creators}
        )
        assert response.status_code == 200, (creators, response.json)

        creator_ids = _item_creator_ids(database, refcode)
        assert creator_ids[0] == user_id, creators
        assert another_user_id in creator_ids, creators

        # The item has not become public
        assert unverified_client.get(f"/items/{refcode}").status_code == 404, creators
        assert client.get(f"/items/{refcode}").status_code == 200
        assert another_client.get(f"/items/{refcode}").status_code == 200

    # The owner sending an empty list keeps themselves as the only creator
    response = client.patch(f"/items/{refcode}/permissions", json={"creators": []})
    assert response.status_code == 200
    assert _item_creator_ids(database, refcode) == [user_id]
    assert another_client.get(f"/items/{refcode}").status_code == 404
    assert unverified_client.get(f"/items/{refcode}").status_code == 404


def test_empty_creators_cannot_orphan_collection(
    client, another_client, unverified_client, user_id, another_user_id, database
):
    """A collaborator sending an empty creators list for a collection must not remove the
    original owner, nor expose the collection and its private items to other users."""
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "private-in-collection"}
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]

    collection_id = "ownership-test"
    response = client.put(
        "/collections",
        json={"data": {"collection_id": collection_id, "title": "Private", "type": "collections"}},
    )
    assert response.status_code == 201, response.json
    response = client.post(f"/collections/{collection_id}", json={"data": {"refcodes": [refcode]}})
    assert response.status_code == 200, response.json

    response = client.patch(
        f"/collections/{collection_id}/permissions",
        json={"creators": [{"immutable_id": str(another_user_id)}]},
    )
    assert response.status_code == 200, response.json

    assert unverified_client.get(f"/collections/{collection_id}").status_code == 404
    assert unverified_client.get(f"/items/{refcode}").status_code == 404

    for creators in ([], [{}]):
        response = another_client.patch(
            f"/collections/{collection_id}/permissions", json={"creators": creators}
        )
        assert response.status_code == 200, (creators, response.json)

        creator_ids = database.collections.find_one({"collection_id": collection_id})["creator_ids"]
        assert creator_ids[0] == user_id, creators
        assert another_user_id in creator_ids, creators

        # Neither the collection nor its member item have become public
        assert unverified_client.get(f"/collections/{collection_id}").status_code == 404
        assert unverified_client.get(f"/items/{refcode}").status_code == 404
        assert client.get(f"/collections/{collection_id}").status_code == 200


def test_empty_creators_on_creatorless_inventory_is_unchanged(client, database):
    """Inventory items are created without creators; an empty creators list must keep
    them that way rather than assigning the requester as a creator."""
    response = client.post(
        "/new-sample/", json={"type": "starting_materials", "item_id": "creatorless-inventory"}
    )
    assert response.status_code == 201, response.json
    refcode = response.json["sample_list_entry"]["refcode"]
    assert _item_creator_ids(database, refcode) == []

    response = client.patch(f"/items/{refcode}/permissions", json={"creators": []})
    assert response.status_code == 200, response.json
    assert _item_creator_ids(database, refcode) == []


def test_invalidate_access_tokens(client, unauthenticated_client, admin_client, database):
    """Check that the chosen token is invalidated when an item has several, and that all of
    them are if none is chosen."""
    response = client.post("/new-sample/", json={"type": "samples", "item_id": "many-tokens"})
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]
    url = f"/items/{refcode}/invalidate-access-token"

    tokens = [client.post(f"/items/{refcode}/issue-access-token").json["token"] for _ in range(4)]

    def statuses():
        return [
            unauthenticated_client.get(f"/items/{refcode}?at={token}").status_code
            for token in tokens
        ]

    def token_id(token):
        hashed = sha512(token.encode("utf-8")).hexdigest()
        return str(database.api_keys.find_one({"token": hashed})["_id"])

    assert statuses() == [200, 200, 200, 200]

    listed = {t["_id"] for t in admin_client.get("/access-tokens").json["tokens"]}
    assert {token_id(token) for token in tokens} <= listed

    assert client.post(url, json={"token_id": token_id(tokens[2])}).status_code == 403
    for bad_id in ("not-an-id", None, "", {"$ne": None}):
        assert admin_client.post(url, json={"token_id": bad_id}).status_code == 400
    assert statuses() == [200, 200, 200, 200]

    assert admin_client.post(url, json={"token_id": token_id(tokens[2])}).status_code == 200
    assert statuses() == [200, 200, 401, 200]
    assert admin_client.post(url, json={"token_id": token_id(tokens[2])}).status_code == 404
    assert statuses() == [200, 200, 401, 200]

    assert admin_client.post(url).status_code == 200
    assert statuses() == [401, 401, 401, 401]


def test_access_token_does_not_allow_writes(
    client,
    deactivated_client,
    unverified_client,
    unauthenticated_client,
    another_client,
    database,
    deactivated_user_id,
    unverified_user_id,
):
    """A valid item access token allows the item to be read, but must not let accounts that
    are not active make changes, even if they are creators of the item."""
    response = client.post("/new-sample/", json={"type": "samples", "item_id": "token-writes"})
    assert response.status_code == 201, response.json
    refcode = response.json["sample_list_entry"]["refcode"]
    database.items.update_one(
        {"refcode": refcode},
        {"$push": {"creator_ids": {"$each": [deactivated_user_id, unverified_user_id]}}},
    )
    token = client.post(f"/items/{refcode}/issue-access-token").json["token"]
    version_id = str(database.item_versions.find_one({"refcode": refcode})["_id"])

    def snapshot():
        return (
            database.items.find_one({"refcode": refcode}),
            list(database.item_versions.find({"refcode": refcode})),
            list(database.api_keys.find({"refcode": refcode})),
        )

    before = snapshot()
    for test_client in (deactivated_client, unverified_client, unauthenticated_client):
        assert test_client.get(f"/items/{refcode}?at={token}").status_code == 200

        for method, route, payload in (
            ("PATCH", "permissions", {"creators": []}),
            ("PUT", "permissions", {"creators": []}),
            ("POST", "issue-access-token", None),
            ("POST", "save-version/", None),
            ("POST", "restore-version/", {"version_id": version_id}),
            ("DELETE", f"versions/{version_id}/", None),
        ):
            url = f"/items/{refcode}/{route}?at={token}"
            response = test_client.open(url, method=method, json=payload)
            assert response.status_code == 401, (method, route, response.json)

    assert snapshot() == before

    # Active users can still write as normal when a token is also present
    response = client.post(f"/items/{refcode}/save-version/?at={token}")
    assert response.status_code == 200, response.json
    # ...but only if they could without it
    response = another_client.post(f"/items/{refcode}/save-version/?at={token}")
    assert response.status_code == 404, response.json


@pytest.mark.parametrize("creator", ["0" * 24, "f" * 24, "deleted"])
def test_unknown_creators_rejected_on_creation(client, database, creator):
    """Creators given when creating an item or collection must be existing users, as they
    must be when updating permissions."""
    from bson import ObjectId

    if creator == "deleted":
        creator_id = ObjectId()
        database.users.insert_one(
            {"_id": creator_id, "display_name": "Deleted User", "account_status": "deleted"}
        )
        creator = str(creator_id)

    name = f"unknown-creator-{creator}"
    for item_type in ("samples", "equipment"):
        response = client.post(
            "/new-sample/",
            json={"type": item_type, "item_id": name, "creators": [{"immutable_id": creator}]},
        )
        assert response.status_code == 400, response.json
        assert "creator IDs not found" in response.json["message"]
    assert database.items.find_one({"item_id": name}) is None

    for key in ("immutable_id", "_id"):
        response = client.put(
            "/collections",
            json={"data": {"collection_id": name, "additional_creators": [{key: creator}]}},
        )
        assert response.status_code == 400, response.json
        assert "creator IDs not found" in response.json["message"]
    assert database.collections.find_one({"collection_id": name}) is None


def test_existing_users_accepted_as_creators_on_creation(
    client, another_client, database, user_id, another_user_id
):
    creators = [{"immutable_id": str(another_user_id)}]
    response = client.post(
        "/new-sample/", json={"type": "samples", "item_id": "two-creators", "creators": creators}
    )
    assert response.status_code == 201, response.json
    assert database.items.find_one({"item_id": "two-creators"})["creator_ids"] == [
        user_id,
        another_user_id,
    ]
    assert another_client.get("/get-item-data/two-creators").status_code == 200

    response = client.put(
        "/collections",
        json={"data": {"collection_id": "two-creators", "additional_creators": creators}},
    )
    assert response.status_code == 201, response.json
    assert another_client.get("/collections/two-creators").status_code == 200


@pytest.mark.parametrize("item_type", ["starting_materials", "equipment"])
@pytest.mark.parametrize("method", ["PATCH", "PUT"])
def test_inventory_creators_only_changed_by_creators_and_admins(
    client,
    another_client,
    admin_client,
    database,
    user_id,
    another_user_id,
    group_id,
    item_type,
    method,
):
    """Inventory can be edited by users who are not creators, but they must not be able to
    change its creators, and so gain the right to delete it or bypass its groups."""
    creatorless, maintained = (f"{name}-{item_type}-{method}" for name in ("none", "maintained"))
    refcodes = {}
    for item_id, creators in (
        (creatorless, []),
        (maintained, [{"immutable_id": str(user_id)}]),
    ):
        response = client.post(
            "/new-sample/", json={"type": item_type, "item_id": item_id, "creators": creators}
        )
        assert response.status_code == 201, response.json
        refcodes[item_id] = response.json["sample_list_entry"]["refcode"]

    def update(test_client, item_id, **payload):
        return test_client.open(
            f"/items/{refcodes[item_id]}/permissions", method=method, json=payload
        )

    self_add = [{"immutable_id": str(another_user_id)}]
    for item_id, creator_ids in ((creatorless, []), (maintained, [user_id])):
        response = update(another_client, item_id, creators=self_add)
        assert response.status_code == 403, response.json
        # The groups must not be changed by a request that is refused
        response = update(
            another_client, item_id, creators=self_add, groups=[{"immutable_id": str(group_id)}]
        )
        assert response.status_code == 403, response.json
        item = database.items.find_one({"item_id": item_id})
        assert item["creator_ids"] == creator_ids
        assert not item.get("group_ids")

        response = another_client.post("/delete-sample/", json={"item_id": item_id})
        assert response.status_code == 404

    # Sending the existing creators back is not a change, and does not add the requester
    response = update(another_client, maintained, creators=[{"immutable_id": str(user_id)}])
    assert response.status_code == 200, response.json
    assert database.items.find_one({"item_id": maintained})["creator_ids"] == [user_id]

    # Existing creators can add others, as can admins if there are no creators yet
    response = update(client, maintained, creators=[{"immutable_id": str(user_id)}, *self_add])
    assert response.status_code == 200, response.json
    assert set(database.items.find_one({"item_id": maintained})["creator_ids"]) == {
        user_id,
        another_user_id,
    }
    response = update(admin_client, creatorless, creators=self_add)
    assert response.status_code == 200, response.json
    assert another_user_id in database.items.find_one({"item_id": creatorless})["creator_ids"]


def test_inventory_groups_updated_alongside_unchanged_creators(client, database, group_id):
    """Users who are not creators can still change the groups of an inventory item when
    sending its creators back unchanged."""
    response = client.post(
        "/new-sample/", json={"type": "equipment", "item_id": "groups-and-creators"}
    )
    assert response.status_code == 201, response.json
    refcode = response.json["sample_list_entry"]["refcode"]

    response = client.patch(
        f"/items/{refcode}/permissions",
        json={"creators": [], "groups": [{"immutable_id": str(group_id)}]},
    )
    assert response.status_code == 200, response.json
    item = database.items.find_one({"refcode": refcode})
    assert item["creator_ids"] == []
    assert [str(g) for g in item["group_ids"]] == [str(group_id)]


@pytest.mark.parametrize("saved_by_removed_user", [True, False])
@pytest.mark.parametrize("route", ["save-item", "restore-version", "save-collection"])
def test_saving_does_not_undo_concurrent_sharing_changes(
    client,
    another_client,
    database,
    user_id,
    another_user_id,
    group_id,
    monkeypatch,
    route,
    saved_by_removed_user,
):
    """If a collaborator is removed whilst a save is in progress, then the save must not restore
    their access, whoever made it."""
    from pydatalab.routes.v0_1 import collections as collection_routes
    from pydatalab.routes.v0_1 import items as item_routes

    name = f"concurrent-{route}-{str(saved_by_removed_user).lower()}"
    shared = {"creator_ids": [user_id, another_user_id], "group_ids": [group_id]}

    if route == "save-collection":
        response = client.put("/collections", json={"data": {"collection_id": name}})
        assert response.status_code == 201
        documents, query = database.collections, {"collection_id": name}
        # Called between loading the collection and writing it back
        module, function = collection_routes, "Collection"
    else:
        response = client.post("/new-sample/", json={"type": "samples", "item_id": name})
        assert response.status_code == 201
        documents, query = database.items, {"item_id": name}
        module = item_routes
        function = "entry_reference_lookup" if route == "save-item" else "apply_protected_fields"

    documents.update_one(query, {"$set": shared})

    saving_client = another_client if saved_by_removed_user else client
    if route == "save-item":
        method, url = saving_client.post, "/save-item/"
        payload = {"item_id": name, "data": {"description": "edited"}}
    elif route == "restore-version":
        refcode = documents.find_one(query)["refcode"]
        assert client.post(f"/items/{refcode}/save-version/").status_code == 200
        version = database.item_versions.find_one({"refcode": refcode}, sort=[("version", -1)])
        method, url = saving_client.post, f"/items/{refcode}/restore-version/"
        payload = {"version_id": str(version["_id"])}
    else:
        method, url = saving_client.patch, f"/collections/{name}"
        payload = {"data": {"title": "edited"}}

    original = getattr(module, function)

    def remove_collaborator_then_continue(*args, **kwargs):
        documents.update_one(query, {"$set": {"creator_ids": [user_id], "group_ids": []}})
        return original(*args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(module, function, remove_collaborator_then_continue)
        response = method(url, json=payload)

    if saved_by_removed_user:
        assert response.status_code in (400, 404)
    else:
        assert response.status_code == 200, response.json

    stored = documents.find_one(query)
    assert stored["creator_ids"] == [user_id]
    assert stored["group_ids"] == []
    assert (stored.get("description") or stored.get("title")) != "edited" or (
        not saved_by_removed_user
    )
