"""Tests for item version control endpoints."""

import datetime

import pytest
from bson import ObjectId


@pytest.fixture
def api_sample(client, default_sample_dict):
    """Create the conftest's default sample through the API, and clean it up the same
    way.

    Function-scoped, unlike `insert_default_sample`, because each test needs an item
    with its own version history. Everything downstream observes the item only over
    HTTP, so the tests exercise the paths a real client takes.
    """
    response = client.post("/new-sample/", json=default_sample_dict)
    assert response.status_code == 201
    entry = response.json["sample_list_entry"]

    yield {"item_id": entry["item_id"], "refcode": entry["refcode"].split(":")[1]}

    client.post("/delete-sample/", json={"item_id": entry["item_id"]})


@pytest.fixture
def group_sample(client, group_id):
    """Create a sample through the API that is shared with the conftest's group."""
    response = client.post(
        "/new-sample/",
        json={
            "item_id": "version_group_sample",
            "type": "samples",
            "groups": [{"immutable_id": str(group_id)}],
        },
    )
    assert response.status_code == 201
    entry = response.json["sample_list_entry"]

    yield {"item_id": entry["item_id"], "refcode": entry["refcode"]}

    client.post("/delete-sample/", json={"item_id": entry["item_id"]})


@pytest.fixture
def sample_with_version(client, user_id):
    """Create and insert a sample for version testing."""
    from pydatalab.models import Sample
    from pydatalab.models.utils import generate_unique_refcode
    from pydatalab.mongo import flask_mongo

    refcode = generate_unique_refcode()
    sample = Sample(
        **{
            "item_id": "version_test_sample",
            "name": "Version Test Sample",
            "description": "Initial description",
            "date": "2024-01-01",
            "refcode": refcode,
            "creator_ids": [user_id],
            "version": 1,
            "synthesis_description": "Initial synthesis",
        }
    )
    flask_mongo.db.items.insert_one(sample.model_dump(exclude_unset=False))

    yield sample

    # Cleanup
    flask_mongo.db.items.delete_one({"refcode": refcode})
    flask_mongo.db.item_versions.delete_many({"refcode": refcode})
    flask_mongo.db.version_counters.delete_one({"refcode": refcode})


class TestSaveVersion:
    """Tests for the save_version endpoint."""

    def test_save_version_success(self, client, sample_with_version):
        """Test successfully saving a version."""
        refcode = sample_with_version.refcode.split(":")[1]
        response = client.post(f"/items/{refcode}/save-version/")

        assert response.status_code == 200
        assert response.json["status"] == "success"
        assert "version" in response.json
        assert response.json["version"] == 1

    def test_save_version_multiple_times_with_changes(self, client, sample_with_version):
        """Test that version numbers increment when content actually changes."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        response1 = client.post(f"/items/{refcode}/save-version/")
        assert response1.status_code == 200
        version1 = response1.json["version"]

        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"description": "change 1"}}
        )
        response2 = client.post(f"/items/{refcode}/save-version/")
        assert response2.status_code == 200
        version2 = response2.json["version"]

        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"description": "change 2"}}
        )
        response3 = client.post(f"/items/{refcode}/save-version/")
        assert response3.status_code == 200
        version3 = response3.json["version"]

        assert version2 == version1 + 1
        assert version3 == version2 + 1

    def test_save_version_with_full_refcode(self, client, sample_with_version):
        """Test saving version with full prefixed refcode."""
        refcode = sample_with_version.refcode
        response = client.post(f"/items/{refcode}/save-version/")

        assert response.status_code == 200
        assert response.json["status"] == "success"

    def test_save_version_nonexistent_item(self, client):
        """Test saving version for non-existent item."""
        response = client.post("/items/nonexistent/save-version/")

        assert response.status_code == 404


class TestListVersions:
    """Tests for the list_versions endpoint."""

    def test_list_versions_empty(self, client, sample_with_version):
        """Test listing versions when none exist."""
        refcode = sample_with_version.refcode.split(":")[1]
        response = client.get(f"/items/{refcode}/versions/")

        assert response.status_code == 200
        assert response.json["status"] == "success"
        assert response.json["versions"] == []

    def test_list_versions_after_saves(self, client, sample_with_version):
        """Test listing versions after saving multiple versions with distinct content."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        client.post(f"/items/{refcode}/save-version/")
        flask_mongo.db.items.update_one({"refcode": full_refcode}, {"$set": {"description": "v2"}})
        client.post(f"/items/{refcode}/save-version/")
        flask_mongo.db.items.update_one({"refcode": full_refcode}, {"$set": {"description": "v3"}})
        client.post(f"/items/{refcode}/save-version/")

        response = client.get(f"/items/{refcode}/versions/")
        assert response.json["versions"][0]["creator"]["display_name"] == "Test User"
        assert response.json["versions"][1]["creator"]["display_name"] == "Test User"
        assert response.json["versions"][2]["creator"]["display_name"] == "Test User"

        assert response.status_code == 200
        assert response.json["status"] == "success"
        assert len(response.json["versions"]) == 3

        versions = response.json["versions"]
        assert versions[0]["version"] == 3
        assert versions[1]["version"] == 2
        assert versions[2]["version"] == 1

    def test_list_versions_contains_metadata(self, client, sample_with_version):
        """Test that listed versions contain required metadata."""
        refcode = sample_with_version.refcode.split(":")[1]
        client.post(f"/items/{refcode}/save-version/")

        response = client.get(f"/items/{refcode}/versions/")
        version = response.json["versions"][0]

        assert "_id" in version
        assert "timestamp" in version
        assert "datalab_version" in version
        assert "version" in version
        assert "action" in version

    def test_list_versions_includes_action_field(self, client, sample_with_version):
        """Test that listed versions include the action field."""
        refcode = sample_with_version.refcode.split(":")[1]
        client.post(f"/items/{refcode}/save-version/")

        response = client.get(f"/items/{refcode}/versions/")
        version = response.json["versions"][0]

        # Should include action field in list response
        assert "action" in version
        assert version["action"] == "manual_save"

    def test_list_versions_timestamp_serialized_as_utc(self, client, sample_with_version):
        """Regression test for `CustomJSONEncoder`/`BSONProvider`: `list_versions`
        returns `timestamp` straight from a raw `item_versions` aggregation, with
        no intervening Pydantic validation. `save_version_snapshot` writes a
        tz-aware `datetime.now(tz=utc)` for `timestamp`, but MongoDB has no
        timezone concept -- it stores dates as plain UTC instants -- so pymongo
        (not configured with `tz_aware=True`) always reads dates back as *naive*
        Python datetimes, regardless of what tzinfo was set when they were
        written. The encoder must assume UTC for such naive datetimes before
        calling `.isoformat()`, otherwise the serialized string carries no
        timezone offset and clients (e.g. JS `Date` parsing) misinterpret it as
        local time.
        """

        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        client.post(f"/items/{refcode}/save-version/")

        # Confirm the premise: pymongo hands back a naive datetime for a field
        # that was written as tz-aware, since BSON dates carry no tzinfo.
        raw_version = flask_mongo.db.item_versions.find_one(
            {"refcode": sample_with_version.refcode}
        )
        assert raw_version["timestamp"].tzinfo is None

        response = client.get(f"/items/{refcode}/versions/")
        timestamp = response.json["versions"][0]["timestamp"]

        assert (
            timestamp == raw_version["timestamp"].replace(tzinfo=datetime.timezone.utc).isoformat()
        )


class TestGetVersion:
    """Tests for the get_version endpoint."""

    def test_get_version_success(self, client, sample_with_version):
        """Test successfully retrieving a specific version."""
        refcode = sample_with_version.refcode.split(":")[1]

        # Save a version
        client.post(f"/items/{refcode}/save-version/")

        # List versions to get the version ID
        list_response = client.get(f"/items/{refcode}/versions/")
        version_id = list_response.json["versions"][0]["_id"]

        # Get the specific version
        response = client.get(f"/items/{refcode}/versions/{version_id}/")

        assert response.status_code == 200
        assert response.json["status"] == "success"
        assert response.json["version"]["_id"] == version_id
        assert response.json["version"]["refcode"] == sample_with_version.refcode
        assert "data" in response.json["version"]
        assert response.json["version"]["data"]["name"] == "Version Test Sample"
        assert response.json["version"]["creator"]["display_name"] == "Test User"

    def test_get_version_invalid_id(self, client, sample_with_version):
        """Test getting version with invalid ID format."""
        refcode = sample_with_version.refcode.split(":")[1]
        response = client.get(f"/items/{refcode}/versions/invalid_id/")

        assert response.status_code == 400
        assert response.json["status"] == "error"
        assert "Invalid version_id" in response.json["message"]

    def test_get_version_nonexistent(self, client, sample_with_version):
        """Test getting non-existent version."""
        refcode = sample_with_version.refcode.split(":")[1]
        fake_id = str(ObjectId())
        response = client.get(f"/items/{refcode}/versions/{fake_id}/")

        assert response.status_code == 404


class TestCompareVersions:
    """Tests for the compare_versions endpoint."""

    def test_compare_versions_success(self, client, sample_with_version):
        """Test successfully comparing two versions."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save initial version
        client.post(f"/items/{refcode}/save-version/")

        # Modify the item
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode},
            {"$set": {"description": "Modified description", "version": 2}},
        )

        # Save second version
        client.post(f"/items/{refcode}/save-version/")

        # Get version IDs
        list_response = client.get(f"/items/{refcode}/versions/")
        versions = list_response.json["versions"]
        v1_id = versions[1]["_id"]  # Older version
        v2_id = versions[0]["_id"]  # Newer version

        # Compare versions
        response = client.get(f"/items/{refcode}/compare-versions/?v1={v1_id}&v2={v2_id}")

        assert response.status_code == 200
        assert response.json["status"] == "success"
        assert "diff" in response.json
        assert "v1_version" in response.json
        assert "v2_version" in response.json
        assert response.json["v1_version"] == 1
        assert response.json["v2_version"] == 2

    def test_compare_versions_missing_parameters(self, client, sample_with_version):
        """Test comparing versions with missing parameters."""
        refcode = sample_with_version.refcode.split(":")[1]

        # Missing v2 - request.args.get() returns "" for missing params, which fails ObjectId validation
        response = client.get(f"/items/{refcode}/compare-versions/?v1=some_id")
        assert response.status_code == 400
        assert "Invalid query parameters" in response.json["message"]

        # Missing v1 - same behavior
        response = client.get(f"/items/{refcode}/compare-versions/?v2=some_id")
        assert response.status_code == 400
        assert "Invalid query parameters" in response.json["message"]

    def test_compare_versions_invalid_id(self, client, sample_with_version):
        """Test comparing versions with invalid ID format."""
        refcode = sample_with_version.refcode.split(":")[1]
        response = client.get(f"/items/{refcode}/compare-versions/?v1=invalid&v2=invalid")

        assert response.status_code == 400
        assert "Invalid query parameters" in response.json["message"]

    def test_compare_versions_detects_changes(self, client, sample_with_version):
        """Test that compare_versions properly detects changes using DeepDiff."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save initial version
        client.post(f"/items/{refcode}/save-version/")

        # Make multiple types of changes
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode},
            {
                "$set": {
                    "description": "Changed description",
                    "synthesis_description": "Changed synthesis",
                    "version": 2,
                }
            },
        )

        # Save second version
        client.post(f"/items/{refcode}/save-version/")

        # Compare
        list_response = client.get(f"/items/{refcode}/versions/")
        versions = list_response.json["versions"]
        response = client.get(
            f"/items/{refcode}/compare-versions/?v1={versions[1]['_id']}&v2={versions[0]['_id']}"
        )

        assert response.status_code == 200
        diff = response.json["diff"]

        # DeepDiff should detect the changes
        # The exact structure depends on DeepDiff's output format
        assert diff  # Diff should not be empty


class TestRestoreVersion:
    """Tests for the restore_version endpoint."""

    def test_restore_version_success(self, client, sample_with_version):
        """Test successfully restoring to a previous version."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save initial version
        client.post(f"/items/{refcode}/save-version/")

        # Modify the item
        original_description = sample_with_version.description
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode},
            {"$set": {"description": "Modified description", "version": 2}},
        )

        # Get version ID
        list_response = client.get(f"/items/{refcode}/versions/")
        version_id = list_response.json["versions"][0]["_id"]

        # Restore to the previous version
        response = client.post(
            f"/items/{refcode}/restore-version/", json={"version_id": version_id}
        )

        assert response.status_code == 200
        assert response.json["status"] == "success"
        assert "restored_version" in response.json
        assert "new_version_number" in response.json

        # Verify the item was restored
        item = flask_mongo.db.items.find_one({"refcode": full_refcode})
        assert item["description"] == original_description

    def test_restore_version_creates_snapshot(self, client, sample_with_version):
        """Test that restore creates a version snapshot with restored data."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save version and modify
        client.post(f"/items/{refcode}/save-version/")
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"description": "Modified", "version": 2}}
        )

        # Get version to restore
        list_response = client.get(f"/items/{refcode}/versions/")
        version_id = list_response.json["versions"][0]["_id"]

        # Restore
        client.post(f"/items/{refcode}/restore-version/", json={"version_id": version_id})

        # Check that a restored version snapshot was created
        list_response = client.get(f"/items/{refcode}/versions/")
        versions = list_response.json["versions"]

        # Should have 2 versions now: original save + restored snapshot
        assert len(versions) == 2

    def test_restore_version_protects_fields(self, client, sample_with_version):
        """Test that protected fields are not overwritten during restore."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Get original protected field values
        original_item = flask_mongo.db.items.find_one({"refcode": full_refcode})
        original_refcode = original_item["refcode"]
        original_id = original_item["_id"]

        # Save a version
        client.post(f"/items/{refcode}/save-version/")

        # Modify non-protected field
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"description": "Modified", "version": 2}}
        )

        # Get version and restore
        list_response = client.get(f"/items/{refcode}/versions/")
        version_id = list_response.json["versions"][0]["_id"]
        client.post(f"/items/{refcode}/restore-version/", json={"version_id": version_id})

        # Verify protected fields unchanged
        restored_item = flask_mongo.db.items.find_one({"refcode": full_refcode})
        assert restored_item["refcode"] == original_refcode
        assert restored_item["_id"] == original_id

    def test_restore_version_invalid_type_change(self, client, sample_with_version):
        """Test that restoring fails if type would change."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save a version
        client.post(f"/items/{refcode}/save-version/")

        # Manually change the type in the current item
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"type": "cells", "version": 2}}
        )

        # Try to restore (should fail because old type is "samples")
        list_response = client.get(f"/items/{refcode}/versions/")
        version_id = list_response.json["versions"][0]["_id"]
        response = client.post(
            f"/items/{refcode}/restore-version/", json={"version_id": version_id}
        )

        assert response.status_code == 400
        assert "different type" in response.json["message"].lower()

    def test_restore_version_missing_version_id(self, client, sample_with_version):
        """Test restoring without providing version_id."""
        refcode = sample_with_version.refcode.split(":")[1]
        response = client.post(f"/items/{refcode}/restore-version/", json={})

        assert response.status_code == 400
        assert "Invalid request body" in response.json["message"]

    def test_restore_version_invalid_id(self, client, sample_with_version):
        """Test restoring with invalid version ID."""
        refcode = sample_with_version.refcode.split(":")[1]
        response = client.post(f"/items/{refcode}/restore-version/", json={"version_id": "invalid"})

        assert response.status_code == 400
        assert "Invalid request body" in response.json["message"]

    def test_restore_version_nonexistent(self, client, sample_with_version):
        """Test restoring non-existent version."""
        refcode = sample_with_version.refcode.split(":")[1]
        fake_id = str(ObjectId())
        response = client.post(f"/items/{refcode}/restore-version/", json={"version_id": fake_id})

        assert response.status_code == 404

    def test_restore_version_increments_version_number(self, client, sample_with_version):
        """Test that restore increments the item version number."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save version
        client.post(f"/items/{refcode}/save-version/")

        # Modify
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"description": "Modified", "version": 2}}
        )

        # Restore
        list_response = client.get(f"/items/{refcode}/versions/")
        version_id = list_response.json["versions"][0]["_id"]
        restore_response = client.post(
            f"/items/{refcode}/restore-version/", json={"version_id": version_id}
        )

        new_version = restore_response.json["new_version_number"]

        # Check that item version was updated
        item = flask_mongo.db.items.find_one({"refcode": full_refcode})
        assert item["version"] == new_version
        assert item["version"] > 1


class TestDeleteVersion:
    """Tests for the delete_version endpoint."""

    def test_delete_version_success(self, client, sample_with_version):
        """Test successfully deleting a version."""
        refcode = sample_with_version.refcode.split(":")[1]

        # Save a version
        client.post(f"/items/{refcode}/save-version/")

        # Get version ID
        list_response = client.get(f"/items/{refcode}/versions/")
        version_id = list_response.json["versions"][0]["_id"]

        # Delete the version
        response = client.delete(f"/items/{refcode}/versions/{version_id}/")

        assert response.status_code == 200
        assert response.json["status"] == "success"

        # Verify it's gone
        list_response = client.get(f"/items/{refcode}/versions/")
        assert len(list_response.json["versions"]) == 0

    def test_delete_version_nonexistent(self, client, sample_with_version):
        """Test deleting non-existent version."""
        refcode = sample_with_version.refcode.split(":")[1]
        fake_id = str(ObjectId())
        response = client.delete(f"/items/{refcode}/versions/{fake_id}/")

        assert response.status_code == 404

    def test_delete_version_invalid_id(self, client, sample_with_version):
        """Test deleting with invalid ID format."""
        refcode = sample_with_version.refcode.split(":")[1]
        response = client.delete(f"/items/{refcode}/versions/invalid_id/")

        assert response.status_code == 400
        assert "Invalid version_id" in response.json["message"]


class TestAutoVersioning:
    """Tests for automatic versioning on save_item."""

    def test_save_item_creates_version(self, client, sample_with_version):
        """Test that saving an item automatically creates a version."""

        item_id = sample_with_version.item_id
        refcode_short = sample_with_version.refcode.split(":")[1]

        # Modify and save the item using save-item endpoint
        item_data = sample_with_version.model_dump(exclude_unset=False)
        item_data["description"] = "Updated via save-item"

        response = client.post("/save-item/", json={"item_id": item_id, "data": item_data})

        assert response.status_code == 200

        # Check that a version was created
        list_response = client.get(f"/items/{refcode_short}/versions/")
        assert len(list_response.json["versions"]) >= 1

        # Check that the latest version has action="manual_save"
        latest_version = list_response.json["versions"][0]
        full_version = client.get(f"/items/{refcode_short}/versions/{latest_version['_id']}/").json[
            "version"
        ]
        assert full_version["action"] == "manual_save"

    def test_save_item_increments_version(self, client, sample_with_version):
        """Test that save_item increments the version field only when content changes."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode

        item_data = sample_with_version.model_dump(exclude_unset=False)
        item_data["description"] = "First real change"
        client.post("/save-item/", json={"item_id": sample_with_version.item_id, "data": item_data})

        item = flask_mongo.db.items.find_one({"refcode": refcode})
        version_after_first_save = item["version"]
        assert version_after_first_save == 1

        # A second identical save must not increment again
        client.post("/save-item/", json={"item_id": sample_with_version.item_id, "data": item_data})
        item = flask_mongo.db.items.find_one({"refcode": refcode})
        assert item["version"] == version_after_first_save

        # A third save with a new change must increment
        item_data["description"] = "Second real change"
        client.post("/save-item/", json={"item_id": sample_with_version.item_id, "data": item_data})
        item = flask_mongo.db.items.find_one({"refcode": refcode})
        assert item["version"] == version_after_first_save + 1


class TestActionFields:
    """Tests specifically for validating action field values across different operations."""

    def test_manual_save_version_endpoint_action(self, client, sample_with_version):
        """Test that manual save_version endpoint creates action='manual_save'."""
        refcode = sample_with_version.refcode.split(":")[1]

        # Manually save a version via save-version endpoint
        client.post(f"/items/{refcode}/save-version/")

        # Check the version action in list
        list_response = client.get(f"/items/{refcode}/versions/")
        version = list_response.json["versions"][0]

        assert version["action"] == "manual_save"
        # Manual saves should not have restored_from_version
        assert version.get("restored_from_version") is None

    def test_automated_save_version_endpoint_action(
        self, client, sample_with_version, user_api_key
    ):
        """Test that manual save_version endpoint creates action='manual_save'."""
        refcode = sample_with_version.refcode.split(":")[1]

        # Manually save a version via save-version endpoint
        resp = client.post(
            f"/items/{refcode}/save-version/",
            headers={
                "User-Agent": "Datalab Python API/v1.0",
                "Datalab-Api-Key": user_api_key,
            },
        )
        assert resp.status_code == 200

        # Check the version action in list
        list_response = client.get(f"/items/{refcode}/versions/")
        version = list_response.json["versions"][0]

        assert version["action"] == "agent_save"
        assert version["user_agent"] == "Datalab Python API/v1.0"
        # Manual saves should not have restored_from_version
        assert version.get("restored_from_version") is None

    def test_save_item_endpoint_creates_manual_save_action(self, client, sample_with_version):
        """Test that save_item endpoint creates action='manual_save' (user-triggered save)."""
        refcode_short = sample_with_version.refcode.split(":")[1]

        # Save via save-item endpoint (user clicking save button)
        item_data = sample_with_version.model_dump(exclude_unset=False)
        item_data["description"] = "Updated via save-item"
        client.post("/save-item/", json={"item_id": sample_with_version.item_id, "data": item_data})

        # Check the version action
        list_response = client.get(f"/items/{refcode_short}/versions/")
        version = list_response.json["versions"][0]

        # save_item should create manual_save action (user-triggered)
        assert version["action"] == "manual_save"

    def test_restored_action_and_reference(self, client, sample_with_version):
        """Test that restore creates action='restored' with restored_from_version."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save initial version
        client.post(f"/items/{refcode}/save-version/")

        # Modify
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"description": "Modified", "version": 2}}
        )

        # Get version to restore
        list_response = client.get(f"/items/{refcode}/versions/")
        version_to_restore_id = list_response.json["versions"][0]["_id"]

        # Restore
        client.post(
            f"/items/{refcode}/restore-version/", json={"version_id": version_to_restore_id}
        )

        # Check restored version in list
        list_response = client.get(f"/items/{refcode}/versions/")
        restored_version = list_response.json["versions"][0]

        assert restored_version["action"] == "restored"
        assert restored_version["restored_from_version"] == version_to_restore_id

    def test_restored_version_snapshot_contains_restored_data(self, client, sample_with_version):
        """Test that the version snapshot created by restore contains the restored data, not pre-restore data."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode
        original_description = sample_with_version.description

        # Save initial version
        client.post(f"/items/{refcode}/save-version/")

        # Modify the item
        modified_description = "Modified description"
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"description": modified_description, "version": 2}}
        )

        # Get version to restore from
        list_response = client.get(f"/items/{refcode}/versions/")
        version_to_restore_id = list_response.json["versions"][0]["_id"]

        # Restore
        client.post(
            f"/items/{refcode}/restore-version/", json={"version_id": version_to_restore_id}
        )

        # Get the restored version snapshot
        list_response = client.get(f"/items/{refcode}/versions/")
        restored_version_id = list_response.json["versions"][0]["_id"]

        get_response = client.get(f"/items/{refcode}/versions/{restored_version_id}/")
        restored_snapshot = get_response.json["version"]["data"]

        # The snapshot should contain the RESTORED data (original_description)
        # NOT the pre-restore data (modified_description)
        assert restored_snapshot["description"] == original_description

    def test_action_audit_trail_complete(self, client, sample_with_version):
        """Test complete audit trail with multiple saves and restore."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Manual save via save-version endpoint (v1)
        client.post(f"/items/{refcode}/save-version/")

        # Modify and save via save-item (v2)
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"description": "Second version", "version": 2}}
        )
        item_data = flask_mongo.db.items.find_one({"refcode": full_refcode})
        # Convert ObjectId to string for JSON serialization
        item_data["_id"] = str(item_data["_id"])
        if "immutable_id" in item_data:
            item_data["immutable_id"] = str(item_data["immutable_id"])
        client.post("/save-item/", json={"item_id": sample_with_version.item_id, "data": item_data})

        # Get v1 to restore
        list_response = client.get(f"/items/{refcode}/versions/")
        versions = list_response.json["versions"]
        v1_id = versions[1]["_id"]  # Second in list (sorted desc)

        # Restore to v1 (creates v3)
        client.post(f"/items/{refcode}/restore-version/", json={"version_id": v1_id})

        # Check all versions
        list_response = client.get(f"/items/{refcode}/versions/")
        all_versions = list_response.json["versions"]

        # Should have 3 versions
        assert len(all_versions) == 3

        # v3 (newest): restored
        assert all_versions[0]["action"] == "restored"
        assert all_versions[0]["restored_from_version"] == v1_id

        # v2: manual_save (from save-item)
        assert all_versions[1]["action"] == "manual_save"
        assert all_versions[1].get("restored_from_version") is None

        # v1 (oldest): manual_save (from save-version)
        assert all_versions[2]["action"] == "manual_save"
        assert all_versions[2].get("restored_from_version") is None


class TestNoopVersionDeduplication:
    """Tests that saving without content changes does not create duplicate versions."""

    def test_identical_save_does_not_create_version(self, client, sample_with_version):
        """Saving the same content twice produces only one version snapshot."""
        refcode = sample_with_version.refcode.split(":")[1]

        response1 = client.post(f"/items/{refcode}/save-version/")
        assert response1.status_code == 200
        assert "version" in response1.json

        response2 = client.post(f"/items/{refcode}/save-version/")
        assert response2.status_code == 200
        assert "version" not in response2.json
        assert response2.json["message"] == "No changes detected, version not saved."

        list_response = client.get(f"/items/{refcode}/versions/")
        assert len(list_response.json["versions"]) == 1

    def test_identical_save_does_not_increment_version_counter(self, client, sample_with_version):
        """The version counter on the item must not advance when no snapshot is minted."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        client.post(f"/items/{refcode}/save-version/")
        client.post(f"/items/{refcode}/save-version/")

        counter = flask_mongo.db.version_counters.find_one({"refcode": full_refcode})
        assert counter["counter"] == 1

    def test_save_item_identical_does_not_create_version(self, client, sample_with_version):
        """Calling /save-item/ twice with identical data creates only one version."""
        from pydatalab.mongo import flask_mongo

        item_id = sample_with_version.item_id
        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        item_data = sample_with_version.model_dump(exclude_unset=False)
        item_data["description"] = "A new description"

        client.post("/save-item/", json={"item_id": item_id, "data": item_data})
        client.post("/save-item/", json={"item_id": item_id, "data": item_data})

        list_response = client.get(f"/items/{refcode}/versions/")
        assert len(list_response.json["versions"]) == 1

        item = flask_mongo.db.items.find_one({"refcode": full_refcode})
        assert item["version"] == 1

    def test_save_item_with_change_creates_new_version(self, client, sample_with_version):
        """After an identical no-op save, a real change still creates a new version."""
        from pydatalab.mongo import flask_mongo

        item_id = sample_with_version.item_id
        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        item_data = sample_with_version.model_dump(exclude_unset=False)
        item_data["description"] = "First real change"
        client.post("/save-item/", json={"item_id": item_id, "data": item_data})

        # Identical re-save — should be a no-op
        client.post("/save-item/", json={"item_id": item_id, "data": item_data})

        # Now make a real change
        item_data["description"] = "Second real change"
        client.post("/save-item/", json={"item_id": item_id, "data": item_data})

        list_response = client.get(f"/items/{refcode}/versions/")
        assert len(list_response.json["versions"]) == 2

        item = flask_mongo.db.items.find_one({"refcode": full_refcode})
        assert item["version"] == 2


class TestVersionCounter:
    """Tests for atomic version counter functionality."""

    def test_version_counter_atomic_increment(self, client, sample_with_version):
        """Test that version counter increments atomically for distinct saves."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        version_numbers = []
        for i in range(5):
            flask_mongo.db.items.update_one(
                {"refcode": full_refcode}, {"$set": {"description": f"change {i}"}}
            )
            response = client.post(f"/items/{refcode}/save-version/")
            version_numbers.append(response.json["version"])

        assert version_numbers == [1, 2, 3, 4, 5]

        counter = flask_mongo.db.version_counters.find_one({"refcode": full_refcode})
        assert counter["counter"] == 5

    def test_version_counter_created_on_first_save(self, client, sample_with_version):
        """Test that version counter is created on first save."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Ensure no counter exists
        flask_mongo.db.version_counters.delete_one({"refcode": full_refcode})

        # Save first version
        response = client.post(f"/items/{refcode}/save-version/")
        assert response.json["version"] == 1

        # Check counter was created
        counter = flask_mongo.db.version_counters.find_one({"refcode": full_refcode})
        assert counter is not None
        assert counter["counter"] == 1


class TestPermissions:
    """Tests for version control permissions."""

    def test_restore_requires_write_permission(self, another_client, sample_with_version):
        """Test that restoring requires write permissions on the item."""
        refcode = sample_with_version.refcode.split(":")[1]

        # Save a version with the owner
        # (sample_with_version is created by user_id, another_client uses another_user_id)

        # Try to restore with different user (should fail due to permissions)
        fake_version_id = str(ObjectId())
        response = another_client.post(
            f"/items/{refcode}/restore-version/", json={"version_id": fake_version_id}
        )

        # Should fail because another_client doesn't have access to this item
        assert response.status_code == 404

    def test_save_version_requires_write_permission(
        self, client, another_client, group_sample, user_id
    ):
        """Test that a group member, who can read the item's history, cannot add to it,
        even after editing one of its blocks."""
        from pydatalab.mongo import flask_mongo

        item_id = group_sample["item_id"]
        full_refcode = group_sample["refcode"]
        refcode = full_refcode.split(":")[1]

        # Adding a block puts the live item ahead of its last snapshot, so there is
        # something for a save-version call to record
        response = client.post(
            "/add-data-block/", json={"block_type": "comment", "item_id": item_id, "index": None}
        )
        assert response.status_code == 200
        block_id = response.json["new_block_obj"]["block_id"]

        response = another_client.get(f"/items/{refcode}/versions/")
        assert response.status_code == 200

        item_versions_before = flask_mongo.db.item_versions.count_documents(
            {"refcode": full_refcode}
        )
        block_versions_before = flask_mongo.db.block_versions.count_documents(
            {"block_id": block_id}
        )
        version_field_before = flask_mongo.db.items.find_one({"refcode": full_refcode}).get(
            "version"
        )

        response = another_client.post(f"/items/{refcode}/save-version/")
        assert response.status_code == 404

        # Whether or not the group member may edit the block, they must not be able
        # to commit that edit to the item's history
        another_client.post(
            "/update-block/",
            json={
                "block_data": {
                    "item_id": item_id,
                    "block_id": block_id,
                    "blocktype": "comment",
                    "freeform_comment": "edited by a group member",
                }
            },
        )
        response = another_client.post(f"/items/{refcode}/save-version/")
        assert response.status_code == 404

        assert (
            flask_mongo.db.item_versions.count_documents({"refcode": full_refcode})
            == item_versions_before
        )
        assert (
            flask_mongo.db.block_versions.count_documents({"block_id": block_id})
            == block_versions_before
        )
        assert (
            flask_mongo.db.items.find_one({"refcode": full_refcode}).get("version")
            == version_field_before
        )

        # The pending changes can still be saved by a creator
        response = client.post(f"/items/{refcode}/save-version/")
        assert response.status_code == 200
        assert "version" in response.json
        version = flask_mongo.db.item_versions.find_one(
            {"refcode": full_refcode, "version": response.json["version"]}
        )
        assert version["user_id"] == user_id


class TestEdgeCases:
    """Tests for edge cases and error handling."""

    def test_refcode_with_and_without_prefix(self, client, sample_with_version):
        """Test that endpoints work with both short and full refcodes."""
        from pydatalab.mongo import flask_mongo

        short_refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save first version, then mutate so the second save produces a distinct snapshot
        response1 = client.post(f"/items/{short_refcode}/save-version/")
        assert response1.status_code == 200

        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"description": "changed for prefix test"}}
        )
        response2 = client.post(f"/items/{full_refcode}/save-version/")
        assert response2.status_code == 200

        response3 = client.get(f"/items/{short_refcode}/versions/")
        response4 = client.get(f"/items/{full_refcode}/versions/")

        assert response3.status_code == 200
        assert response4.status_code == 200
        assert len(response3.json["versions"]) == 2
        assert len(response4.json["versions"]) == 2

    def test_version_metadata_complete(self, client, sample_with_version):
        """Test that saved versions contain all required metadata."""
        refcode = sample_with_version.refcode.split(":")[1]

        # Save a version
        client.post(f"/items/{refcode}/save-version/")

        # Get the version
        list_response = client.get(f"/items/{refcode}/versions/")
        version_id = list_response.json["versions"][0]["_id"]
        response = client.get(f"/items/{refcode}/versions/{version_id}/")

        version = response.json["version"]

        # Check all required fields present
        assert "refcode" in version
        assert "version" in version
        assert "timestamp" in version
        assert "action" in version
        assert "datalab_version" in version
        assert "data" in version

    def test_version_snapshot_is_complete(self, client, sample_with_version):
        """Test that version snapshot contains complete item data."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Get current item
        original_item = flask_mongo.db.items.find_one({"refcode": full_refcode})

        # Save version
        client.post(f"/items/{refcode}/save-version/")

        # Get version and check data matches original
        list_response = client.get(f"/items/{refcode}/versions/")
        version_id = list_response.json["versions"][0]["_id"]
        version_response = client.get(f"/items/{refcode}/versions/{version_id}/")

        snapshot = version_response.json["version"]["data"]

        # Key fields should match
        assert snapshot["name"] == original_item["name"]
        assert snapshot["description"] == original_item["description"]
        assert snapshot["item_id"] == original_item["item_id"]
        assert snapshot["refcode"] == original_item["refcode"]

    def test_software_version_is_detected(self, client, sample_with_version):
        """Test that software_version is properly detected and not 'unknown'.

        This is a focused test to make debugging easier if software_version detection fails.
        If this test fails, it indicates a problem with the package version detection mechanism.
        """
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save a version
        client.post(f"/items/{refcode}/save-version/")

        # Get version document directly from database
        version_doc = flask_mongo.db.item_versions.find_one({"refcode": full_refcode})

        # software_version field must exist
        assert "datalab_version" in version_doc, (
            "Version document should have software_version field"
        )

        # software_version should not be None
        assert version_doc["datalab_version"] is not None, (
            "software_version should not be None (check package version detection)"
        )

        # software_version should not be "unknown"
        assert version_doc["datalab_version"] != "unknown", (
            f"software_version should be detected, got '{version_doc['software_version']}'. "
            "This usually means the package version detection failed."
        )

        # software_version should be a non-empty string
        assert isinstance(version_doc["datalab_version"], str), (
            "software_version should be a string"
        )
        assert len(version_doc["datalab_version"]) > 0, "software_version should not be empty"


class TestUserIdField:
    """Tests for the user_id field in version documents (hybrid storage approach)."""

    def test_version_includes_user_id_field(self, client, sample_with_version):
        """Test that saved versions include both user snapshot and user_id ObjectId."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]

        # Save a version
        client.post(f"/items/{refcode}/save-version/")

        # Get the version document directly from database
        version_doc = flask_mongo.db.item_versions.find_one(
            {"refcode": sample_with_version.refcode}
        )

        # Check user_id ObjectId exists (for efficient querying)
        assert "user_id" in version_doc
        assert version_doc["user_id"] is not None
        # Verify it's an ObjectId, not a string
        assert isinstance(version_doc["user_id"], ObjectId)

    def test_restored_version_includes_user_id(self, client, sample_with_version):
        """Test that restored versions also include user_id field."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save initial version
        client.post(f"/items/{refcode}/save-version/")

        # Modify the item
        flask_mongo.db.items.update_one(
            {"refcode": full_refcode}, {"$set": {"description": "Modified", "version": 2}}
        )

        # Get version to restore
        list_response = client.get(f"/items/{refcode}/versions/")
        version_id = list_response.json["versions"][0]["_id"]

        # Restore
        client.post(f"/items/{refcode}/restore-version/", json={"version_id": version_id})

        # Get the restored version document
        restored_version = flask_mongo.db.item_versions.find_one(
            {"refcode": full_refcode, "action": "restored"}
        )

        # Check both user fields exist
        assert "user_id" in restored_version
        assert isinstance(restored_version["user_id"], ObjectId)

    def test_query_versions_by_user_id(self, client, sample_with_version, user_id):
        """Test that we can efficiently query versions by user_id ObjectId."""
        from pydatalab.mongo import flask_mongo

        refcode = sample_with_version.refcode.split(":")[1]
        full_refcode = sample_with_version.refcode

        # Save 3 versions, each with distinct content so deduplication doesn't suppress them
        for i in range(3):
            flask_mongo.db.items.update_one(
                {"refcode": full_refcode}, {"$set": {"description": f"version {i}"}}
            )
            client.post(f"/items/{refcode}/save-version/")

        versions_by_user = list(flask_mongo.db.item_versions.find({"user_id": user_id}))

        assert len(versions_by_user) >= 3

        for version in versions_by_user:
            assert version["user_id"] == user_id


def test_sample_lifecycle(client, sample_with_version):
    """Test complete user workflow: create sample, modify, save versions, compare, and restore.

    This test simulates the full happy-path user experience with version control:
    1. Create a new sample via the API (auto-creates version 1 with action="created")
    2. Modify sample fields (name, description, synthesis_description)
    3. Save using save-item endpoint (auto-creates version 2 with action="manual_save")
    4. Make additional modifications
    5. Save again (creates version 3 with action="manual_save")
    6. Compare versions 2 and 3 to see differences
    7. Restore to version 2 (creates version 4 with action="restored")
    8. Verify data was restored correctly
    9. Verify version counters and user_id fields
    10. Clean up test data

    Note: Error scenarios (invalid IDs, missing parameters, etc.) are tested in
    dedicated test classes and are not duplicated here.
    """
    from pydatalab.models.utils import generate_unique_refcode
    from pydatalab.mongo import flask_mongo

    # Generate a unique item_id (refcode will be auto-generated by the endpoint)
    item_id = f"lifecycle_test_{generate_unique_refcode().split(':')[1]}"
    print(f"\n[TEST] Using item_id: {item_id}")

    initial_json = {
        "name": "Test Sample",
        "description": "A sample for testing",
        "item_id": item_id,
        "type": "samples",
    }

    # Step 1: Create initial sample (automatically creates version 1 with action="created")
    print("[TEST] Step 1: Creating sample")
    response = client.post("/new-sample/", json=initial_json)
    assert response.status_code == 201, f"Failed to create sample: {response.json}"
    assert response.json["status"] == "success"

    # Get the refcode from the response
    refcode = response.json["sample_list_entry"]["refcode"]
    refcode_short = refcode.split(":")[-1]  # Get short version without prefix
    print(f"[TEST] Got refcode: {refcode}")

    # Verify initial version was created automatically on sample creation
    list_response = client.get(f"/items/{refcode_short}/versions/")
    assert list_response.status_code == 200, (
        f"Expected 200 but got {list_response.status_code}: {list_response.json}"
    )
    assert len(list_response.json["versions"]) == 1, (
        "Expected 1 version after creation (initial 'created' version)"
    )

    initial_version = list_response.json["versions"][0]
    assert initial_version["version"] == 1, "Initial version should be numbered 1"
    assert initial_version["action"] == "created", "Initial version should have action='created'"
    assert "datalab_version" in initial_version, "Version should have software_version"
    assert initial_version["datalab_version"] != "unknown", (
        "Software version should be detected, not 'unknown'"
    )
    print(f"[TEST] Initial version created: {initial_version['_id']}")

    # Step 2: Get current item data and make first modification
    print("[TEST] Step 2: Making first modification")
    get_response = client.get(f"/get-item-data/{item_id}")
    assert get_response.status_code == 200, f"Failed to get item data: {get_response.status_code}"
    item_data = get_response.json["item_data"]

    # Modify multiple fields to test comprehensive versioning
    item_data["name"] = "Modified Sample Name"
    item_data["description"] = "Updated description for version 1"
    item_data["synthesis_description"] = "Initial synthesis procedure"

    # Step 3: Save using save-item (creates version 2 - first manual save)
    print("[TEST] Step 3: Saving first modification (version 2)")
    save_response = client.post("/save-item/", json={"item_id": item_id, "data": item_data})
    assert save_response.status_code == 200, (
        f"Failed to save item: {save_response.status_code}: {save_response.json}"
    )

    # Verify version 2 was created (version 1 was the initial "created" version)
    list_response = client.get(f"/items/{refcode_short}/versions/")
    assert list_response.status_code == 200
    assert len(list_response.json["versions"]) == 2, (
        f"Expected 2 versions after first save (1=created, 2=manual_save), got {len(list_response.json['versions'])}"
    )

    versions = list_response.json["versions"]
    version_2 = versions[0]  # Newest first (version 2)
    version_1 = versions[1]  # Initial created version
    version_2_id = version_2["_id"]

    # Verify version 2 metadata (first manual save)
    assert version_2["version"] == 2, "Second version should be numbered 2"
    assert version_2["action"] == "manual_save", "Version 2 should be marked as manual_save"
    assert "timestamp" in version_2, "Version should have timestamp"
    assert "datalab_version" in version_2, "Version should have software_version"
    assert version_2["datalab_version"] != "unknown", (
        "Software version should be detected, not 'unknown'"
    )
    assert version_2.get("restored_from_version") is None, (
        "Manual save should not have restored_from_version"
    )

    # Verify version 1 is still there (the initial created version)
    assert version_1["version"] == 1, "First version should be numbered 1"
    assert version_1["action"] == "created", "First version should have action='created'"

    print(f"[TEST] Version 2 (first manual save) created: {version_2_id}")

    # Step 4: Make second modification
    print("[TEST] Step 4: Making second modification")
    get_response = client.get(f"/get-item-data/{item_id}")
    item_data = get_response.json["item_data"]

    # Modify different fields
    item_data["description"] = "Updated description for version 2"
    item_data["synthesis_description"] = "Refined synthesis procedure with better yield"

    # Step 5: Save again (creates version 3 - second manual save)
    print("[TEST] Step 5: Saving second modification (version 3)")
    save_response = client.post("/save-item/", json={"item_id": item_id, "data": item_data})
    assert save_response.status_code == 200

    # Verify version 3 was created
    list_response = client.get(f"/items/{refcode_short}/versions/")
    assert len(list_response.json["versions"]) == 3, (
        f"Expected 3 versions after second save (1=created, 2=first manual, 3=second manual), got {len(list_response.json['versions'])}"
    )

    versions = list_response.json["versions"]
    version_3 = versions[0]  # Newest first (version 3)
    version_3_id = version_3["_id"]
    version_2_from_list = versions[1]  # Version 2

    assert version_3["version"] == 3, "Third version should be numbered 3"
    assert version_2_from_list["version"] == 2, "Second version should still be numbered 2"

    print(f"[TEST] Version 3 (second manual save) created: {version_3_id}")

    # Step 6: Compare versions 2 and 3 to see what changed
    print("[TEST] Step 6: Comparing versions 2 and 3")
    compare_response = client.get(
        f"/items/{refcode_short}/compare-versions/?v1={version_2_id}&v2={version_3_id}"
    )
    assert compare_response.status_code == 200, (
        f"Failed to compare versions: {compare_response.status_code}"
    )

    assert "diff" in compare_response.json, "Compare response should include diff"
    assert compare_response.json["v1_version"] == 2
    assert compare_response.json["v2_version"] == 3

    # Diff should not be empty since we made changes
    diff = compare_response.json["diff"]
    assert diff, "Diff should detect changes between versions"
    print(f"[TEST] Diff detected: {len(str(diff))} chars")

    print(f"[TEST] Diff details: {diff}")

    # Step 7: Restore to version 2 (first manual save)
    print("[TEST] Step 7: Restoring to version 2 (first manual save)")
    restore_response = client.post(
        f"/items/{refcode_short}/restore-version/", json={"version_id": version_2_id}
    )
    assert restore_response.status_code == 200, (
        f"Failed to restore: {restore_response.status_code}: {restore_response.json}"
    )
    assert restore_response.json["status"] == "success"
    assert "new_version_number" in restore_response.json
    assert restore_response.json["new_version_number"] == 4, "Restore should create version 4"

    # Step 8: Verify data was restored correctly
    print("[TEST] Step 8: Verifying restored data")
    get_response = client.get(f"/get-item-data/{item_id}")
    restored_data = get_response.json["item_data"]

    # Data should match version 2 (first manual save), not version 3
    assert restored_data["description"] == "Updated description for version 1", (
        "Description should be restored to version 2's state"
    )
    assert restored_data["synthesis_description"] == "Initial synthesis procedure", (
        "Synthesis description should be restored to version 2's state"
    )

    # Name should also match version 2
    assert restored_data["name"] == "Modified Sample Name", (
        "Name should be restored to version 2's state"
    )

    # Verify version 4 was created with correct metadata
    list_response = client.get(f"/items/{refcode_short}/versions/")
    versions = list_response.json["versions"]
    assert len(versions) == 4, (
        f"Expected 4 versions after restore (1=created, 2=manual, 3=manual, 4=restored), got {len(versions)}"
    )

    version_4 = versions[0]  # Newest
    assert version_4["version"] == 4
    assert version_4["action"] == "restored", "Version 4 should be marked as restored"
    assert version_4["restored_from_version"] == version_2_id, (
        "Version 4 should reference version 2"
    )

    # Verify the restored version snapshot contains the correct data
    get_v4_response = client.get(f"/items/{refcode_short}/versions/{version_4['_id']}/")
    v4_snapshot = get_v4_response.json["version"]["data"]
    assert v4_snapshot["description"] == "Updated description for version 1", (
        "Version 4 snapshot should contain restored data from version 2"
    )

    # Step 9: Verify item version field increments
    print("[TEST] Step 9: Verifying version field increments")
    current_item = flask_mongo.db.items.find_one({"refcode": refcode})
    assert current_item["version"] == 4, (
        f"Item version field should be 4, got {current_item['version']}"
    )

    # Step 10: Verify all versions have proper user_id fields and software_version
    print("[TEST] Step 10: Verifying user_id fields and software_version")
    all_version_docs = list(flask_mongo.db.item_versions.find({"refcode": refcode}))
    assert len(all_version_docs) == 4, (
        "Should have 4 version documents in DB (1=created, 2=manual, 3=manual, 4=restored)"
    )

    for version_doc in all_version_docs:
        assert "user_id" in version_doc, "Version should have user_id ObjectId"
        assert isinstance(version_doc["user_id"], ObjectId), "user_id should be ObjectId type"
        assert "datalab_version" in version_doc, "Version should have software_version field"
        assert version_doc["datalab_version"] != "unknown", (
            f"Software version should be detected for version {version_doc['version_number']}, "
            f"got '{version_doc['software_version']}'"
        )

    # Cleanup
    print("[TEST] Cleaning up")
    flask_mongo.db.items.delete_one({"refcode": refcode})
    flask_mongo.db.item_versions.delete_many({"refcode": refcode})
    flask_mongo.db.version_counters.delete_one({"refcode": refcode})

    print("[TEST] ✓ Lifecycle test completed successfully")


# Content-bearing fields on a sample, paired with a value that differs from the
# `api_sample` fixture. Editing any one of these is a real change and must mint a
# version.
CONTENT_FIELDS = [
    ("name", "A renamed sample"),
    ("description", "A different description"),
    ("chemform", "NaCoO2"),
    ("synthesis_description", "A different synthesis"),
    ("date", "2025-06-01T00:00:00+00:00"),
    ("smiles", "CCO"),
    ("inchi", "InChI=1S/H2O/h1H2"),
    ("CAS", "7732-18-5"),
    ("molar_mass", 123.45),
    ("GHS_codes", "H301"),
    ("status", "planned"),
    ("display_order", ["somefakeblockid"]),
    (
        "synthesis_constituents",
        [{"item": {"name": "Inline constituent", "chemform": "H2O"}, "quantity": 1.0, "unit": "g"}],
    ),
]


class TestWhatMintsAVersion:
    """Pin down exactly which edits do and do not mint a version, one field at a time.

    Each test saves the item once to establish a baseline, then saves again with a
    single field altered, so a minted version can only be attributed to that field.
    """

    @pytest.mark.parametrize("field,new_value", CONTENT_FIELDS)
    def test_changing_a_field_mints_a_version(self, client, api_sample, field, new_value):
        """Editing a single content field must mint exactly one new version."""
        item_data = client.get(f"/get-item-data/{api_sample['item_id']}").json["item_data"]

        response = client.post(
            "/save-item/", json={"item_id": api_sample["item_id"], "data": dict(item_data)}
        )
        assert response.status_code == 200
        before = len(client.get(f"/items/{api_sample['refcode']}/versions/").json["versions"])

        item_data[field] = new_value
        response = client.post(
            "/save-item/", json={"item_id": api_sample["item_id"], "data": dict(item_data)}
        )
        assert response.status_code == 200

        versions = client.get(f"/items/{api_sample['refcode']}/versions/").json["versions"]
        assert len(versions) == before + 1, f"changing {field!r} should have minted a version"

    @pytest.mark.parametrize("field,new_value", CONTENT_FIELDS)
    def test_resaving_the_same_field_mints_nothing(self, client, api_sample, field, new_value):
        """Re-submitting a field with an unchanged value must not mint a version.

        This is the inventory-sync case: an agent re-sends the item verbatim every run,
        and each identical save has to be a no-op.
        """
        item_data = client.get(f"/get-item-data/{api_sample['item_id']}").json["item_data"]
        item_data[field] = new_value
        client.post("/save-item/", json={"item_id": api_sample["item_id"], "data": dict(item_data)})

        before = len(client.get(f"/items/{api_sample['refcode']}/versions/").json["versions"])

        for _ in range(3):
            response = client.post(
                "/save-item/", json={"item_id": api_sample["item_id"], "data": dict(item_data)}
            )
            assert response.status_code == 200
            assert response.json.get("unchanged") is True

        versions = client.get(f"/items/{api_sample['refcode']}/versions/").json["versions"]
        assert len(versions) == before, f"re-saving an unchanged {field!r} should not mint"

    def test_repeated_identical_saves_do_not_accumulate_versions(self, client, api_sample):
        """Many identical saves in a row mint at most one version between them."""
        item_data = client.get(f"/get-item-data/{api_sample['item_id']}").json["item_data"]

        for _ in range(10):
            response = client.post(
                "/save-item/", json={"item_id": api_sample["item_id"], "data": dict(item_data)}
            )
            assert response.status_code == 200

        versions = client.get(f"/items/{api_sample['refcode']}/versions/").json["versions"]
        assert len(versions) == 1

    def test_creation_then_identical_save_mints_nothing(self, client, api_sample):
        """An item saved verbatim right after creation must not mint a second version.

        Creation and `/save-item/` serialise the item differently -- creation omits
        `groups` and writes a null `immutable_id`, while `/save-item/` writes `groups`
        as null and `immutable_id` as the item's ObjectId -- so a naive comparison sees
        a change on every item's first sync after it is created.
        """
        item_data = client.get(f"/get-item-data/{api_sample['item_id']}").json["item_data"]

        response = client.post(
            "/save-item/", json={"item_id": api_sample["item_id"], "data": item_data}
        )
        assert response.status_code == 200

        versions = client.get(f"/items/{api_sample['refcode']}/versions/").json["versions"]
        assert len(versions) == 1, "an unmodified item should still have only its `created` version"

    def test_permission_changes_mint_a_version(self, client, api_sample, admin_user_id):
        """Changing who owns an item is recorded in its history.

        The permissions route writes to the item directly rather than going through
        `/save-item/`, so it has to snapshot for itself -- otherwise ownership changes
        are invisible in the version history.
        """
        before = len(client.get(f"/items/{api_sample['refcode']}/versions/").json["versions"])

        response = client.patch(
            f"/items/{api_sample['refcode']}/permissions",
            json={"creators": [{"immutable_id": str(admin_user_id)}]},
        )
        assert response.status_code == 200

        versions = client.get(f"/items/{api_sample['refcode']}/versions/").json["versions"]
        assert len(versions) == before + 1, "a permission change should be versioned"
        assert versions[0]["action"] == "permissions_update"

        latest = client.get(f"/items/{api_sample['refcode']}/versions/{versions[0]['_id']}/").json[
            "version"
        ]
        assert str(admin_user_id) in [str(c) for c in latest["data"]["creator_ids"]]

    def test_unchanged_permissions_mint_nothing(self, client, api_sample, user_id):
        """Re-submitting the permissions an item already has is a no-op."""
        before = len(client.get(f"/items/{api_sample['refcode']}/versions/").json["versions"])

        response = client.patch(
            f"/items/{api_sample['refcode']}/permissions",
            json={"creators": [{"immutable_id": str(user_id)}]},
        )
        assert response.status_code == 200

        versions = client.get(f"/items/{api_sample['refcode']}/versions/").json["versions"]
        assert len(versions) == before


class TestNoneFieldPreservation:
    """Tests that None-valued fields are preserved through item creation, versioning, and restore.

    Covers two bugs introduced during the pydantic v1->v2 migration:

    Bug 1 (items.py): model_dump(exclude_none=True) on item creation strips None fields from
    MongoDB entirely, so newly created items are missing keys like 'description', 'chemform', etc.

    Bug 2 (versioning.py): model_dump(exclude_none=True) on ItemVersion now recursively strips
    None values from inside the 'data' dict (pydantic v2 changed behaviour vs v1), so version
    snapshots also lose those keys.  When restoring, $set cannot clear a key that is absent
    from the restore payload.
    """

    def test_item_creation_preserves_none_fields_in_db(self, client):
        """Creating an item with no description should store description=None in MongoDB,
        not omit the key entirely."""
        from pydatalab.mongo import flask_mongo

        item_id = "none_field_test_create"
        response = client.post(
            "/new-sample/",
            json={"name": "None field test", "item_id": item_id, "type": "samples"},
        )
        assert response.status_code == 201, response.json

        refcode = response.json["sample_list_entry"]["refcode"]
        item = flask_mongo.db.items.find_one({"refcode": refcode})

        # 'description' is a defined field on Sample — it must be present as a key
        # even when the user did not supply a value.
        assert "description" in item, (
            "'description' key missing from newly-created item; "
            "model_dump(exclude_none=True) is incorrectly stripping None fields on creation"
        )

        # Cleanup
        flask_mongo.db.items.delete_one({"refcode": refcode})
        flask_mongo.db.item_versions.delete_many({"refcode": refcode})
        flask_mongo.db.version_counters.delete_one({"refcode": refcode})

    def test_version_snapshot_preserves_none_fields(self, client):
        """Version snapshot stored in item_versions must retain None-valued fields from the
        item document; pydantic v2 model_dump(exclude_none=True) must not strip them from
        inside the nested 'data' dict."""
        from pydatalab.mongo import flask_mongo

        item_id = "none_field_test_version"
        response = client.post(
            "/new-sample/",
            json={"name": "None field version test", "item_id": item_id, "type": "samples"},
        )
        assert response.status_code == 201, response.json
        refcode = response.json["sample_list_entry"]["refcode"]
        refcode_short = refcode.split(":")[-1]

        # The initial version is created on item creation; retrieve it.
        list_resp = client.get(f"/items/{refcode_short}/versions/")
        assert len(list_resp.json["versions"]) == 1
        version_id = list_resp.json["versions"][0]["_id"]

        version_resp = client.get(f"/items/{refcode_short}/versions/{version_id}/")
        snapshot_data = version_resp.json["version"]["data"]

        assert "description" in snapshot_data, (
            "'description' key missing from version snapshot 'data'; "
            "model_dump(exclude_none=True) on ItemVersion is recursively stripping None "
            "values from the nested 'data' dict (pydantic v2 regression)"
        )

        # Cleanup
        flask_mongo.db.items.delete_one({"refcode": refcode})
        flask_mongo.db.item_versions.delete_many({"refcode": refcode})
        flask_mongo.db.version_counters.delete_one({"refcode": refcode})

    def test_restore_to_version_with_none_field_clears_populated_field(self, client):
        """Restoring to a version where a field was None must clear that field in the current
        item, even if the field has since been populated.

        Failure mode: the version snapshot is missing the key entirely (due to Bug 1/2), so
        $set has nothing to write and the field retains its populated value after restore.
        """
        from pydatalab.mongo import flask_mongo

        item_id = "none_field_test_restore"
        create_resp = client.post(
            "/new-sample/",
            json={"name": "Restore none test", "item_id": item_id, "type": "samples"},
        )
        assert create_resp.status_code == 201, create_resp.json
        refcode = create_resp.json["sample_list_entry"]["refcode"]
        refcode_short = refcode.split(":")[-1]

        # Confirm the initial version has no description set (None / absent).
        list_resp = client.get(f"/items/{refcode_short}/versions/")
        v1_id = list_resp.json["versions"][0]["_id"]

        # Now populate description and save — this creates version 2.
        get_resp = client.get(f"/get-item-data/{item_id}")
        item_data = get_resp.json["item_data"]
        item_data["description"] = "A description added later"
        save_resp = client.post("/save-item/", json={"item_id": item_id, "data": item_data})
        assert save_resp.status_code == 200, save_resp.json

        # Verify description is now set in the DB.
        current = flask_mongo.db.items.find_one({"refcode": refcode})
        assert current.get("description") == "A description added later"

        # Restore to version 1 (description was None/absent).
        restore_resp = client.post(
            f"/items/{refcode_short}/restore-version/", json={"version_id": v1_id}
        )
        assert restore_resp.status_code == 200, restore_resp.json

        # After restore, description must be None (or absent), not the later value.
        restored = flask_mongo.db.items.find_one({"refcode": refcode})
        assert restored.get("description") is None, (
            f"description should be None after restoring to the version where it was unset, "
            f"but got {restored.get('description')!r}. "
            "This happens because the version snapshot is missing the 'description' key, "
            "so $set does not overwrite the populated value."
        )

        # Cleanup
        flask_mongo.db.items.delete_one({"refcode": refcode})
        flask_mongo.db.item_versions.delete_many({"refcode": refcode})
        flask_mongo.db.version_counters.delete_one({"refcode": refcode})


class TestRestoreKeepsSharing:
    """Restoring a version must not change who an item is currently shared with."""

    @staticmethod
    def _latest_version_id(database, refcode):
        return str(
            database.item_versions.find_one({"refcode": refcode}, sort=[("version", -1)])["_id"]
        )

    @pytest.mark.parametrize("current_groups", ["other", "none", "unset"])
    def test_restore_keeps_current_groups(self, client, database, group_sample, current_groups):
        refcode = group_sample["refcode"]
        client.post(f"/items/{refcode}/save-version/")
        version_id = self._latest_version_id(database, refcode)

        group_ids = {"other": [ObjectId()], "none": []}.get(current_groups)
        database.items.update_one(
            {"refcode": refcode},
            {"$unset": {"group_ids": ""}}
            if group_ids is None
            else {"$set": {"group_ids": group_ids}},
        )

        response = client.post(
            f"/items/{refcode}/restore-version/", json={"version_id": version_id}
        )
        assert response.status_code == 200
        assert database.items.find_one({"refcode": refcode}).get("group_ids") == group_ids

    def test_restore_keeps_current_collections(
        self, client, another_client, another_user_id, database
    ):
        response = client.post(
            "/new-sample/", json={"item_id": "restore-collections", "type": "samples"}
        )
        assert response.status_code == 201
        refcode = response.json["sample_list_entry"]["refcode"]

        for collection_id in ("restore-old", "restore-new"):
            response = client.put("/collections", json={"data": {"collection_id": collection_id}})
            assert response.status_code == 201
        old, new = (
            database.collections.find_one({"collection_id": c})["_id"]
            for c in ("restore-old", "restore-new")
        )
        database.collections.update_one({"_id": old}, {"$push": {"creator_ids": another_user_id}})

        client.post("/collections/restore-old", json={"data": {"refcodes": [refcode]}})
        assert another_client.get(f"/items/{refcode}").status_code == 200
        client.post(f"/items/{refcode}/save-version/")
        version_id = self._latest_version_id(database, refcode)

        client.delete("/collections/restore-old/items", json={"refcodes": [refcode]})
        client.post("/collections/restore-new", json={"data": {"refcodes": [refcode]}})
        assert another_client.get(f"/items/{refcode}").status_code == 404

        response = client.post(
            f"/items/{refcode}/restore-version/", json={"version_id": version_id}
        )
        assert response.status_code == 200
        assert another_client.get(f"/items/{refcode}").status_code == 404
        collections = [
            rel["immutable_id"]
            for rel in database.items.find_one({"refcode": refcode})["relationships"]
            if rel["type"] == "collections"
        ]
        assert collections == [new]

        database.collections.delete_many({"_id": {"$in": [old, new]}})
        client.post("/delete-sample/", json={"item_id": "restore-collections"})
