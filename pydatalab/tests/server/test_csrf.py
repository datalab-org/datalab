"""Tests that other sites cannot forge state-changing requests with a logged-in user's
session cookie (CSRF).

CORS (restricted to `APP_URL` for cookie-authenticated requests) only stops other origins
from *reading* responses; a browser still *sends* a cross-site `multipart/form-data` form
POST with the session cookie attached. Previously, this allowed any page visited by a
logged-in user to overwrite the files of items they can edit via `/upload-file/`.

The server now sets `SameSite=Lax` on the session cookie by default, and rejects unsafe
requests whose `Origin` (or, failing that, `Sec-Fetch-Site`) shows that they came from
another site, unless they are authenticated with an API key.
"""

import io

import pytest

APP_ORIGIN = "https://datalab.example.org"  # from `APP_URL` in the test config
EVIL_ORIGIN = "https://evil.example.com"


def _upload_form(item_id: str, content: bytes, replace_file: str = "null") -> dict:
    return {
        "item_id": item_id,
        "file": [(io.BytesIO(content), "data.txt")],
        "replace_file": replace_file,
        "relativePath": "null",
    }


@pytest.fixture
def uploaded_file_id(session_client, insert_default_sample, default_sample):  # pylint: disable=unused-argument
    """Uploads a file to the default sample from the web app and returns its ID."""
    response = session_client.post(
        "/upload-file/",
        buffered=True,
        content_type="multipart/form-data",
        headers={"Origin": APP_ORIGIN},
        data=_upload_form(default_sample.item_id, b"original contents"),
    )
    assert response.status_code == 201, response.json
    return response.json["file_id"]


def _file_contents(client, file_id: str) -> bytes:
    response = client.get(f"/files/{file_id}/data.txt")
    assert response.status_code == 200
    return response.data


def test_session_cookie_is_samesite_lax(app):
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": EVIL_ORIGIN},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
    ],
    ids=["foreign-origin", "opaque-origin", "fetch-metadata-only"],
)
def test_cross_site_form_cannot_replace_file(
    session_client, default_sample, uploaded_file_id, headers
):
    response = session_client.post(
        "/upload-file/",
        buffered=True,
        content_type="multipart/form-data",
        headers=headers,
        data=_upload_form(default_sample.item_id, b"forged", replace_file=uploaded_file_id),
    )
    assert response.status_code == 403
    assert _file_contents(session_client, uploaded_file_id) == b"original contents"


def test_cross_site_form_cannot_add_file(session_client, default_sample, insert_default_sample):  # pylint: disable=unused-argument
    response = session_client.post(
        "/upload-file/",
        buffered=True,
        content_type="multipart/form-data",
        headers={"Origin": EVIL_ORIGIN},
        data=_upload_form(default_sample.item_id, b"planted"),
    )
    assert response.status_code == 403


def test_cross_site_json_request_rejected(session_client):
    """The check applies to every unsafe method, not just the upload route."""
    response = session_client.post(
        "/new-sample/",
        json={"new_sample_data": {"item_id": "csrf-test", "type": "samples"}},
        headers={"Origin": EVIL_ORIGIN},
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": APP_ORIGIN, "Sec-Fetch-Site": "same-site"},
        {"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"},
        {},  # non-browser client
    ],
    ids=["app-url", "same-origin", "no-browser-headers"],
)
def test_first_party_requests_allowed(session_client, default_sample, uploaded_file_id, headers):
    response = session_client.post(
        "/upload-file/",
        buffered=True,
        content_type="multipart/form-data",
        headers=headers,
        data=_upload_form(default_sample.item_id, b"updated", replace_file=uploaded_file_id),
    )
    assert response.status_code == 201, response.json
    assert _file_contents(session_client, uploaded_file_id) == b"updated"


def test_api_key_requests_allowed_from_any_origin(
    client, user_api_key, default_sample, uploaded_file_id
):
    """An API key is an explicit credential that browsers never attach on their own,
    so API-key clients may call the API from any origin."""
    response = client.post(
        "/upload-file/",
        buffered=True,
        content_type="multipart/form-data",
        headers={"DATALAB-API-KEY": user_api_key, "Origin": EVIL_ORIGIN},
        data=_upload_form(default_sample.item_id, b"from api", replace_file=uploaded_file_id),
    )
    assert response.status_code == 201, response.json


def test_cross_site_safe_methods_unaffected(session_client, uploaded_file_id):
    response = session_client.get(
        f"/files/{uploaded_file_id}/data.txt", headers={"Origin": EVIL_ORIGIN}
    )
    assert response.status_code == 200
