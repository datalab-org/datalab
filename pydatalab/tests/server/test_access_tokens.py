"""Tests that an access token only gives access to the item it was issued for."""

import datetime
import random
from hashlib import sha512

import pytest
from bson import ObjectId


@pytest.fixture()
def create_item(client, database):
    """Create items as the normal user, and remove them and their tokens afterwards."""
    refcodes = []

    def _create(item_id):
        response = client.post("/new-sample/", json={"item_id": item_id, "type": "samples"})
        assert response.status_code == 201, response.json
        refcodes.append(response.json["sample_list_entry"]["refcode"])
        return refcodes[-1]

    yield _create

    database.items.delete_many({"refcode": {"$in": refcodes}})
    database.api_keys.delete_many({"refcode": {"$in": refcodes}, "type": "access_token"})


def _insert_token(database, refcode, user_id, created_at, **extra):
    token = f"token-{ObjectId()}"
    database.api_keys.insert_one(
        {
            "token": sha512(token.encode("utf-8")).hexdigest(),
            "refcode": refcode,
            "user": user_id,
            "active": True,
            "created_at": created_at,
            "expires_at": None,
            "version": 1,
            "type": "access_token",
            **extra,
        }
    )
    return token


def test_issued_token_records_its_item(client, unauthenticated_client, database, create_item):
    refcode = create_item("token-records-item")
    response = client.post(f"/items/{refcode}/issue-access-token")
    assert response.status_code == 201

    item = database.items.find_one({"refcode": refcode})
    stored = database.api_keys.find_one({"refcode": refcode, "type": "access_token"})
    assert stored["item_immutable_id"] == item["_id"]

    short = refcode.split(":")[1]
    for code in (refcode, short):
        url = f"/items/{code}?at={response.json['token']}"
        assert unauthenticated_client.get(url).status_code == 200
    assert client.get(f"/items/{refcode}/access-token-info").json["has_token"] is True


def test_token_issued_for_another_item_is_rejected(
    client, unauthenticated_client, database, create_item, another_user_id
):
    """A token stays with its item, even if a different item has the same refcode later."""
    refcode = create_item("token-other-item")
    now = datetime.datetime.now(tz=datetime.timezone.utc)
    token = _insert_token(
        database,
        refcode,
        another_user_id,
        now + datetime.timedelta(minutes=1),
        item_immutable_id=ObjectId(),
    )
    assert unauthenticated_client.get(f"/items/{refcode}?at={token}").status_code == 401
    assert client.get(f"/items/{refcode}/access-token-info").json["has_token"] is False


@pytest.mark.parametrize("stored_id", [{}, {"item_immutable_id": None}])
def test_tokens_without_an_item_id(
    client, unauthenticated_client, database, create_item, another_user_id, stored_id
):
    """Tokens from earlier versions keep working, unless they are older than the item."""
    refcode = create_item("token-legacy")
    created = database.items.find_one({"refcode": refcode})["_id"].generation_time

    old = _insert_token(
        database, refcode, another_user_id, created - datetime.timedelta(seconds=1), **stored_id
    )
    assert unauthenticated_client.get(f"/items/{refcode}?at={old}").status_code == 401
    assert client.get(f"/items/{refcode}/access-token-info").json["has_token"] is False

    valid = _insert_token(
        database, refcode, another_user_id, created + datetime.timedelta(seconds=1), **stored_id
    )
    assert unauthenticated_client.get(f"/items/{refcode}?at={valid}").status_code == 200
    assert unauthenticated_client.get(f"/items/{refcode}?at={old}").status_code == 401
    assert client.get(f"/items/{refcode}/access-token-info").json["has_token"] is True


def test_refcodes_do_not_depend_on_the_random_module():
    from pydatalab.models.utils import random_uppercase

    state = random.getstate()
    try:
        random.seed(0)
        first = [random_uppercase() for _ in range(5)]
        random.seed(0)
        assert [random_uppercase() for _ in range(5)] != first
    finally:
        random.setstate(state)
    assert all(len(code) == 6 and code.isalpha() and code.isupper() for code in first)
