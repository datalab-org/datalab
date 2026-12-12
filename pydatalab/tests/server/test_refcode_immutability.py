"""Tests that an item's refcode cannot be changed after creation (GHSA-mm9f-g7pv-w7cj)."""

CANARY = "REFCODE_IMMUTABILITY_PRIVATE_CANARY"


def _create(client, item_id, **extra):
    response = client.post("/new-sample/", json={"item_id": item_id, "type": "samples", **extra})
    assert response.status_code == 201, response.json
    return response.json["sample_list_entry"]["refcode"]


def _get(client, item_id):
    response = client.get(f"/get-item-data/{item_id}")
    assert response.status_code == 200, response.json
    return response.json["item_data"]


def test_save_item_with_unchanged_refcode_is_allowed(client):
    item_id = "refcode_unchanged"
    refcode = _create(client, item_id)
    try:
        data = _get(client, item_id)
        data["description"] = "updated"
        response = client.post("/save-item/", json={"item_id": item_id, "data": data})
        assert response.status_code == 200, response.json

        saved = _get(client, item_id)
        assert saved["refcode"] == refcode
        assert saved["description"] == "updated"
    finally:
        client.post("/delete-sample/", json={"item_id": item_id})


def test_save_item_cannot_change_refcode(client, database):
    item_id = "refcode_change_attempt"
    refcode = _create(client, item_id, description="original")
    try:
        prefix = refcode.split(":")[0]
        response = client.post(
            "/save-item/",
            json={
                "item_id": item_id,
                "data": {"refcode": f"{prefix}:NEWCODE", "description": "changed"},
            },
        )
        assert response.status_code == 400, response.json

        # Nothing about the item should have been persisted
        stored = database.items.find_one({"item_id": item_id})
        assert stored["refcode"] == refcode
        assert stored["description"] == "original"
        assert database.items.find_one({"refcode": f"{prefix}:NEWCODE"}) is None
    finally:
        client.post("/delete-sample/", json={"item_id": item_id})


def test_deleted_refcode_cannot_be_claimed_to_read_version_history(client, another_client):
    """Regression test for GHSA-mm9f-g7pv-w7cj: a second user must not be able to assign a
    deleted item's refcode to their own item and thereby read the original owner's
    retained version history."""
    victim_refcode = _create(client, "refcode_victim", description=CANARY)
    victim_short = victim_refcode.split(":")[1]

    assert client.get(f"/items/{victim_short}/versions/").status_code == 200
    assert another_client.get(f"/items/{victim_short}/versions/").status_code == 404

    response = client.post("/delete-sample/", json={"item_id": "refcode_victim"})
    assert response.status_code == 200

    _create(another_client, "refcode_attacker")
    try:
        response = another_client.post(
            "/save-item/",
            json={"item_id": "refcode_attacker", "data": {"refcode": victim_refcode}},
        )
        assert response.status_code == 400, response.json

        response = another_client.get(f"/items/{victim_short}/versions/")
        assert response.status_code == 404
        assert CANARY not in response.get_data(as_text=True)
    finally:
        another_client.post("/delete-sample/", json={"item_id": "refcode_attacker"})


def test_version_history_is_bound_to_the_original_item(client, another_client, database):
    """Even if an item already holds the refcode of a deleted item (e.g., it was changed
    before this was prevented), it must not give access to the deleted item's versions."""
    victim_refcode = _create(client, "refcode_bound_victim", description=CANARY)
    short = victim_refcode.split(":")[1]
    victim_version = str(database.item_versions.find_one({"refcode": victim_refcode})["_id"])
    response = client.post("/delete-sample/", json={"item_id": "refcode_bound_victim"})
    assert response.status_code == 200

    _create(another_client, "refcode_bound_attacker")
    try:
        database.items.update_one(
            {"item_id": "refcode_bound_attacker"}, {"$set": {"refcode": victim_refcode}}
        )
        # The item's own versions are still available under its current refcode
        assert another_client.post(f"/items/{short}/save-version/").status_code == 200
        response = another_client.get(f"/items/{short}/versions/")
        assert response.status_code == 200
        own_versions = [v["_id"] for v in response.json["versions"]]
        assert len(own_versions) == 1
        assert victim_version not in own_versions
        own_version = own_versions[0]

        url = f"/items/{short}"
        for response in (
            another_client.get(f"{url}/versions/{victim_version}/"),
            another_client.get(f"{url}/compare-versions/?v1={own_version}&v2={victim_version}"),
            another_client.post(f"{url}/restore-version/", json={"version_id": victim_version}),
            another_client.delete(f"{url}/versions/{victim_version}/"),
        ):
            assert response.status_code == 404, response.json
            assert CANARY not in response.get_data(as_text=True)
        assert another_client.get(f"{url}/versions/{own_version}/").status_code == 200
        assert database.item_versions.count_documents({"refcode": victim_refcode}) == 2
    finally:
        another_client.post("/delete-sample/", json={"item_id": "refcode_bound_attacker"})


def test_versions_without_database_id_remain_accessible(client, database):
    """Snapshots that did not record the database ID of their item are still available."""
    refcode = _create(client, "refcode_legacy_version")
    try:
        result = database.item_versions.update_one(
            {"refcode": refcode}, {"$unset": {"data._id": ""}}
        )
        assert result.modified_count == 1
        response = client.get(f"/items/{refcode}/versions/")
        assert response.status_code == 200
        assert len(response.json["versions"]) == 1
    finally:
        client.post("/delete-sample/", json={"item_id": "refcode_legacy_version"})


def test_regenerated_refcode_after_collision_has_single_prefix(client, monkeypatch):
    """When a generated refcode collides with a live item, the regenerated refcode must
    not have the identifier prefix prepended twice."""
    from pydatalab.config import CONFIG

    existing_refcode = _create(client, "refcode_collision_1")

    candidates = iter([existing_refcode.split(":")[1], "UNUSED"])
    monkeypatch.setattr(
        CONFIG.REFCODE_GENERATOR, "refcode_generator", staticmethod(lambda: next(candidates))
    )
    try:
        new_refcode = _create(client, "refcode_collision_2")
        assert new_refcode == f"{CONFIG.IDENTIFIER_PREFIX}:UNUSED"
    finally:
        client.post("/delete-sample/", json={"item_id": "refcode_collision_1"})
        client.post("/delete-sample/", json={"item_id": "refcode_collision_2"})
