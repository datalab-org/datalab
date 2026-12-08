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
