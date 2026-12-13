"""Tests that failed requests return the standard JSON error body, with a client error
status code where the request itself was at fault."""

import datetime
import io

import jwt
import pytest

from pydatalab.config import CONFIG


def _assert_error(response, status_code: int, title: str, message: str = ""):
    assert response.status_code == status_code, response.get_data(as_text=True)
    assert response.json["status"] == "error"
    assert response.json["title"] == title
    assert message in response.json["message"]


def test_permission_decorator_errors(client, unauthenticated_client):
    _assert_error(unauthenticated_client.get("/samples/"), 401, "Unauthorized", "Unauthorized")
    _assert_error(unauthenticated_client.get("/users"), 401, "Unauthorized", "Unauthorized")
    _assert_error(client.get("/users"), 403, "Forbidden", "Insufficient privileges")
    _assert_error(
        client.get("/items/test:ABCDEF?at=bad"), 401, "Unauthorized", "Invalid access token"
    )


@pytest.mark.parametrize("field", ["creators", "groups"])
def test_malformed_permissions_update(client, field):
    item_id = f"malformed-permissions-{field}"
    response = client.post("/new-sample/", json={"type": "samples", "item_id": item_id})
    assert response.status_code == 201
    refcode = response.json["sample_list_entry"]["refcode"]
    response = client.put("/collections", json={"data": {"collection_id": item_id}})
    assert response.status_code == 201

    for url in (f"/items/{refcode}/permissions", f"/collections/{item_id}/permissions"):
        _assert_error(
            client.patch(url, json={field: "not-a-list"}),
            400,
            "BadRequest",
            f"Invalid {field} list provided",
        )


def test_collection_errors(client):
    response = client.put("/collections", json={"data": {"collection_id": "collection-errors"}})
    assert response.status_code == 201

    _assert_error(
        client.put("/collections", json={"data": {"collection_id": "bad id!"}}),
        400,
        "BadRequest",
        "Unable to create new collection",
    )
    _assert_error(
        client.put(
            "/collections",
            json={"data": {"collection_id": "x"}, "copy_from_collection_id": "collection-errors"},
        ),
        501,
        "NotImplemented",
    )
    _assert_error(
        client.patch("/collections/collection-errors", json={"data": {}}),
        400,
        "BadRequest",
        "Unable to find any data",
    )
    _assert_error(
        client.patch("/collections/collection-errors", json={"data": {"title": ["not", "str"]}}),
        400,
        "BadRequest",
        "Unable to update item",
    )


def test_file_errors(client, another_client):
    response = client.post("/new-sample/", json={"type": "samples", "item_id": "file-errors"})
    assert response.status_code == 201

    def upload(replace_file):
        return another_client.post(
            "/upload-file/",
            content_type="multipart/form-data",
            data={
                "item_id": "file-errors",
                "file": (io.BytesIO(b"contents"), "test.txt"),
                "replace_file": replace_file,
            },
        )

    missing_file_id = "0" * 24
    _assert_error(upload("null"), 404, "NotFound", "No item 'file-errors' found")
    _assert_error(upload(missing_file_id), 404, "NotFound", f"No file {missing_file_id!r} found")
    _assert_error(
        another_client.post(
            "/delete-file-from-sample/", json={"item_id": "file-errors", "file_id": missing_file_id}
        ),
        403,
        "Forbidden",
        "Not authorized to perform file removal",
    )


def test_magic_link_token_errors(unauthenticated_client, database):
    def store(key, **payload):
        token = jwt.encode({"email": "errors@example.org", **payload}, key, algorithm="HS256")
        database.magic_links.insert_one({"jwt": token})
        return token

    now = datetime.datetime.now(tz=datetime.timezone.utc)
    hour = datetime.timedelta(hours=1)
    expired = store(CONFIG.SECRET_KEY, exp=now - hour)
    wrong_key = store("a-different-secret-key-" * 4, exp=now + hour)
    no_expiry = store(CONFIG.SECRET_KEY)

    for url, message in (
        ("/login/email", "Token not provided"),
        ("/login/email?token=unknown", "Token not found"),
        (f"/login/email?token={expired}", "Token expired"),
        (f"/login/email?token={wrong_key}", "Token is not valid"),
        (f"/login/email?token={no_expiry}", "Token is not valid"),
    ):
        _assert_error(unauthenticated_client.get(url), 400, "BadRequest", message)
