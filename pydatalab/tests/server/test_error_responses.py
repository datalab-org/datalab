# This file was edited with the assistance of an AI model and requires human review from the contributor.

"""Tests that failed requests return the standard JSON error body, with a client error
status code where the request itself was at fault."""

import datetime
import io
from unittest.mock import patch

import jwt
import pytest
from pymongo.errors import DuplicateKeyError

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

    for body, message in (
        ({}, "Token not provided"),
        ({"token": {"$ne": None}}, "Token not provided"),
        ({"token": "unknown"}, "This link has already been used or is not valid"),
        ({"token": expired}, "Token expired"),
        ({"token": wrong_key}, "Token is not valid"),
        ({"token": no_expiry}, "Token is not valid"),
    ):
        response = unauthenticated_client.post("/login/email", json=body)
        _assert_error(response, 400, "BadRequest", message)


def test_request_body_size_limits(app, client, unauthenticated_client, monkeypatch):
    """Bodies on non-upload routes (e.g., JSON, which is read fully into memory) are limited
    to `MAX_JSON_CONTENT_LENGTH`; only file uploads may use the larger `MAX_CONTENT_LENGTH`."""
    monkeypatch.setattr(CONFIG, "MAX_JSON_CONTENT_LENGTH", 1024)
    large_json = {"email": "test@example.com", "padding": ["x"] * 1024}

    # Anonymous routes are rejected before the body is parsed
    _assert_error(
        unauthenticated_client.post("/login/magic-link", json=large_json),
        413,
        "RequestEntityTooLarge",
        "Request body is too large",
    )
    # ...as are authenticated JSON routes
    _assert_error(
        client.post(
            "/new-sample/", json={"type": "samples", "item_id": "size-limit", **large_json}
        ),
        413,
        "RequestEntityTooLarge",
        "Request body is too large",
    )

    # Small JSON bodies are fine
    response = client.post("/new-sample/", json={"type": "samples", "item_id": "size-limit"})
    assert response.status_code == 201, response.json

    # File uploads larger than `MAX_JSON_CONTENT_LENGTH` still succeed
    response = client.post(
        "/upload-file/",
        content_type="multipart/form-data",
        data={
            "item_id": "size-limit",
            "file": (io.BytesIO(b"x" * 10_000), "large.txt"),
            "replace_file": "null",
        },
    )
    assert response.status_code == 201, response.json

    # ...up to `MAX_CONTENT_LENGTH`
    monkeypatch.setitem(app.config, "MAX_CONTENT_LENGTH", 2048)
    _assert_error(
        client.post(
            "/upload-file/",
            content_type="multipart/form-data",
            data={
                "item_id": "size-limit",
                "file": (io.BytesIO(b"x" * 10_000), "large.txt"),
                "replace_file": "null",
            },
        ),
        413,
        "RequestEntityTooLarge",
        "Uploaded file is too large",
    )


@pytest.mark.parametrize("padded_id", ["{} ", " {}", "\t{}\n"])
def test_collection_id_is_unique_after_stripping(client, another_client, database, padded_id):
    collection_id = f"stripped-collection-{len(padded_id)}-{padded_id.index('{')}"
    response = client.put("/collections", json={"data": {"collection_id": collection_id}})
    assert response.status_code == 201

    for c in (client, another_client):
        _assert_error(
            c.put(
                "/collections", json={"data": {"collection_id": padded_id.format(collection_id)}}
            ),
            409,
            "Conflict",
            "already exists in database",
        )
    assert database.collections.count_documents({"collection_id": collection_id}) == 1


def test_collection_id_must_be_a_string(client, another_client):
    response = client.put("/collections", json={"data": {"collection_id": "string-collection"}})
    assert response.status_code == 201

    for collection_id in (
        {"id": "string-collection"},
        ["string-collection"],
        1,
        None,
    ):
        _assert_error(
            another_client.put("/collections", json={"data": {"collection_id": collection_id}}),
            400,
            "BadRequest",
            "Unable to create new collection",
        )

    _assert_error(
        another_client.put("/collections", json={"data": {"title": "No ID"}}),
        400,
        "BadRequest",
        "Unable to create new collection",
    )


def test_collection_id_is_unique_in_database(client, database):
    """Two requests that both pass the check for existing IDs cannot both be stored."""
    response = client.put("/collections", json={"data": {"collection_id": "raced-collection"}})
    assert response.status_code == 201

    with pytest.raises(DuplicateKeyError):
        database.collections.insert_one({"collection_id": "raced-collection"})

    with patch("pydatalab.routes.v0_1.collections.flask_mongo") as mock_mongo:
        mock_mongo.db.collections.find_one.return_value = None
        mock_mongo.db.collections.insert_one = database.collections.insert_one
        _assert_error(
            client.put("/collections", json={"data": {"collection_id": "raced-collection"}}),
            409,
            "Conflict",
            "already exists in database",
        )
    assert database.collections.count_documents({"collection_id": "raced-collection"}) == 1
