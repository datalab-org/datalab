import copy
import datetime
import json

import pytest

from pydatalab.models import Sample
from pydatalab.models.relationships import RelationshipType, TypedRelationship


@pytest.mark.dependency()
def test_empty_samples(client):
    response = client.get("/samples/")
    assert len(response.json["samples"]) == 0
    assert response.status_code == 200


@pytest.mark.dependency(depends=["test_empty_samples"])
def test_new_sample(client, default_sample_dict):
    response = client.put("/new-sample/", json=default_sample_dict)
    # Test that 201: Created is emitted
    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"
    for key in default_sample_dict:
        if key in ["creator_ids", "group_ids"]:
            continue
        if isinstance(v := default_sample_dict[key], datetime.datetime):
            v = v.replace(tzinfo=datetime.timezone.utc).isoformat()
        assert response.json["sample_list_entry"][key] == v


@pytest.mark.dependency(depends=["test_new_sample"])
def test_get_item_data(client, default_sample_dict):
    response = client.get("/get-item-data/12345")
    assert response.status_code == 200
    assert response.json["status"] == "success"
    for key in default_sample_dict:
        if key in ["creator_ids", "group_ids"]:
            continue
        if isinstance(v := default_sample_dict[key], datetime.datetime):
            v = v.replace(tzinfo=datetime.timezone.utc).isoformat()
        assert response.json["item_data"][key] == v
    assert response.json["item_data"]["groups"][0]["immutable_id"] == str(
        sorted(default_sample_dict["group_ids"])[0]
    )
    assert response.json["item_data"]["creators"][0]["immutable_id"] == str(
        sorted(default_sample_dict["creator_ids"])[0]
    )


@pytest.mark.dependency(depends=["test_new_sample"])
def test_new_sample_collision(client, default_sample_dict):
    # Try to do the same thing again, expecting an ID collision
    response = client.post("/new-sample/", json=default_sample_dict)
    # Test that 409: Conflict is returned
    assert response.status_code == 409


@pytest.mark.dependency(depends=["test_new_sample", "test_get_item_data"])
def test_new_sample_with_automatically_generated_id(client, user_id):
    new_sample_data = {
        "name": "sample with random id",
        "date": datetime.datetime.fromisoformat("1995-03-02"),
        "chemform": "H2O",
        "type": "samples",
        "synthesis_description": "2 parts hydrogen were added to 1 part oxygen",
        "creator_ids": [user_id],
        "CAS": "7732-18-5",
        "inchi_key": "XLYOFNOQVPJJNP-UHFFFAOYSA-N",
        "smiles": "O",
    }

    request_json = dict(
        new_sample_data=new_sample_data,
        generate_id_automatically=True,
    )

    response = client.post("/new-sample/", json=request_json)
    # Test that 201: Created is emitted
    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"
    created_item_id = response.json["item_id"]
    assert created_item_id

    response = client.get(f"/get-item-data/{created_item_id}")
    assert response.status_code == 200
    assert response.json["status"] == "success"
    assert response.json["item_data"]["refcode"].split(":")[1] == created_item_id
    assert response.json["item_data"]["molar_mass"] == pytest.approx(18.015)

    for key in new_sample_data:
        if isinstance(v := new_sample_data[key], datetime.datetime):
            v = v.replace(tzinfo=datetime.timezone.utc).isoformat()
        if key in ["creator_ids", "group_ids"]:
            continue
        assert response.json["item_data"][key] == v


@pytest.mark.dependency(depends=["test_new_sample"])
def test_save_good_sample(client, default_sample_dict):
    updated_sample = default_sample_dict.copy()
    updated_sample.update({"description": "This is a newer test sample."})
    response = client.post(
        "/save-item/",
        json={"item_id": default_sample_dict["item_id"], "data": updated_sample},
    )
    assert response.status_code == 200, response.json
    assert response.json["status"] == "success"

    response = client.get("/get-item-data/12345")
    assert response.status_code == 200
    assert response.json["status"] == "success"
    for key in default_sample_dict:
        if key in updated_sample and key in response.json:
            assert response.json[key] == updated_sample[key]


@pytest.mark.dependency(depends=["test_new_sample"])
def test_save_item_last_modified(client, default_sample_dict):
    """`last_modified` should only be bumped when a save actually changes the
    item's content (i.e., a new version is minted), and left untouched when
    identical data is re-submitted.
    """
    # Use a dedicated item so this test doesn't interfere with the shared sample
    sample = copy.deepcopy(default_sample_dict)
    sample["item_id"] = "last_modified_test"
    item_id = sample["item_id"]

    response = client.put("/new-sample/", json=sample)
    assert response.status_code == 201, response.json

    def get_item():
        resp = client.get(f"/get-item-data/{item_id}")
        assert resp.status_code == 200, resp.json
        return resp.json["item_data"]

    before = get_item()
    # Creation stamps `last_modified`, independently of the (backdated) `date` field
    assert before.get("last_modified") is not None
    assert before["last_modified"] != before["date"]
    version_before = before.get("version")

    # 1. A genuine metadata change bumps `last_modified` and mints a new version
    changed = copy.deepcopy(sample)
    changed["description"] = "A genuinely new description."
    response = client.post("/save-item/", json={"item_id": item_id, "data": changed})
    assert response.status_code == 200, response.json
    first_last_modified = response.json["last_modified"]
    assert first_last_modified is not None
    # A genuine change is not flagged as a no-op
    assert not response.json.get("unchanged")

    after_change = get_item()
    assert after_change["last_modified"] == first_last_modified
    assert after_change["last_modified"] != before.get("last_modified")
    assert after_change.get("version") != version_before

    # 2. Re-submitting identical data is a no-op: flagged `unchanged`, no version, no bump
    response = client.post("/save-item/", json={"item_id": item_id, "data": changed})
    assert response.status_code == 200, response.json
    assert response.json["status"] == "success"
    assert response.json["unchanged"] is True
    assert response.json["last_modified"] == first_last_modified

    after_noop = get_item()
    assert after_noop["last_modified"] == first_last_modified
    assert after_noop.get("version") == after_change.get("version")


@pytest.mark.dependency(depends=["test_new_sample"])
def test_last_modified_backfilled_from_object_id(client, database, default_sample_dict):
    """Legacy items stored without a `last_modified` should have it derived from the
    creation timestamp embedded in their MongoDB ObjectId.
    """
    sample = copy.deepcopy(default_sample_dict)
    sample["item_id"] = "last_modified_backfill_test"
    item_id = sample["item_id"]

    response = client.put("/new-sample/", json=sample)
    assert response.status_code == 201, response.json

    # Simulate a legacy document that predates `last_modified` being set on creation
    result = database.items.update_one({"item_id": item_id}, {"$unset": {"last_modified": ""}})
    assert result.modified_count == 1

    stored = database.items.find_one({"item_id": item_id}, {"_id": 1})
    expected = stored["_id"].generation_time

    response = client.get(f"/get-item-data/{item_id}")
    assert response.status_code == 200, response.json
    last_modified = response.json["item_data"]["last_modified"]
    assert last_modified is not None
    assert datetime.datetime.fromisoformat(last_modified) == expected

    # The summary endpoint backing the item tables should backfill it too
    response = client.get("/samples/")
    assert response.status_code == 200, response.json
    summary = next(d for d in response.json["samples"] if d["item_id"] == item_id)
    assert summary["last_modified"] is not None


@pytest.mark.dependency(depends=["test_new_sample"])
def test_save_bad_sample(client, default_sample_dict):
    updated_sample = default_sample_dict.copy()
    updated_sample.update({"unknown_key": "This should not be allowed in."})
    response = client.post(
        "/save-item/",
        json={"item_id": default_sample_dict["item_id"], "data": updated_sample},
    )
    assert response.status_code == 200
    response = client.get(f"/get-item-data/{default_sample_dict['item_id']}")
    assert "unknown_key" not in response.json["item_data"]


@pytest.mark.dependency(depends=["test_new_sample"])
def test_delete_sample(client, default_sample_dict):
    response = client.post(
        "/delete-sample/",
        json={"item_id": default_sample_dict["item_id"]},
    )
    assert response.status_code == 200
    assert response.json["status"] == "success"

    # Check it was actually deleted
    response = client.get(
        f"/get-item-data/{default_sample_dict['item_id']}",
    )
    assert response.status_code == 404


@pytest.mark.dependency(depends=["test_delete_sample"])
def test_create_indices(real_mongo_client):
    from pydatalab.mongo import create_default_indices

    if real_mongo_client is None:
        pytest.skip("Skipping FTS tests, not connected to real MongoDB")

    create_default_indices(real_mongo_client)
    indexes = list(real_mongo_client.get_database().items.list_indexes())
    expected_index_names = ("_id_", "items full-text search", "item type", "unique item ID")
    names = [index["name"] for index in indexes]

    assert all(name in names for name in expected_index_names)


@pytest.mark.parametrize(
    "query,expected_result_ids",
    [
        ("query=%2512345&types=samples", {"12345", "sample_1"}),
        ("query=%new material", {"material", "12345"}),
        ("query=%NaNiO2", {"test", "material", "12345"}),
        ("query=%'grey:TEST4'", {"material", "test", "sample_1", "12345", "sample_2"}),
    ],
)
@pytest.mark.dependency(depends=["test_create_indices"])
def test_item_fts_search(
    query, expected_result_ids, client, real_mongo_client, insert_example_items
):
    if real_mongo_client is None:
        pytest.skip("Skipping FTS tests, not connected to real MongoDB")

    response = client.get(f"/search-items/?{query}")

    assert response.status_code == 200
    assert response.json["status"] == "success"
    item_ids = [item["item_id"] for item in response.json["items"]]
    if isinstance(expected_result_ids, set):
        assert all(_id in item_ids for _id in expected_result_ids), (
            f"Some expected IDs not found for {query=}: expected {expected_result_ids}, found {item_ids}"
        )

    else:
        assert item_ids == expected_result_ids


@pytest.mark.parametrize(
    "query,expected_result_ids",
    [
        ("query=%23mater&types=samples,starting_materials", {"12345", "material"}),
        ("query=%23mater&types=equipment", []),
        ("query=%23mater", {"material", "12345"}),
        ("query=%23'magic'", {"material", "test"}),
    ],
)
@pytest.mark.dependency(depends=["test_create_indices"])
def test_item_old_regex_search(
    query, expected_result_ids, client, real_mongo_client, insert_example_items
):
    if real_mongo_client is None:
        pytest.skip("Skipping FTS tests, not connected to real MongoDB")

    response = client.get(f"/search-items/?{query}")

    assert response.status_code == 200
    assert response.json["status"] == "success"
    item_ids = [item["item_id"] for item in response.json["items"]]
    if isinstance(expected_result_ids, set):
        assert all(_id in item_ids for _id in expected_result_ids), (
            f"Some expected IDs not found for {query=}: expected {expected_result_ids}, found {item_ids}"
        )

    else:
        assert item_ids == expected_result_ids


@pytest.mark.dependency(depends=["test_create_indices"])
@pytest.mark.parametrize(
    "user,query,expected_result_ids",
    [
        ("user", "query=mater&types=samples,starting_materials", ["material", "12345"]),
        ("user", "query=mater&types=equipment", []),  # Tests avoidance of different types
        ("admin", "query=mater", ["material", "12345", "123456"]),  # Test search obeys permissions
        (
            "admin",
            "query='magic'",
            ["material", "test", "sample_admin"],
        ),  # Test simple word in description as admin
        (
            "user",
            "query='magic'",
            ["material", "test"],
        ),  # Test simple word in description
        ("admin", "query='vanadium('&types=samples", ["sample_2"]),  # Test unclosed brackets
        ("admin", "query='vanadium oxide'&types=samples", ["sample_2"]),  # Test two words
        ("admin", "query='oxide vanadium'&types=samples", ["sample_2"]),  # Test reverse order
        ("admin", "query='v'", ["sample_2"]),  # Test single char at start of word
        ("admin", "query='van'", ["sample_2"]),  # Test prefix at start of word
        ("admin", "query='oxid'", ["sample_2"]),  # Test prefix at start of word
        (
            "admin",
            "query='anadium'&types=samples",
            ["sample_2"],
        ),  # Test word ending that should return results if long enough
        (
            "admin",
            "query='dium'&types=samples",
            [],
        ),  # Test word ending that should not return results if its too short
    ],
)
def test_item_regex_search(
    user, query, expected_result_ids, real_mongo_client, client, admin_client, insert_example_items
):
    if user == "admin":
        # Admin needs ?sudo=1 to see all items (super-user mode)
        response = admin_client.get(f"/search-items/?{query}&sudo=1")
    else:
        response = client.get(f"/search-items/?{query}")

    assert response.status_code == 200
    assert response.json["status"] == "success"
    item_ids = {item["item_id"] for item in response.json["items"]}
    assert all(_id in item_ids for _id in expected_result_ids), (
        f"Some expected IDs not found for {query=} as {user=}: expected {expected_result_ids}, found {item_ids}"
    )
    assert len(item_ids) == len(expected_result_ids)


@pytest.mark.dependency(depends=["test_delete_sample"])
def test_new_sample_with_relationships(
    client, complicated_sample, insert_complicated_sample_constituents
):
    complicated_sample_json = json.loads(complicated_sample.model_dump_json())
    response = client.post("/new-sample/", json=complicated_sample_json)
    # Test that 201: Created is emitted
    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"
    new_refcode = response.json["sample_list_entry"]["refcode"]
    assert new_refcode.startswith("test:")
    assert response.json["sample_list_entry"]["item_id"] == complicated_sample.item_id

    response = client.get(
        f"/get-item-data/{complicated_sample.item_id}",
    )

    assert response.json["parent_items"] == [
        "starting_material_1",
        "starting_material_2",
        "starting_material_3",
    ]
    assert response.json["child_items"] == []
    assert [d["item_id"] for d in response.json["item_data"]["relationships"]] == [
        "starting_material_1",
        "starting_material_2",
        "starting_material_3",
    ]
    assert len(response.json["item_data"]["relationships"]) == 3
    assert len(response.json["item_data"]["synthesis_constituents"]) == 3

    # Verify that each constituent's quantity and unit are preserved correctly
    # after entry_reference_lookup resolves item references from the database
    constituents = response.json["item_data"]["synthesis_constituents"]
    assert constituents[0]["quantity"] == 1
    assert constituents[0]["unit"] == "g"
    assert constituents[0]["item"]["item_id"] == "starting_material_1"
    assert constituents[1]["quantity"] == 2
    assert constituents[1]["unit"] == "kg"
    assert constituents[1]["item"]["item_id"] == "starting_material_2"
    assert constituents[2]["quantity"] == 3
    assert constituents[2]["unit"] == "ml"
    assert constituents[2]["item"]["item_id"] == "starting_material_3"

    # Create a derived sample with new relationships and make sure they are properly interleaved
    derived_sample = Sample(**response.json["item_data"])
    derived_sample.item_id = "derived_sample"

    # Remove one constituent ('starting_material_3') and check it
    # is also removed from the relationships
    derived_sample.synthesis_constituents = [
        d for d in derived_sample.synthesis_constituents if d.item.item_id != "starting_material_3"
    ]
    derived_sample.relationships.append(
        TypedRelationship(
            relation=RelationshipType.SIBLING,
            refcode=new_refcode,
            type=complicated_sample.type,
        )
    )
    derived_sample.relationships.append(
        TypedRelationship(
            relation=RelationshipType.OTHER,
            item_id="starting_material_1",
            type="starting_materials",
            description="This is a new relationship",
        )
    )
    derived_sample_json = json.loads(derived_sample.model_dump_json())

    response = client.post("/new-sample/", json=derived_sample_json)
    # Test that 201: Created is emitted
    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"
    assert response.json["sample_list_entry"]["item_id"] == derived_sample.item_id

    response = client.get(
        f"/get-item-data/{derived_sample.item_id}",
    )

    assert len(response.json["item_data"]["synthesis_constituents"]) == 2
    assert response.json["parent_items"] == [
        "starting_material_1",
        "starting_material_2",
        # i.e., "starting_material_3", has been removed
    ]
    assert response.json["child_items"] == []
    assert [d.get("item_id") for d in response.json["item_data"]["relationships"]] == [
        "starting_material_1",
        "starting_material_2",
        None,
        "starting_material_1",
        # i.e., "starting_material_3", has been removed
    ]

    sm_refcodes = {sm.item_id: sm.refcode for sm in insert_complicated_sample_constituents}
    assert [d.get("refcode") for d in response.json["item_data"]["relationships"]] == [
        sm_refcodes["starting_material_1"],
        sm_refcodes["starting_material_2"],
        new_refcode,
        None,  # manually added OTHER relationship has no refcode
        # i.e., "starting_material_3", has been removed
    ]


@pytest.mark.dependency(depends=["test_new_sample_with_relationships"])
def test_saved_sample_has_new_relationships(
    client, default_sample_dict, complicated_sample, database
):
    """Create a sample, add a constituent and save it, then make sure
    it appears in relationship searches, without manually using the Sample
    model to populate them.

    """

    default_sample_dict["item_id"] = "debug"
    response = client.post("/new-sample/", json=default_sample_dict)

    assert response.json

    response = client.get(
        f"/get-item-data/{default_sample_dict['item_id']}",
    )
    new_refcode = response.json["item_data"]["refcode"]
    assert new_refcode.startswith("test:")

    assert response.json

    sample_dict = response.json["item_data"]
    sample_dict["synthesis_constituents"] = [
        {
            "item": {"item_id": complicated_sample.item_id, "type": "samples"},
            "quantity": 25.2,
            "unit": "g",
        }
    ]

    response = client.post(
        "/save-item/", json={"item_id": sample_dict["item_id"], "data": sample_dict}
    )

    response = client.get(
        f"/get-item-data/{default_sample_dict['item_id']}",
    )

    complicated_sample_refcode = database.items.find_one({"item_id": complicated_sample.item_id})[
        "refcode"
    ]

    assert complicated_sample.item_id in response.json["parent_items"]
    assert (
        response.json["item_data"]["synthesis_constituents"][0]["item"]["item_id"]
        == complicated_sample.item_id
    )
    assert (
        response.json["item_data"]["synthesis_constituents"][0]["item"]["refcode"]
        == complicated_sample_refcode
    )

    response = client.get(
        f"/get-item-data/{complicated_sample.item_id}",
    )
    assert sample_dict["item_id"] in response.json["child_items"]


@pytest.mark.dependency(depends=["test_saved_sample_has_new_relationships"])
def test_copy_from_sample(client, complicated_sample):
    """Create a sample, add a constituent and save it, then create a new
    sample that copies from the old, potentially adding another consituent.

    """
    complicated_sample.item_id = "new_complicated_sample"
    complicated_sample_json = json.loads(complicated_sample.model_dump_json())
    response = client.post("/new-sample/", json=complicated_sample_json)

    # Test that 201: Created is emitted
    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"

    # Now try to directly make a copy that has the same data with a new ID
    copy_doc = {"item_id": "copy_of_complicated_sample"}
    copy_request = {"new_sample_data": copy_doc, "copy_from_item_id": complicated_sample.item_id}
    response = client.post("/new-sample/", json=copy_request)

    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"

    copy_doc = {"item_id": "copy_of_complicated_sample"}

    response = client.get(
        f"/get-item-data/{copy_doc['item_id']}",
    )

    assert response.json["parent_items"] == [
        "starting_material_1",
        "starting_material_2",
        "starting_material_3",
    ]


@pytest.mark.dependency(depends=["test_copy_from_sample"])
def test_create_multiple_samples(client, complicated_sample):
    samples = [complicated_sample, complicated_sample.model_copy()]
    samples[0].item_id = "another_new_complicated_sample"
    samples[1].item_id = "additional_new_complicated_sample"

    response = client.post(
        "/new-samples/",
        json={"new_sample_datas": [json.loads(s.model_dump_json()) for s in samples]},
    )
    assert response.status_code == 207, response.json
    assert response.json["nsuccess"] == 2, response.json
    assert response.json["nerror"] == 0

    samples = [
        Sample(item_id="one_more_new_complicated_sample"),
        Sample(item_id="and_again_new_complicated_sample"),
    ]

    response = client.post(
        "/new-samples/",
        json={
            "new_sample_datas": [json.loads(s.model_dump_json()) for s in samples],
            "copy_from_item_ids": [
                "another_new_complicated_sample",
                "additional_new_complicated_sample",
            ],
        },
    )

    assert response.status_code == 207, response.json
    assert response.json["nsuccess"] == 2
    assert response.json["nerror"] == 0

    response = client.get("/get-item-data/one_more_new_complicated_sample")
    assert response.status_code == 200
    assert (
        response.json["item_data"]["synthesis_constituents"][0]["item"]["item_id"]
        == "starting_material_1"
    )


@pytest.mark.dependency(depends=["test_create_multiple_samples"])
def test_create_cell(client, default_cell):
    response = client.post("/new-sample/", json=json.loads(default_cell.model_dump_json()))
    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"

    test_id = "copy_of_complicated_cell"

    copy_doc = {
        "item_id": test_id,
        "type": "cells",
        "electrolyte": [
            {"item": {"name": "salt", "chemform": "NaCl"}, "quantity": 100, "unit": "ml"}
        ],
    }
    copy_request = {"new_sample_data": copy_doc, "copy_from_item_id": default_cell.item_id}
    response = client.post("/new-sample/", json=copy_request)
    # Check that the copy retains the old components and the new
    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"
    response = client.get(f"/get-item-data/{test_id}")
    cell = response.json["item_data"]
    assert cell["electrolyte"][0]["item"]["name"] == "inlined reference"
    assert cell["electrolyte"][1]["item"]["name"] == "salt"
    assert cell["electrolyte"][1]["item"]["chemform"] == "NaCl"

    assert (
        cell["positive_electrode"][0]["item"]["item_id"]
        == default_cell.positive_electrode[0].item.item_id
    )
    # The anode has a "real" entry in the db, so it should be looked up properly
    # with dereferenced chemical formula and name, even if it was not provided at link time
    assert cell["negative_electrode"][0]["item"]["name"] == "NaNiO2"
    assert cell["negative_electrode"][0]["item"]["chemform"] == "NaNiO2"


@pytest.mark.dependency(depends=["test_create_cell"])
def test_cell_from_scratch(client):
    cell = {
        "item_id": "test_cell_from_scratch",
        "type": "cells",
        "negative_electrode": [{"quantity": None, "item": {"name": "inline test"}}],
    }

    response = client.post("/new-sample/", json=cell)
    assert response.status_code == 201

    # copy a cell with additional components, where previously there were none
    copy_id = "copy_of_scratch"
    cell.update(
        {
            "item_id": copy_id,
            "positive_electrode": [{"quantity": None, "item": {"name": "inline cathode"}}],
        }
    )
    response = client.post(
        "/new-sample/",
        json={"new_sample_data": cell, "copy_from_item_id": "test_cell_from_scratch"},
    )
    assert response.status_code == 201

    response = client.get(f"/get-item-data/{copy_id}")
    new_cell = response.json["item_data"]
    assert new_cell["negative_electrode"][0]["item"]["name"] == "inline test"
    assert new_cell["positive_electrode"][0]["item"]["name"] == "inline cathode"


@pytest.mark.dependency(depends=["test_create_cell"])
def test_create_collections(client, default_collection, database):
    # Check no collections initially
    response = client.get("/collections")
    assert len(response.json["data"]) == 0, response.json
    assert response.status_code == 200

    # Create an empty collection
    response = client.put(
        "/collections", json={"data": json.loads(default_collection.model_dump_json())}
    )
    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"
    assert response.json["data"]["collection_id"] == "test_collection"
    assert response.json["data"]["title"] == "My Test Collection"
    assert response.json["data"]["num_items"] == 0
    assert response.json["data"]["immutable_id"]

    response = client.get("/collections")
    assert response.status_code == 200
    assert len(response.json["data"]) == 1
    assert response.json["data"][0]["collection_id"] == "test_collection"
    assert response.json["data"][0]["title"] == "My Test Collection"
    assert response.status_code == 200

    # Create a collection with initial items
    new_collection = copy.deepcopy(default_collection)
    new_collection.collection_id = "test_collection_2"

    data = json.loads(new_collection.model_dump_json())
    data.update(
        {
            "starting_members": [
                {"item_id": "copy_of_complicated_cell"},
                {"item_id": "test_cell"},
            ]
        }
    )
    response = client.put("/collections", json={"data": data})
    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"
    assert response.json["data"]["collection_id"] == "test_collection_2"
    assert response.json["data"]["title"] == "My Test Collection"
    assert response.json["data"]["num_items"] == 2
    response = client.get(f"/collections/{new_collection.collection_id}")
    assert response.status_code == 200, response.json
    assert response.json["status"] == "success"
    assert response.json["collection_id"] == "test_collection_2"
    assert response.json["data"]["collection_id"] == "test_collection_2"
    assert response.json["data"]["title"] == "My Test Collection"
    assert response.json["data"]["num_items"] == 2
    ids = {doc["item_id"] for doc in response.json["child_items"]}
    assert ids == {"copy_of_complicated_cell", "test_cell"}
    test_id = ids.pop()
    response = client.get(f"/get-item-data/{test_id}")
    assert response.status_code == 200, response.json
    assert response.json["status"] == "success"
    assert len(response.json["item_data"]["collections"]) == 1
    assert response.json["item_data"]["collections"][0]["collection_id"] == "test_collection_2"

    # Test that collections can be deleted and relationships to items are removed
    deleted_id = database.collections.find_one({"collection_id": new_collection.collection_id})[
        "_id"
    ]
    response = client.delete(f"/collections/{new_collection.collection_id}")
    assert response.status_code == 200, response.json
    assert response.json["status"] == "success"
    response = client.get(f"/collections/{new_collection.collection_id}")
    assert response.status_code == 404, response.json
    test_id = ids.pop()
    assert database.items.find_one({"relationships.immutable_id": deleted_id}) is None
    response = client.get(f"/get-item-data/{test_id}")
    assert response.status_code == 200, response.json
    assert response.json["status"] == "success"
    assert len(response.json["item_data"]["collections"]) == 0

    # remake it for the next test
    response = client.put("/collections", json={"data": data})
    assert response.status_code == 201, response.json
    assert response.json["status"] == "success"
    assert response.json["data"]["collection_id"] == "test_collection_2"
    assert response.json["data"]["title"] == "My Test Collection"
    assert response.json["data"]["num_items"] == 2


@pytest.mark.dependency(depends=["test_create_collections"])
def test_create_collection_with_additional_creators(client, default_collection):
    """`additional_creators` is consumed by the endpoint to populate `creator_ids` and is
    not a field of `Collection` itself, so it must not be passed through to the model.

    Kept explicit so the payload stays valid if unknown fields are rejected outright in
    the future, rather than relying on them being silently ignored.
    """
    collection_id = "test_collection_creators"
    data = json.loads(default_collection.model_dump_json())
    data.update({"collection_id": collection_id, "additional_creators": None})

    response = client.put("/collections", json={"data": data})
    assert response.status_code == 201, response.json
    assert "additional_creators" not in response.json["data"]

    response = client.get(f"/collections/{collection_id}")
    assert response.status_code == 200, response.json
    assert "additional_creators" not in response.json["data"]

    # Remove it again so that the collection counts asserted by later tests still hold.
    assert client.delete(f"/collections/{collection_id}").status_code == 200


@pytest.mark.dependency(depends=["test_create_collections"])
def test_items_added_to_existing_collection(client, default_collection, default_sample_dict):
    # Create a new item that is inside the default collection by passing collection_id
    new_id = "testing_collection_insert_by_id"
    default_sample_dict["item_id"] = new_id
    default_sample_dict["collections"] = [{"collection_id": default_collection.collection_id}]
    response = client.post("/new-sample/", json=default_sample_dict)
    assert response.status_code == 201, response.json
    response = client.get(f"/collections/{default_collection.collection_id}")
    assert response.status_code == 200, response.json
    collection_immutable_id = response.json["data"]["immutable_id"]
    assert new_id in [d["item_id"] for d in response.json["child_items"]]

    # Make sure that a new item that is inside a non-existent collection gives an error
    new_id = "testing_collection_insert_by_id_2"
    default_sample_dict["item_id"] = new_id
    default_sample_dict["collections"] = [{"collection_id": "random_id"}]
    response = client.post("/new-sample/", json=default_sample_dict)
    assert response.status_code == 404, response.json
    response = client.get(f"/get-item-data/{new_id}")
    assert response.status_code == 404, response.json

    # Create a new item that is inside the default collection by passing immutable id
    new_id2 = "testing_collection_insert_by_immutable"
    default_sample_dict["item_id"] = new_id2
    default_sample_dict["collections"] = [{"immutable_id": collection_immutable_id}]
    response = client.post("/new-sample/", json=default_sample_dict)
    assert response.status_code == 201, response.json
    response = client.get(f"/collections/{default_collection.collection_id}")
    assert response.status_code == 200, response.json
    assert new_id2 in [d["item_id"] for d in response.json["child_items"]]

    # Update an existing item with membership of an existing collection
    default_sample_dict["item_id"] = new_id2
    default_sample_dict["collections"] = [
        {"immutable_id": collection_immutable_id},
        {"collection_id": "test_collection_2"},
    ]
    response = client.post("/save-item/", json={"data": default_sample_dict, "item_id": new_id2})
    assert response.status_code == 200, response.json

    response = client.get(f"/get-item-data/{new_id2}")
    assert response.status_code == 200, response.json
    assert "test_collection_2" in [
        d["collection_id"] for d in response.json["item_data"]["collections"]
    ]
    assert default_collection.collection_id in [
        d["collection_id"] for d in response.json["item_data"]["collections"]
    ]

    # Update an existing item with deleted membership of an existing collection
    default_sample_dict["item_id"] = new_id2
    default_sample_dict["collections"] = [
        {"collection_id": "test_collection_2"},
    ]
    response = client.post("/save-item/", json={"data": default_sample_dict, "item_id": new_id2})
    assert response.status_code == 200, response.json

    response = client.get(f"/get-item-data/{new_id2}")
    assert response.status_code == 200, response.json
    assert "test_collection_2" in [
        d["collection_id"] for d in response.json["item_data"]["collections"]
    ]
    assert default_collection.collection_id not in [
        d["collection_id"] for d in response.json["item_data"]["collections"]
    ]

    # Update an existing item with a non-existent collection
    default_sample_dict["item_id"] = new_id2
    default_sample_dict["collections"] = [
        {"collection_id": "test_collection_3"},
    ]

    response = client.post("/save-item/", json={"data": default_sample_dict, "item_id": new_id2})
    assert response.status_code == 200, response.json

    response = client.get(f"/get-item-data/{new_id2}")
    assert response.status_code == 200, response.json
    assert "test_collection_2" in [
        d["collection_id"] for d in response.json["item_data"]["collections"]
    ], (
        "Existing accessible collection should be preserved when user tries to add non-existent collection"
    )
    assert len(response.json["item_data"]["collections"]) == 1, (
        "Should only have the one existing collection"
    )

    # Check that sending same collection multiple times doesn't lead to duplicates
    default_sample_dict["item_id"] = new_id2
    default_sample_dict["collections"] = [
        {"collection_id": "test_collection_2"},
    ]
    response = client.post("/save-item/", json={"data": default_sample_dict, "item_id": new_id2})
    assert response.status_code == 200, response.json

    response = client.get(f"/get-item-data/{new_id2}")
    assert response.status_code == 200, response.json
    assert "test_collection_2" in [
        d["collection_id"] for d in response.json["item_data"]["collections"]
    ]
    assert len(response.json["item_data"]["collections"]) == 1
    assert (
        len([d for d in response.json["item_data"]["relationships"] if d["type"] == "collections"])
        == 1
    )


@pytest.mark.dependency()
def test_add_items_to_collection_not_found(client):
    collection_id = "invalid_collection_id"

    response = client.post(f"/collections/{collection_id}", json={"data": {"refcodes": []}})
    assert response.status_code == 404
    assert response.json["message"] == "Collection not found"


@pytest.mark.dependency(depends=["test_add_items_to_collection_not_found"])
def test_add_items_to_collection_no_items(client, default_collection):
    response = client.post(
        f"/collections/{default_collection.collection_id}", json={"data": {"refcodes": []}}
    )

    assert response.status_code == 400
    assert response.json["message"] == "No item provided"


@pytest.mark.dependency(depends=["test_add_items_to_collection_no_items"])
def test_add_items_to_collection_no_matching_items(client, default_collection):
    refcodes = ["item123", "item456"]

    response = client.post(
        f"/collections/{default_collection.collection_id}", json={"data": {"refcodes": refcodes}}
    )
    assert response.status_code == 404
    assert response.json["message"] == "No matching items found"


@pytest.mark.dependency(depends=["test_add_items_to_collection_no_matching_items"])
def test_add_items_to_collection_success(client, default_collection, example_items):
    refcodes = [
        item["refcode"] for item in example_items if item["item_id"] in {"12345", "sample_1"}
    ]

    response = client.post(
        f"/collections/{default_collection.collection_id}",
        json={"data": {"refcodes": refcodes}},
    )

    assert response.status_code == 200
    assert response.json["status"] == "success"

    response = client.get(f"/collections/{default_collection.collection_id}")
    assert response.status_code == 200

    collection_data = response.json
    child_refcodes = [item["refcode"] for item in collection_data["child_items"]]

    assert all(refcode in child_refcodes for refcode in refcodes)


@pytest.mark.dependency()
def test_remove_items_from_collection_success(
    client, database, default_sample_dict, default_collection
):
    """Test successfully removing items from a collection."""
    sample_1_dict = default_sample_dict.copy()
    sample_1_dict["item_id"] = "test_sample_remove_1"
    sample_1_dict["collections"] = []

    sample_2_dict = default_sample_dict.copy()
    sample_2_dict["item_id"] = "test_sample_remove_2"
    sample_2_dict["collections"] = []

    for sample_dict in [sample_1_dict, sample_2_dict]:
        response = client.post("/new-sample/", json=sample_dict)
        assert response.status_code == 201

    collection_dict = default_collection.model_dump()
    collection_dict["collection_id"] = "test_collection_remove"
    response = client.put("/collections", json={"data": collection_dict})
    assert response.status_code == 201

    collection_from_db = database.collections.find_one({"collection_id": "test_collection_remove"})
    collection_object_id = collection_from_db["_id"]

    item_ids = [sample_1_dict["item_id"], sample_2_dict["item_id"]]

    for item_id in item_ids:
        database.items.update_one(
            {"item_id": item_id},
            {
                "$push": {
                    "relationships": {
                        "type": "collections",
                        "immutable_id": collection_object_id,
                    }
                }
            },
        )

    for item_id in item_ids:
        item = database.items.find_one({"item_id": item_id})
        assert item is not None
        collection_relationships = [
            rel for rel in item.get("relationships", []) if rel.get("type") == "collections"
        ]
        assert len(collection_relationships) == 1

    item_1_refcode = client.get(f"/get-item-data/{sample_1_dict['item_id']}").json["item_data"][
        "refcode"
    ]
    item_2_refcode = client.get(f"/get-item-data/{sample_2_dict['item_id']}").json["item_data"][
        "refcode"
    ]
    refcodes = [item_1_refcode, item_2_refcode]

    response = client.delete(
        "/collections/test_collection_remove/items", json={"refcodes": refcodes}
    )

    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "success"
    assert data["removed_count"] == 2

    for item_id in item_ids:
        item = database.items.find_one({"item_id": item_id})
        assert item is not None
        collection_relationships = [
            rel for rel in item.get("relationships", []) if rel.get("type") == "collections"
        ]
        assert len(collection_relationships) == 0


@pytest.mark.dependency()
def test_remove_items_from_collection_not_found(client):
    """Test removing items from non-existent collection."""
    response = client.delete(
        "/collections/nonexistent_collection/items", json={"refcodes": ["refcode1", "refcode2"]}
    )

    assert response.status_code == 404
    data = response.get_json()
    assert data["message"] == "Collection not found"


@pytest.mark.dependency()
def test_remove_items_from_collection_no_items_provided(client, default_collection):
    """Test removing with no item IDs provided."""
    collection_dict = default_collection.model_dump()
    collection_dict["collection_id"] = "test_collection_empty_items"
    response = client.put("/collections", json={"data": collection_dict})
    assert response.status_code == 201

    collection_id = collection_dict["collection_id"]
    response = client.delete(f"/collections/{collection_id}/items", json={"refcodes": []})

    assert response.status_code == 400
    data = response.get_json()
    assert data["message"] == "No refcodes provided"


@pytest.mark.dependency()
def test_remove_items_from_collection_no_matching_items(client, default_collection):
    """Test removing items that don't exist."""
    collection_dict = default_collection.model_dump()
    collection_dict["collection_id"] = "test_collection_no_match"
    response = client.put("/collections", json={"data": collection_dict})
    assert response.status_code == 201

    collection_id = collection_dict["collection_id"]
    response = client.delete(
        f"/collections/{collection_id}/items",
        json={"refcodes": ["nonexistent_refcode_1", "nonexistent_refcode_2"]},
    )

    assert response.status_code == 404
    data = response.get_json()
    assert data["status"] == "error"
    assert data["message"] == "No matching items found."


@pytest.mark.dependency()
def test_remove_items_from_collection_partial_success(
    client, database, default_sample_dict, default_collection
):
    """Test removing items where some exist in collection and some don't."""
    sample_dict = default_sample_dict.copy()
    sample_dict["item_id"] = "test_sample_partial"
    sample_dict["collections"] = []

    response = client.post("/new-sample/", json=sample_dict)
    assert response.status_code == 201

    collection_dict = default_collection.model_dump()
    collection_dict["collection_id"] = "test_collection_partial"
    response = client.put("/collections", json={"data": collection_dict})
    assert response.status_code == 201

    collection_from_db = database.collections.find_one({"collection_id": "test_collection_partial"})
    collection_object_id = collection_from_db["_id"]

    item_id = sample_dict["item_id"]

    database.items.update_one(
        {"item_id": item_id},
        {
            "$push": {
                "relationships": {
                    "type": "collections",
                    "immutable_id": collection_object_id,
                }
            }
        },
    )

    item = database.items.find_one({"item_id": item_id})
    collection_relationships = [
        rel for rel in item.get("relationships", []) if rel.get("type") == "collections"
    ]
    assert len(collection_relationships) == 1

    item_refcode = client.get(f"/get-item-data/{sample_dict['item_id']}").json["item_data"][
        "refcode"
    ]

    response = client.delete(
        "/collections/test_collection_partial/items",
        json={"refcodes": [item_refcode, "nonexistent_refcode"]},
    )

    assert response.status_code == 207
    data = response.get_json()
    assert data["status"] == "partial-success"
    assert "Only 1 items updated" in data["message"]

    item = database.items.find_one({"item_id": item_id})
    collection_relationships = [
        rel for rel in item.get("relationships", []) if rel.get("type") == "collections"
    ]
    assert len(collection_relationships) == 0


@pytest.mark.dependency(depends=["test_create_collections"])
def test_copy_sample_and_add_to_collection(client, default_sample_dict, default_collection):
    original_sample = default_sample_dict.copy()
    original_sample["item_id"] = "original_for_copy_test"
    original_sample["name"] = "Original sample"

    response = client.post("/new-sample/", json=original_sample)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    collection_dict = default_collection.model_dump().copy()
    collection_dict["collection_id"] = "test_copy_collection"
    response = client.put("/collections", json={"data": collection_dict})
    assert response.status_code == 201
    assert response.json["status"] == "success"

    copy_request = {
        "item_id": "copied_in_collection",
        "type": default_sample_dict["type"],
        "collections": [{"collection_id": "test_copy_collection"}],
        "copy_from_item_id": "original_for_copy_test",
    }
    response = client.post("/new-sample/", json=copy_request)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    response = client.get("/get-item-data/copied_in_collection")
    assert response.status_code == 200
    item_data = response.json["item_data"]
    assert item_data["item_id"] == "copied_in_collection"

    response = client.get("/collections/test_copy_collection")
    assert response.status_code == 200
    child_items = response.json["child_items"]
    assert any(item["item_id"] == "copied_in_collection" for item in child_items)
    assert not any(item["item_id"] == "original_for_copy_test" for item in child_items)


@pytest.mark.dependency(depends=["test_copy_sample_and_add_to_collection"])
def test_copy_sample_from_collection_to_different_collection(
    client, default_sample_dict, default_collection
):
    collection1_dict = default_collection.model_dump().copy()
    collection1_dict["collection_id"] = "collection_1"
    response = client.put("/collections", json={"data": collection1_dict})
    assert response.status_code == 201

    collection2_dict = default_collection.model_dump().copy()
    collection2_dict["collection_id"] = "collection_2"
    response = client.put("/collections", json={"data": collection2_dict})
    assert response.status_code == 201

    original_sample = default_sample_dict.copy()
    original_sample["item_id"] = "sample_in_collection1"
    original_sample["collections"] = [{"collection_id": "collection_1"}]

    response = client.post("/new-sample/", json=original_sample)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    response = client.get("/collections/collection_1")
    assert response.status_code == 200
    assert any(item["item_id"] == "sample_in_collection1" for item in response.json["child_items"])

    copy_request = {
        "item_id": "sample_in_collection2",
        "type": default_sample_dict["type"],
        "collections": [{"collection_id": "collection_2"}],
        "copy_from_item_id": "sample_in_collection1",
    }
    response = client.post("/new-sample/", json=copy_request)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    response = client.get("/collections/collection_2")
    assert response.status_code == 200
    assert any(item["item_id"] == "sample_in_collection2" for item in response.json["child_items"])

    response = client.get("/collections/collection_1")
    assert response.status_code == 200
    child_items = response.json["child_items"]
    assert not any(item["item_id"] == "sample_in_collection2" for item in child_items)
    assert any(item["item_id"] == "sample_in_collection1" for item in child_items)


@pytest.mark.dependency(depends=["test_copy_sample_from_collection_to_different_collection"])
def test_copy_sample_without_copying_collections(client, default_sample_dict, default_collection):
    collection_dict = default_collection.model_dump().copy()
    collection_dict["collection_id"] = "test_no_auto_copy_collection"
    response = client.put("/collections", json={"data": collection_dict})
    assert response.status_code == 201

    original_sample = default_sample_dict.copy()
    original_sample["item_id"] = "original_in_collection"
    original_sample["collections"] = [{"collection_id": "test_no_auto_copy_collection"}]

    response = client.post("/new-sample/", json=original_sample)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    copy_request = {
        "item_id": "copy_without_collection",
        "type": default_sample_dict["type"],
        "copy_from_item_id": "original_in_collection",
    }
    response = client.post("/new-sample/", json=copy_request)
    assert response.status_code == 201
    assert response.json["status"] == "success"

    response = client.get("/collections/test_no_auto_copy_collection")
    assert response.status_code == 200
    child_items = response.json["child_items"]
    assert not any(item["item_id"] == "copy_without_collection" for item in child_items)
    assert any(item["item_id"] == "original_in_collection" for item in child_items)


@pytest.mark.dependency(depends=["test_copy_sample_without_copying_collections"])
def test_collections_permissions(client, admin_client, default_sample_dict, default_collection):
    new_sample = default_sample_dict.copy()
    new_sample["item_id"] = "permissions_test_sample"
    new_sample["collections"] = []

    response = client.post("/new-sample/", json=new_sample)
    assert response.status_code == 201
    assert response.json["status"] == "success"
    refcode = response.json["sample_list_entry"]["refcode"]

    admin_collection = default_collection.model_dump().copy()
    admin_collection["collection_id"] = "admin_only_collection"
    response = admin_client.put("/collections", json={"data": admin_collection})

    response = admin_client.post(
        "/collections/admin_only_collection", json={"data": {"refcodes": [refcode]}}
    )
    assert response.status_code == 200, response.json

    response = admin_client.get(f"/items/{refcode}?sudo=1")
    assert response.status_code == 200
    assert response.json["status"] == "success"
    assert response.json["item_data"]["collections"][0]["collection_id"] == "admin_only_collection"
    assert len(response.json["item_data"]["relationships"]) == 1

    response = client.get(f"/items/{refcode}")
    assert response.status_code == 200
    assert response.json["status"] == "success"
    assert response.json["item_data"]["collections"] == []

    response = client.post(
        "/save-item/",
        json={"item_id": new_sample["item_id"], "data": {"description": "Updated description"}},
    )
    assert response.status_code == 200
    assert response.json["status"] == "success"

    response = client.get(f"/items/{refcode}")
    assert response.json["item_data"]["description"] == "Updated description"
    assert len(response.json["item_data"]["relationships"]) == 0

    response = admin_client.get(f"/items/{refcode}?sudo=1")
    assert response.json["item_data"]["description"] == "Updated description"
    assert len(response.json["item_data"]["relationships"]) == 1


def test_new_sample_with_malformed_constituent_returns_400(client, default_sample_dict):
    """A POST to /new-sample/ with a constituent that has no refcode, item_id,
    or name should be rejected with a 400 rather than crashing in
    entry_reference_lookup."""
    bad_sample = copy.deepcopy(default_sample_dict)
    bad_sample["item_id"] = "bad_constituent_sample"
    bad_sample["synthesis_constituents"] = [
        {"item": {"type": "starting_materials"}, "quantity": 1, "unit": "g"}
    ]

    response = client.post("/new-sample/", json=bad_sample)
    assert response.status_code == 400, response.json


def test_save_item_with_malformed_constituent_returns_400(client, default_sample_dict):
    """A POST to /save-item/ that introduces a malformed constituent should be
    rejected with a 400 rather than crashing in entry_reference_lookup."""
    sample = copy.deepcopy(default_sample_dict)
    sample["item_id"] = "save_bad_constituent_sample"
    response = client.post("/new-sample/", json=sample)
    assert response.status_code == 201, response.json

    response = client.post(
        "/save-item/",
        json={
            "item_id": sample["item_id"],
            "data": {
                "synthesis_constituents": [
                    {"item": {"type": "starting_materials"}, "quantity": 1, "unit": "g"}
                ]
            },
        },
    )
    assert response.status_code == 400, response.json
    assert response.json["status"] == "error"


def test_clearing_field_via_save_item_persists_to_db(client):
    """Setting a field then clearing it (setting to None) via save-item must
    actually clear it in MongoDB. Fails if exclude_none=True strips the None
    from the $set payload, leaving the old value untouched."""
    item_id = "clear_field_test"
    response = client.post(
        "/new-sample/",
        json={"name": "Clear field test", "item_id": item_id, "type": "samples"},
    )
    assert response.status_code == 201, response.json

    # Set molar_mass and save.
    item_data = client.get(f"/get-item-data/{item_id}").json["item_data"]
    item_data["molar_mass"] = 123.45
    assert (
        client.post("/save-item/", json={"item_id": item_id, "data": item_data}).status_code == 200
    )

    assert client.get(f"/get-item-data/{item_id}").json["item_data"]["molar_mass"] == 123.45

    # Now clear molar_mass and save again.
    item_data = client.get(f"/get-item-data/{item_id}").json["item_data"]
    item_data["molar_mass"] = None
    assert (
        client.post("/save-item/", json={"item_id": item_id, "data": item_data}).status_code == 200
    )

    result = client.get(f"/get-item-data/{item_id}").json["item_data"].get("molar_mass")
    assert result is None, (
        f"molar_mass should be None after being cleared but got {result!r}; "
        "exclude_none=True in save_item is stripping the None from the $set payload"
    )


def test_get_item_with_malformed_stored_constituent_returns_500(client, database, user_id):
    """If an item with a malformed constituent ended up in the database (e.g.
    from an older write path), GET should surface it as a server-side
    data-integrity error (500) rather than blaming the caller with a 400."""
    from pydatalab.models.utils import generate_unique_refcode

    bad_doc = {
        "item_id": "stored_bad_constituent_sample",
        "refcode": generate_unique_refcode(),
        "type": "samples",
        "name": "bad",
        "date": datetime.datetime(1970, 2, 1, tzinfo=datetime.timezone.utc),
        "creator_ids": [user_id],
        "synthesis_constituents": [
            {"item": {"type": "starting_materials"}, "quantity": 1, "unit": "g"}
        ],
    }
    database.items.insert_one(bad_doc)

    try:
        response = client.get(f"/get-item-data/{bad_doc['item_id']}")
        assert response.status_code == 500, response.json
        assert response.json["status"] == "error"
    finally:
        database.items.delete_one({"item_id": bad_doc["item_id"]})


@pytest.mark.dependency(depends=["test_create_collections"])
def test_save_item_collection_change_preserves_other_relationships(
    client, database, default_collection
):
    """Check that changing an item's collections via `/save-item/` retargets only the
    collection relationships, leaving other relationships intact.
    """
    collection_dict = json.loads(default_collection.model_dump_json())
    collection_dict["collection_id"] = "test_collection_rels_a"
    response = client.put("/collections", json={"data": collection_dict})
    assert response.status_code == 201, response.json
    collection_a_id = database.collections.find_one({"collection_id": "test_collection_rels_a"})[
        "_id"
    ]

    collection_dict = json.loads(default_collection.model_dump_json())
    collection_dict["collection_id"] = "test_collection_rels_b"
    response = client.put("/collections", json={"data": collection_dict})
    assert response.status_code == 201, response.json
    collection_b_id = database.collections.find_one({"collection_id": "test_collection_rels_b"})[
        "_id"
    ]

    response = client.post("/new-sample/", json={"item_id": "rels_parent", "type": "samples"})
    assert response.status_code == 201, response.json

    response = client.post(
        "/new-sample/",
        json={
            "item_id": "rels_child",
            "type": "samples",
            "synthesis_constituents": [
                {"item": {"item_id": "rels_parent", "type": "samples"}, "quantity": None}
            ],
            "collections": [{"collection_id": "test_collection_rels_a"}],
        },
    )
    assert response.status_code == 201, response.json

    item = database.items.find_one({"item_id": "rels_child"})
    assert [r["immutable_id"] for r in item["relationships"] if r["type"] == "collections"] == [
        collection_a_id
    ]
    assert [
        r["item_id"]
        for r in item["relationships"]
        if r["relation"] == RelationshipType.PARENT.value
    ] == ["rels_parent"]

    # Saving without a `collections` key must leave collection membership untouched
    response = client.get("/get-item-data/rels_child")
    assert response.status_code == 200, response.json
    updated_data = response.json["item_data"]
    updated_data.pop("collections", None)
    updated_data["description"] = "no collections key in this payload"
    response = client.post("/save-item/", json={"data": updated_data, "item_id": "rels_child"})
    assert response.status_code == 200, response.json

    item = database.items.find_one({"item_id": "rels_child"})
    assert [r["immutable_id"] for r in item["relationships"] if r["type"] == "collections"] == [
        collection_a_id
    ]
    assert [
        r["item_id"]
        for r in item["relationships"]
        if r["relation"] == RelationshipType.PARENT.value
    ] == ["rels_parent"]

    # Swapping collection A for B must retarget the collection relationship only
    response = client.get("/get-item-data/rels_child")
    assert response.status_code == 200, response.json
    updated_data = response.json["item_data"]
    updated_data["collections"] = [{"collection_id": "test_collection_rels_b"}]
    response = client.post("/save-item/", json={"data": updated_data, "item_id": "rels_child"})
    assert response.status_code == 200, response.json

    item = database.items.find_one({"item_id": "rels_child"})
    assert [r["immutable_id"] for r in item["relationships"] if r["type"] == "collections"] == [
        collection_b_id
    ]
    assert [
        r["item_id"]
        for r in item["relationships"]
        if r["relation"] == RelationshipType.PARENT.value
    ] == ["rels_parent"]

    # Clearing collections must drop every collection relationship, but only those
    response = client.get("/get-item-data/rels_child")
    assert response.status_code == 200, response.json
    updated_data = response.json["item_data"]
    updated_data["collections"] = []
    response = client.post("/save-item/", json={"data": updated_data, "item_id": "rels_child"})
    assert response.status_code == 200, response.json

    item = database.items.find_one({"item_id": "rels_child"})
    assert [r for r in item["relationships"] if r["type"] == "collections"] == []
    assert [
        r["item_id"]
        for r in item["relationships"]
        if r["relation"] == RelationshipType.PARENT.value
    ] == ["rels_parent"]


def test_save_item_with_collection_from_search(client, database):
    """Regression test for #2169: collection references from `/search-collections/`
    carry extra fields that may not match the stored collection (e.g., an older
    collection with no stored `relationships`), which previously caused the collection
    to be silently dropped on save.

    """
    collection_id = "test_collection_2169"
    item_id = "test_sample_2169"
    response = client.put(
        "/collections", json={"data": {"collection_id": collection_id, "title": "Test"}}
    )
    assert response.status_code == 201, response.json
    database.collections.update_one(
        {"collection_id": collection_id}, {"$unset": {"relationships": ""}}
    )

    response = client.post(
        "/new-sample/", json={"new_sample_data": {"item_id": item_id, "type": "samples"}}
    )
    assert response.status_code == 201, response.json

    response = client.get(f"/search-collections/?query={collection_id}")
    assert response.status_code == 200, response.json
    found = response.json["data"]
    assert len(found) == 1

    item = client.get(f"/get-item-data/{item_id}").json["item_data"]
    item["collections"] = found
    response = client.post("/save-item/", json={"item_id": item_id, "data": item})
    assert response.status_code == 200, response.json

    item = client.get(f"/get-item-data/{item_id}").json["item_data"]
    assert [c["collection_id"] for c in item["collections"]] == [collection_id]


@pytest.mark.parametrize("group_can_read", [False, True])
def test_save_item_keeps_collections_user_cannot_edit(
    client,
    another_client,
    admin_client,
    database,
    user_id,
    another_user_id,
    group_id,
    group_can_read,
):
    """Saving an item must never remove it from collections that the user cannot edit, whether
    or not they can see them, but can still change those that they can edit."""
    suffix = "shared" if group_can_read else "private"

    def make_collection(test_client, collection_id):
        response = test_client.put("/collections", json={"data": {"collection_id": collection_id}})
        assert response.status_code == 201
        return response.json["data"]["immutable_id"]

    def stored_collections():
        item = database.items.find_one({"item_id": item_id})
        return {
            str(rel["immutable_id"])
            for rel in item["relationships"]
            if rel["type"] == "collections"
        }

    def save(collections=None):
        """Save the item as the web app does, optionally changing its collections."""
        data = another_client.get(f"/get-item-data/{item_id}").json["item_data"]
        data["description"] = f"Saved with {collections}"
        if collections is not None:
            data["collections"] = [{"immutable_id": c} for c in collections]
        response = another_client.post("/save-item/", json={"item_id": item_id, "data": data})
        assert response.status_code == 200

    item_id = f"item-in-{suffix}-collection"
    not_editable = make_collection(client, f"{suffix}-collection")
    editable = make_collection(another_client, f"{suffix}-editable-collection")

    if group_can_read:
        response = admin_client.patch(
            f"/collections/{suffix}-collection/permissions",
            json={"groups": [{"immutable_id": str(group_id)}]},
        )
        assert response.status_code == 200

    response = client.post(
        "/new-sample/",
        json={
            "type": "samples",
            "item_id": item_id,
            "collections": [{"immutable_id": not_editable}],
        },
    )
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]
    response = client.patch(
        f"/items/{refcode}/permissions",
        json={"creators": [{"immutable_id": str(u)} for u in (user_id, another_user_id)]},
    )
    assert response.status_code == 200

    save()
    assert stored_collections() == {not_editable}

    save([editable])
    assert stored_collections() == {not_editable, editable}

    # An ordinary save, without changing any collections
    save()
    assert stored_collections() == {not_editable, editable}

    # Collections that can be edited can still be removed, but others cannot
    save([])
    assert stored_collections() == {not_editable}
