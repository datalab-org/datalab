import datetime
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from bson import ObjectId
from flask import session

from pydatalab.routes.v0_1.auth import (
    EMAIL_MAX_LENGTH,
    REMEMBER_ME_SESSION_KEY,
    _check_email_domain,
    _generate_and_store_token,
    _is_safe_oauth_next_path,
    _oauth_next_session_key,
    redirect_to_ui,
    store_oauth_next_path,
)


def test_allow_emails():
    # Test that a valid email is allowed
    assert _check_email_domain("test@example.org", ["example.org"])
    assert _check_email_domain("test@example.org", ["example.org", "example2.org"])
    assert _check_email_domain("test@subdomain.example.org", ["example.org", "example2.org"])
    assert _check_email_domain("test@subdomain.example.org", ["subdomain.example.org"])
    assert not _check_email_domain("test@example2.org", [])
    assert _check_email_domain("test@example2.org", None)
    assert not _check_email_domain("test@example.org", ["subdomain.example.org"])
    assert not _check_email_domain("test@example2.org", ["example.org"])


def test_allow_emails_requires_domain_boundary():
    # Domains that merely end with the same characters as an allowed domain must not match
    assert not _check_email_domain("researcher@notexample.org", ["example.org"])
    assert not _check_email_domain("researcher@evil-example.org", ["example.org"])
    assert not _check_email_domain("researcher@sub.notexample.org", ["example.org"])
    assert not _check_email_domain("researcher@xsubdomain.example.org", ["subdomain.example.org"])
    assert not _check_email_domain("researcher@example.org.evil.com", ["example.org"])
    # Genuine subdomains, at any depth, are still allowed
    assert _check_email_domain("researcher@a.b.example.org", ["example.org"])
    # Matching is case-insensitive in both the email and the allow list
    assert _check_email_domain("researcher@EXAMPLE.ORG", ["example.org"])
    assert _check_email_domain("researcher@Sub.Example.org", ["Example.ORG"])
    # A leading dot restricts the entry to subdomains only (as before)
    assert _check_email_domain("researcher@sub.example.org", [".example.org"])
    assert not _check_email_domain("researcher@example.org", [".example.org"])
    assert not _check_email_domain("researcher@notexample.org", [".example.org"])
    # Blank entries and malformed addresses never match
    assert not _check_email_domain("researcher@example.org", [""])
    assert not _check_email_domain("researcher@", ["example.org"])


def test_oauth_next_path_validation():
    assert _is_safe_oauth_next_path("/collections?view=mine#results")
    assert not _is_safe_oauth_next_path(None)
    assert not _is_safe_oauth_next_path("collections")
    assert not _is_safe_oauth_next_path("//other-site.example/collections")
    assert not _is_safe_oauth_next_path("https://other-site.example/collections")
    assert not _is_safe_oauth_next_path("/\\other-site.example/collections")
    assert not _is_safe_oauth_next_path("/collections\nLocation: https://other-site.example")
    assert not _is_safe_oauth_next_path(f"/{'a' * 2048}")


def test_store_oauth_next_path(app):
    blueprint = SimpleNamespace(name="github")
    session_key = _oauth_next_session_key(blueprint.name)

    with app.test_request_context(
        "/login/github", query_string={"next": "/collections?view=mine#results"}
    ):
        store_oauth_next_path(blueprint, "https://github.com/login/oauth/authorize")
        assert session[session_key] == "/collections?view=mine#results"


def test_store_oauth_next_path_rejects_external_url(app):
    blueprint = SimpleNamespace(name="github")
    session_key = _oauth_next_session_key(blueprint.name)

    with app.test_request_context(
        "/login/github", query_string={"next": "//other-site.example/collections"}
    ):
        session[session_key] = "/stale-path"
        store_oauth_next_path(blueprint, "https://github.com/login/oauth/authorize")
        assert session_key not in session


def test_oauth_redirect_uses_next_path_once(app, monkeypatch):
    from pydatalab import config

    blueprint = SimpleNamespace(name="github")
    session_key = _oauth_next_session_key(blueprint.name)
    monkeypatch.setattr(config.CONFIG, "APP_URL", "https://datalab.example/app")

    with app.test_request_context("/"):
        session[session_key] = "/collections?view=mine#results"
        response = redirect_to_ui(blueprint, None)

        assert response.location == "https://datalab.example/app/collections?view=mine#results"
        assert session_key not in session

        session[session_key] = "/https://other-site.example/collections"
        response = redirect_to_ui(blueprint, None)
        assert (
            response.location
            == "https://datalab.example/app/https://other-site.example/collections"
        )


def test_oauth_redirect_without_next_uses_app_url(app, monkeypatch):
    from pydatalab import config

    blueprint = SimpleNamespace(name="github")
    monkeypatch.setattr(config.CONFIG, "APP_URL", "https://datalab.example/app")

    with app.test_request_context("/"):
        response = redirect_to_ui(blueprint, None)

        assert response.location == "https://datalab.example/app"


def test_magic_link_account_creation(unauthenticated_client, app, database):
    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": "test@datalab-org.io", "referrer": "datalab.example.org"},
        )
        assert response.json["message"] == "Email sent successfully."
        assert response.status_code == 200
        assert len(outbox) == 1

    doc = database.magic_links.find_one()
    assert "jwt" in doc

    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.get(f"/login/email?token={doc['jwt']}")
        assert response.status_code == 307
        new_user = database.users.find_one({"contact_email": "test@datalab-org.io"})
        assert new_user
        assert new_user["account_status"] == "unverified"
        assert len(outbox) == 1  # Should be a notification to admins


def test_magic_links_expected_failures(unauthenticated_client, app):
    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": "test@datalab-org.io"},
        )
        assert response.status_code == 400
        assert len(outbox) == 0

        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": "not_an_email", "referrer": "datalab.example.org"},
        )
        assert response.status_code == 400
        assert len(outbox) == 0
        assert response.json["message"] == "Invalid email provided."

        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": "banned_email@gmail.com", "referrer": "datalab.example.org"},
        )
        assert response.status_code == 403
        assert len(outbox) == 0


@pytest.mark.parametrize(
    "email",
    [
        "test@datalab-org",
        "test@@datalab-org.io",
        "test@datalab-org..io",
        "test@datalab-org.io.",
        "test @datalab-org.io",
        "test@datalab-org.io\n",
        "a" * EMAIL_MAX_LENGTH + "@datalab-org.io",
        ["test@datalab-org.io"],
        # Took several seconds to reject with the previous pattern, due to backtracking
        "!@" * 1500 + " ",
    ],
    ids=[
        "no-tld",
        "double-at",
        "double-dot",
        "trailing-dot",
        "space",
        "newline",
        "too-long",
        "not-a-string",
        "backtracking",
    ],
)
def test_magic_link_rejects_invalid_emails(unauthenticated_client, app, email):
    with app.extensions["mail"].record_messages() as outbox:
        start = time.perf_counter()
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": email, "referrer": "datalab.example.org"},
        )
        elapsed = time.perf_counter() - start

    assert response.status_code == 400
    assert response.json["message"] == "Invalid email provided."
    assert len(outbox) == 0
    assert elapsed < 1


def test_magic_link_auth_can_be_disabled(unauthenticated_client, app, database, monkeypatch):
    from pydatalab import config

    monkeypatch.setattr(config.CONFIG, "DISABLE_MAGIC_LINK_AUTH", True)
    database.magic_links.delete_many({})

    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": "test@datalab-org.io", "referrer": "datalab.example.org"},
        )
        assert response.status_code == 403
        assert (
            response.json["message"]
            == "Magic-link authentication is disabled for this datalab instance."
        )
        assert len(outbox) == 0
        assert database.magic_links.count_documents({}) == 0

        response = unauthenticated_client.get("/login/email?token=unused")
        assert response.status_code == 403
        assert (
            response.json["message"]
            == "Magic-link authentication is disabled for this datalab instance."
        )
        assert len(outbox) == 0


@pytest.mark.parametrize("remember", [True, False])
def test_magic_link_remember_me(unauthenticated_client, app, database, remember):
    """Only magic-link logins that opt in to "remember me" should get a persistent session
    cookie; others should end when the browser is closed."""
    database.magic_links.delete_many({})

    with app.extensions["mail"].record_messages():
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={
                "email": "remember-me@datalab-org.io",
                "referrer": "datalab.example.org",
                "remember": remember,
            },
        )
        assert response.status_code == 200

        doc = database.magic_links.find_one()
        response = unauthenticated_client.get(f"/login/email?token={doc['jwt']}")
        assert response.status_code == 307

    cookies = [c for c in response.headers.getlist("Set-Cookie") if c.startswith("session=")]
    assert len(cookies) == 1
    assert ("Expires=" in cookies[0]) is remember

    with unauthenticated_client.session_transaction() as sess:
        assert REMEMBER_ME_SESSION_KEY not in sess


def test_magic_link_for_new_email_does_not_attach_to_current_user(
    session_client, app, database, user_id
):
    """Following a registration link while logged in should create a new account for
    that email, rather than attaching the email to the logged in user's account."""
    email = "new-identity@datalab-org.io"
    with app.app_context():
        token = _generate_and_store_token(email, intent="register")

    with app.extensions["mail"].record_messages():
        response = session_client.get(f"/login/email?token={token}")
        assert response.status_code == 200
        assert not database.users.find_one({"identities.identifier": email})
        response = session_client.post(f"/login/email?token={token}")
    assert response.status_code == 303

    assert not database.users.find_one({"_id": user_id, "identities.identifier": email})
    new_user = database.users.find_one({"identities.identifier": email})
    assert new_user["_id"] != user_id
    with session_client.session_transaction() as sess:
        assert sess["_user_id"] == str(new_user["_id"])

    database.users.delete_one({"_id": new_user["_id"]})


def test_magic_link_switches_logged_in_user(session_client, app, database, user_id):
    """Following a login link for another user's email while logged in should ask for
    confirmation, then log in as that user, without modifying either account."""
    email = "existing-identity@datalab-org.io"
    other_user_id = ObjectId()
    database.users.insert_one(
        {
            "_id": other_user_id,
            "display_name": "Existing Identity",
            "account_status": "active",
            "identities": [
                {"identity_type": "email", "identifier": email, "name": email, "verified": True}
            ],
        }
    )
    with app.app_context():
        token = _generate_and_store_token(email, intent="login")

    response = session_client.get(f"/login/email?token={token}")
    assert response.status_code == 200
    assert email in response.text
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    with session_client.session_transaction() as sess:
        assert sess["_user_id"] == str(user_id)

    # Other sites cannot confirm on behalf of the user
    response = session_client.post(
        f"/login/email?token={token}", headers={"Origin": "https://other.example.org"}
    )
    assert response.status_code == 403
    with session_client.session_transaction() as sess:
        assert sess["_user_id"] == str(user_id)

    # As sent by the form on the confirmation page
    response = session_client.post(
        f"/login/email?token={token}",
        headers={
            "Origin": "http://localhost",
            "Referer": f"http://localhost/login/email?token={token}",
            "Sec-Fetch-Dest": "document",
        },
    )
    assert response.status_code == 303
    assert "token" not in response.headers["Location"]

    assert not database.users.find_one({"_id": user_id, "identities.identifier": email})
    assert database.users.count_documents({"identities.identifier": email}) == 1
    with session_client.session_transaction() as sess:
        assert sess["_user_id"] == str(other_user_id)

    database.users.delete_one({"_id": other_user_id})


@pytest.mark.parametrize("destination", ["image", "iframe", "empty", "script"])
def test_magic_link_must_be_opened_as_page(session_client, app, user_id, destination):
    """Links that are loaded by another page must not change who is logged in."""
    with app.app_context():
        token = _generate_and_store_token("another-identity@datalab-org.io", intent="register")

    response = session_client.get(
        f"/login/email?token={token}", headers={"Sec-Fetch-Dest": destination}
    )
    assert response.status_code == 403
    with session_client.session_transaction() as sess:
        assert sess["_user_id"] == str(user_id)


@pytest.mark.parametrize("destination", ["image", "iframe", "empty", "script"])
def test_logout_must_be_opened_as_page(session_client, user_id, destination):
    """Pages must not be able to log the user out, as login links only ask for confirmation
    from users that are logged in."""
    response = session_client.get("/logout", headers={"Sec-Fetch-Dest": destination})
    assert response.status_code == 403
    with session_client.session_transaction() as sess:
        assert sess["_user_id"] == str(user_id)

    response = session_client.get("/logout", headers={"Sec-Fetch-Dest": "document"})
    assert response.status_code == 302
    with session_client.session_transaction() as sess:
        assert "_user_id" not in sess


def test_magic_link_opened_as_page(unauthenticated_session_client, app, database, user_id):
    email = "opened-as-page@datalab-org.io"
    database.users.update_one(
        {"_id": user_id},
        {
            "$push": {
                "identities": {
                    "identity_type": "email",
                    "identifier": email,
                    "name": email,
                    "verified": True,
                }
            }
        },
    )
    with app.app_context():
        token = _generate_and_store_token(email, intent="login")
    try:
        response = unauthenticated_session_client.get(
            f"/login/email?token={token}", headers={"Sec-Fetch-Dest": "document"}
        )
        assert response.status_code == 307
        with unauthenticated_session_client.session_transaction() as sess:
            assert sess["_user_id"] == str(user_id)

        # No confirmation is needed to log in to the same account again
        response = unauthenticated_session_client.get(f"/login/email?token={token}")
        assert response.status_code == 307
    finally:
        database.users.update_one(
            {"_id": user_id}, {"$pull": {"identities": {"identifier": email}}}
        )


# ──────────────────────────────────────────────
# API key tests
# ──────────────────────────────────────────────


def test_create_api_key(session_client, api_keys_db):
    json = {"name": "Test_API_KEY"}
    request_result = session_client.post("/api-keys", json=json)

    assert request_result.status_code == 200

    result_from_database = api_keys_db.find_one({"name": "Test_API_KEY"})

    assert result_from_database is not None
    assert result_from_database["digest"][4:-4] == "..."


def test_create_api_key_unauthorized(unauthenticated_session_client, api_keys_db):
    json = {"name": "Test_API_KEY"}
    request_result = unauthenticated_session_client.post("/api-keys", json=json)

    assert request_result.status_code == 401

    result_from_database = api_keys_db.find_one({"name": "Test_API_KEY"})
    assert result_from_database is None


def test_cannot_create_api_key_using_api_key(api_key_client, api_keys_db):
    json = {"name": "API_KEY_MADE_USING_API"}
    request_result = api_key_client.post("/api-keys", json=json)

    assert request_result.status_code == 403
    assert request_result.json["message"] == "You are not allowed to access this resource."

    result_from_database = api_keys_db.find_one({"name": "API_KEY_MADE_USING_API"})
    assert result_from_database is None


def test_get_api_keys_for_user(session_client, api_keys_db, user_id):
    api_keys = [
        {
            "name": "Test_API_KEY_1",
            "digest": "234...567",
            "hash": "test hash",
            "user": ObjectId(str(user_id)),
            "created_at": datetime.datetime(2026, 8, 1, 9, 30, tzinfo=datetime.timezone.utc),
            "expires_at": None,
            "type": "api_key",
            "version": "1",
        },
        {
            "name": "Test_API_KEY_2",
            "digest": "658...098",
            "hash": "test hash",
            "user": ObjectId(str(user_id)),
            "created_at": datetime.datetime(2026, 8, 1, 9, 30, tzinfo=datetime.timezone.utc),
            "expires_at": None,
            "type": "api_key",
            "version": "1",
        },
        {
            "name": "Anaconda_instance_4",
            "digest": "433...851",
            "hash": "test hash",
            "user": ObjectId(str(user_id)),
            "created_at": datetime.datetime(2026, 8, 1, 9, 30, tzinfo=datetime.timezone.utc),
            "expires_at": None,
            "type": "api_key",
            "version": "1",
        },
    ]
    db_result = api_keys_db.insert_many(api_keys)
    assert len(db_result.inserted_ids) == 3

    request_result = session_client.get("/api-keys")
    assert request_result.status_code == 200
    request_json = list(request_result.json["api_keys"])

    assert len(request_json) == 4

    # First one will be the API key for the test client
    assert request_json[0]["name"] == "testing API key"

    assert request_json[1]["name"] == "Test_API_KEY_1"
    assert request_json[1]["digest"] == "234...567"
    assert request_json[1].get("hash", None) is None

    assert request_json[2]["name"] == "Test_API_KEY_2"
    assert request_json[2]["digest"] == "658...098"
    assert request_json[2].get("hash", None) is None

    assert request_json[3]["name"] == "Anaconda_instance_4"
    assert request_json[3]["digest"] == "433...851"
    assert request_json[3].get("hash", None) is None


def test_cannot_gain_access_to_unauthorised_api_keys(session_client, another_user_id, api_keys_db):
    api_keys = [
        {
            "name": "Test_API_KEY_1",
            "digest": "234...567",
            "hash": "test hash",
            "user": another_user_id,
            "created_at": datetime.datetime(2026, 8, 1, 9, 30, tzinfo=datetime.timezone.utc),
            "expires_at": None,
            "type": "api_key",
            "version": "1",
        },
        {
            "name": "Test_API_KEY_2",
            "digest": "658...098",
            "hash": "test hash",
            "user": another_user_id,
            "created_at": datetime.datetime(2026, 8, 1, 9, 30, tzinfo=datetime.timezone.utc),
            "expires_at": None,
            "type": "api_key",
            "version": "1",
        },
        {
            "name": "Anaconda_instance_4",
            "digest": "433...851",
            "hash": "test hash",
            "user": another_user_id,
            "created_at": datetime.datetime(2026, 7, 24, 11, 30, tzinfo=datetime.timezone.utc),
            "expires_at": None,
            "type": "api_key",
            "version": "1",
        },
    ]
    db_result = api_keys_db.insert_many(api_keys)
    assert len(db_result.inserted_ids) == 3

    request_result = session_client.get("/api-keys")
    assert request_result.status_code == 200
    request_json = list(request_result.json["api_keys"])
    print(request_json)

    assert len(request_json) == 1

    # First one will be the API key for the test client
    assert request_json[0]["name"] == "testing API key"


def test_cannot_gain_authorised_access_to_api_keys(unauthenticated_session_client):
    request_result = unauthenticated_session_client.get("/api-keys")
    assert request_result.status_code == 401


def test_cannot_access_api_keys_using_an_api_key(api_key_client):
    request_result = api_key_client.get("/api-keys")
    assert request_result.status_code == 403
    assert request_result.json["message"] == "You are not allowed to access this resource."


def test_can_delete_api_key(session_client, api_keys_db, user_id):
    api_keys_db.insert_one(
        {
            "_id": ObjectId("507f1f88bcf86cd733439011"),
            "name": "Test_API_KEY_1",
            "digest": "234...567",
            "user": user_id,
            "created_at": datetime.datetime(2026, 8, 14, 9, 30, tzinfo=datetime.timezone.utc),
            "expires_at": None,
            "type": "api_key",
            "version": "1",
        }
    )

    request_result = session_client.delete("/api-keys/507f1f88bcf86cd733439011")
    assert request_result.status_code == 204

    result = api_keys_db.find_one({"name": "Test_API_KEY_1", "digest": "234...567"})
    assert result is None


def test_cannot_delete_someone_else_api_key(session_client, another_user_id, api_keys_db):
    api_keys_db.insert_one(
        {
            "_id": ObjectId("507f1f88bcf86cd733439011"),
            "name": "Test_API_KEY_1",
            "digest": "234...567",
            "user": another_user_id,
        }
    )

    request_result = session_client.delete("/api-keys/507f1f88bcf86cd733439011")
    assert request_result.status_code == 404

    result = api_keys_db.find_one({"name": "Test_API_KEY_1", "digest": "234...567"})
    assert result is not None


def test_cannot_delete_api_key_when_unauthorised(
    unauthenticated_session_client, user_id, api_keys_db
):
    api_keys_db.insert_one(
        {
            "_id": ObjectId("507f1f88bcf86cd733439011"),
            "name": "Test_API_KEY_1",
            "digest": "234...567",
            "user": user_id,
        }
    )

    request_result = unauthenticated_session_client.delete("/api-keys/507f1f88bcf86cd733439011")
    assert request_result.status_code == 401

    result = api_keys_db.find_one({"name": "Test_API_KEY_1", "digest": "234...567"})
    assert result is not None


def test_cannot_delete_api_key_when_using_api_key(api_key_client, user_id, api_keys_db):
    api_keys_db.insert_one(
        {
            "_id": ObjectId("507f1f88bcf86cd733439011"),
            "name": "Test_API_KEY_1",
            "digest": "234...567",
            "user": user_id,
        }
    )

    request_result = api_key_client.delete("/api-keys/507f1f88bcf86cd733439011")
    assert request_result.status_code == 403

    result = api_keys_db.find_one({"name": "Test_API_KEY_1", "digest": "234...567"})
    assert result is not None


# Legacy key tests ======================================
def test_retrieve_legacy_key(session_client, user_id, api_keys_db):
    # Create legacy API key
    api_keys_db.insert_one(
        {
            "_id": ObjectId(str(user_id)),
            "hash": "test hash",
        }
    )
    request_result = session_client.get("/api-keys")
    assert request_result.status_code == 200
    request_json = list(request_result.json["api_keys"])
    assert len(request_json) == 2
    assert request_json[0]["name"] == "Legacy key"
    assert request_json[0]["digest"] == "Unknown"


def test_delete_legacy_key(session_client, api_keys_db, user_id):
    api_keys_db.insert_one(
        {
            "_id": ObjectId(user_id),
            "hash": "test hash",
        }
    )
    request_result = session_client.delete(f"/api-keys/{user_id}")
    assert request_result.status_code == 204
    assert api_keys_db.find_one({"_id": ObjectId(user_id)}) is None


# ──────────────────────────────────────────────
# GitHub OAuth tests
# ──────────────────────────────────────────────


def test_github_login_success(database, app, monkeypatch):
    """A valid GitHub OAuth callback should create a new user in the database."""
    from pydatalab import config
    from pydatalab.routes.v0_1.auth import github_logged_in

    # Allow all GitHub users to register (no org restriction)
    monkeypatch.setattr(config.CONFIG, "GITHUB_ORG_ALLOW_LIST", None)

    # Simulate a successful response from the GitHub API
    fake_resp = MagicMock()
    fake_resp.ok = True
    fake_resp.json.return_value = {
        "id": 12345,
        "login": "octocat",
        "name": "The Octocat",
    }

    # Simulate the Flask-Dance blueprint that calls GitHub on our behalf
    fake_blueprint = MagicMock()
    fake_blueprint.session.get.return_value = fake_resp

    with app.test_request_context():
        github_logged_in(fake_blueprint, token={"access_token": "fake-token"})

    user = database.users.find_one({"identities.identifier": "12345"})
    assert user is not None
    assert user["display_name"] == "The Octocat"


@pytest.mark.parametrize("remember", [True, False])
def test_oauth_login_remember_me(database, app, monkeypatch, remember):
    """The "remember me" flag passed when starting an OAuth login should decide
    whether the resulting session persists beyond the browser session."""
    from pydatalab import config
    from pydatalab.routes.v0_1.auth import github_logged_in

    monkeypatch.setattr(config.CONFIG, "GITHUB_ORG_ALLOW_LIST", None)

    fake_resp = MagicMock()
    fake_resp.ok = True
    fake_resp.json.return_value = {"id": 54321, "login": "rememberer", "name": "Remember Me"}
    fake_blueprint = MagicMock()
    fake_blueprint.name = "github"
    fake_blueprint.session.get.return_value = fake_resp

    query_string = {"remember": "1"} if remember else {}
    with app.test_request_context("/login/github", query_string=query_string):
        store_oauth_next_path(fake_blueprint, "https://github.com/login/oauth/authorize")
        assert (REMEMBER_ME_SESSION_KEY in session) is remember

        github_logged_in(fake_blueprint, token={"access_token": "fake-token"})
        assert session.permanent is remember
        assert REMEMBER_ME_SESSION_KEY not in session


def test_github_login_no_token(database, app):
    """If no OAuth token is provided, no user should be created."""
    database.users.delete_many({})
    from pydatalab.routes.v0_1.auth import github_logged_in

    fake_blueprint = MagicMock()

    with app.test_request_context():
        result = github_logged_in(fake_blueprint, token=None)

    assert result is False
    # Check that no GitHub user was created specifically
    assert database.users.find_one({"identities.identity_type": "github"}) is None


def test_github_login_bad_api_response(database, app):
    """If the GitHub API returns an error, no user should be created."""
    from pydatalab.routes.v0_1.auth import github_logged_in

    fake_resp = MagicMock()
    fake_resp.ok = False  # GitHub API failed

    fake_blueprint = MagicMock()
    fake_blueprint.session.get.return_value = fake_resp

    with app.test_request_context():
        result = github_logged_in(fake_blueprint, token={"access_token": "fake-token"})

    assert result is False
    assert database.users.find_one({"identities.identity_type": "github"}) is None


# ──────────────────────────────────────────────
# Google OAuth tests
# ──────────────────────────────────────────────


def test_google_login_success(database, app, monkeypatch):
    """A valid Google OAuth callback should create a new user in the database."""
    from pydatalab import config
    from pydatalab.routes.v0_1.auth import google_logged_in

    # Allow all Google users to register (no domain restriction)
    monkeypatch.setattr(config.CONFIG, "EMAIL_DOMAIN_ALLOW_LIST", None)

    # Simulate a successful response from the Google userinfo API
    fake_resp = MagicMock()
    fake_resp.ok = True
    fake_resp.json.return_value = {
        "id": "google-id-999",
        "email": "tester@gmail.com",
        "name": "Google Tester",
    }

    fake_blueprint = MagicMock()
    fake_blueprint.session.get.return_value = fake_resp

    with app.test_request_context():
        google_logged_in(fake_blueprint, token={"access_token": "fake-token"})

    user = database.users.find_one({"identities.identifier": "google-id-999"})
    assert user is not None
    assert user["display_name"] == "Google Tester"


def test_google_login_no_token(database, app):
    """If no OAuth token is provided, no user should be created."""
    database.users.delete_many({})
    from pydatalab.routes.v0_1.auth import google_logged_in

    fake_blueprint = MagicMock()

    with app.test_request_context():
        result = google_logged_in(fake_blueprint, token=None)

    assert result is False
    assert database.users.find_one({"identities.identity_type": "google"}) is None


def test_google_login_bad_api_response(database, app):
    """If the Google API returns an error, no user should be created."""
    from pydatalab.routes.v0_1.auth import google_logged_in

    fake_resp = MagicMock()
    fake_resp.ok = False  # Google API failed

    fake_blueprint = MagicMock()
    fake_blueprint.session.get.return_value = fake_resp

    with app.test_request_context():
        result = google_logged_in(fake_blueprint, token={"access_token": "fake-token"})

    assert result is False
    assert database.users.find_one({"identities.identity_type": "google"}) is None


# ──────────────────────────────────────────────
# Microsoft OAuth tests
# ──────────────────────────────────────────────


def test_microsoft_login_success(database, app, monkeypatch):
    """A valid Microsoft OAuth callback should create a new user in the database."""
    from pydatalab import config
    from pydatalab.routes.v0_1.auth import microsoft_logged_in

    # Allow all Microsoft users to register (no domain restriction)
    monkeypatch.setattr(config.CONFIG, "EMAIL_DOMAIN_ALLOW_LIST", None)

    monkeypatch.setattr(config.CONFIG, "AUTO_ACTIVATE_ACCOUNTS", True)

    # Simulate a successful response from the Microsoft Graph API
    fake_resp = MagicMock()
    fake_resp.ok = True
    fake_resp.json.return_value = {
        "id": "ms-id-001",
        "mail": "tester@outlook.com",
        "displayName": "MS Tester",
    }

    fake_blueprint = MagicMock()
    fake_blueprint.session.get.return_value = fake_resp

    with app.test_request_context():
        microsoft_logged_in(fake_blueprint, token={"access_token": "fake-token"})

    user = database.users.find_one({"identities.identifier": "ms-id-001"})
    assert user is not None
    assert user["display_name"] == "MS Tester"


def test_microsoft_login_no_token(database, app):
    """If no OAuth token is provided, no user should be created."""
    database.users.delete_many({})
    from pydatalab.routes.v0_1.auth import microsoft_logged_in

    fake_blueprint = MagicMock()

    with app.test_request_context():
        result = microsoft_logged_in(fake_blueprint, token=None)

    assert result is False
    assert database.users.find_one({"identities.identity_type": "microsoft"}) is None


def test_microsoft_login_bad_api_response(database, app):
    """If the Microsoft API returns an error, no user should be created."""
    from pydatalab.routes.v0_1.auth import microsoft_logged_in

    fake_resp = MagicMock()
    fake_resp.ok = False  # Microsoft API failed

    fake_blueprint = MagicMock()
    fake_blueprint.session.get.return_value = fake_resp

    with app.test_request_context():
        result = microsoft_logged_in(fake_blueprint, token={"access_token": "fake-token"})

    assert result is False
    assert database.users.find_one({"identities.identity_type": "microsoft"}) is None


@pytest.mark.parametrize(
    "referer,expected_location",
    [
        ("https://datalab.example/?token=abc", "https://datalab.example/"),
        (
            "https://datalab.example/items?foo=bar&token=abc",
            "https://datalab.example/items?foo=bar",
        ),
        ("https://datalab.example/", "https://datalab.example/"),
        ("javascript:alert(1)", "/"),
        (None, "/"),
    ],
)
def test_magic_link_redirect_without_app_url_strips_token(
    unauthenticated_client, app, monkeypatch, referer, expected_location
):
    """Without `APP_URL`, the magic-link login redirects back to the referer, which
    must not include the token, otherwise the UI redirects back to the API in a loop
    (see #2067)."""
    from pydatalab import config

    monkeypatch.setattr(config.CONFIG, "APP_URL", None)
    monkeypatch.setattr(config.CONFIG, "ROOT_PATH", "/")

    email = f"redirect-loop-{ObjectId()}@datalab-org.io"
    with app.app_context():
        token = _generate_and_store_token(email, intent="register")

    headers = {"Referer": referer} if referer else {}
    with app.extensions["mail"].record_messages():
        response = unauthenticated_client.get(f"/login/email?token={token}", headers=headers)
    assert response.status_code == 307
    assert response.location == expected_location


def test_magic_link_login_only(unauthenticated_client, app, database, monkeypatch):
    """When email is login-only, new email addresses cannot register,
    but existing users can still request a magic link."""
    from pydatalab import config

    monkeypatch.setattr(config.CONFIG, "LOGIN_ONLY_AUTH_METHODS", ["email"])
    database.magic_links.delete_many({})

    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": "new-user@datalab-org.io", "referrer": "datalab.example.org"},
        )
        assert response.status_code == 403
        assert len(outbox) == 0
        assert database.magic_links.count_documents({}) == 0

    # Tokens issued before the setting was changed should not create accounts either
    with app.app_context():
        token = _generate_and_store_token("new-user@datalab-org.io", intent="register")
    response = unauthenticated_client.get(f"/login/email?token={token}")
    assert response.status_code == 403
    assert database.users.find_one({"contact_email": "new-user@datalab-org.io"}) is None

    existing_email = "existing-user@datalab-org.io"
    database.users.insert_one(
        {
            "display_name": existing_email,
            "contact_email": existing_email,
            "account_status": "active",
            "identities": [
                {
                    "identifier": existing_email,
                    "identity_type": "email",
                    "name": existing_email,
                    "verified": True,
                }
            ],
        }
    )

    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": existing_email, "referrer": "datalab.example.org"},
        )
        assert response.status_code == 200
        assert len(outbox) == 1


def test_github_login_only(database, app, monkeypatch):
    """When GitHub is login-only, a new GitHub identity cannot register an account,
    even if it would otherwise be allowed and auto-activated."""
    from pydatalab import config
    from pydatalab.errors import UserRegistrationForbidden
    from pydatalab.routes.v0_1.auth import github_logged_in

    monkeypatch.setattr(config.CONFIG, "GITHUB_ORG_ALLOW_LIST", None)
    monkeypatch.setattr(config.CONFIG, "AUTO_ACTIVATE_ACCOUNTS", True)
    monkeypatch.setattr(config.CONFIG, "LOGIN_ONLY_AUTH_METHODS", ["github"])

    fake_resp = MagicMock()
    fake_resp.ok = True
    fake_resp.json.return_value = {"id": 54321, "login": "login-only", "name": "Login Only"}
    fake_blueprint = MagicMock()
    fake_blueprint.session.get.return_value = fake_resp

    with app.test_request_context():
        with pytest.raises(UserRegistrationForbidden):
            github_logged_in(fake_blueprint, token={"access_token": "fake-token"})

    assert database.users.find_one({"identities.identifier": "54321"}) is None


def _fake_github_blueprint(github_id: int, is_org_member: bool, org: str = "123"):
    """Mock the GitHub blueprint for a user that either is or isn't a member of every org."""
    user_resp = MagicMock(ok=True)
    user_resp.json.return_value = {"id": github_id, "login": "octocat", "name": "The Octocat"}

    def _get(url):
        if url == "/user":
            return user_resp
        assert url == f"/orgs/{org}/members/octocat"
        return MagicMock(ok=is_org_member)

    fake_blueprint = MagicMock()
    fake_blueprint.session.get.side_effect = _get
    return fake_blueprint


@pytest.mark.parametrize("auto_activate", [True, False])
@pytest.mark.parametrize(
    "org_allow_list,is_org_member,expected_status",
    [
        (["123"], False, None),
        (["123"], True, "active"),
        ([], False, None),
        (None, False, "unverified"),
    ],
)
def test_github_org_allow_list_registration(
    database, app, monkeypatch, auto_activate, org_allow_list, is_org_member, expected_status
):
    """`AUTO_ACTIVATE_ACCOUNTS` activates accounts that are allowed to register, but must
    not allow registration of accounts that are excluded by `GITHUB_ORG_ALLOW_LIST`."""
    from pydatalab import config
    from pydatalab.errors import UserRegistrationForbidden
    from pydatalab.routes.v0_1.auth import github_logged_in

    monkeypatch.setattr(config.CONFIG, "GITHUB_ORG_ALLOW_LIST", org_allow_list)
    monkeypatch.setattr(config.CONFIG, "AUTO_ACTIVATE_ACCOUNTS", auto_activate)

    database.users.delete_many({"identities.identifier": "67890"})
    fake_blueprint = _fake_github_blueprint(67890, is_org_member)

    with app.test_request_context():
        if expected_status is None:
            with pytest.raises(UserRegistrationForbidden):
                github_logged_in(fake_blueprint, token={"access_token": "fake-token"})
        else:
            github_logged_in(fake_blueprint, token={"access_token": "fake-token"})

    user = database.users.find_one({"identities.identifier": "67890"})
    if expected_status is None:
        assert user is None
    else:
        assert user["account_status"] == ("active" if auto_activate else expected_status)


def test_github_org_allow_list_by_name(database, app, monkeypatch):
    """Organizations can be given by name as well as by ID."""
    from pydatalab import config
    from pydatalab.routes.v0_1.auth import github_logged_in

    monkeypatch.setattr(config.CONFIG, "GITHUB_ORG_ALLOW_LIST", ["datalab-org"])

    with app.test_request_context():
        github_logged_in(
            _fake_github_blueprint(67891, is_org_member=True, org="datalab-org"),
            token={"access_token": "fake-token"},
        )

    user = database.users.find_one({"identities.identifier": "67891"})
    assert user["account_status"] == "active"


@pytest.mark.parametrize(
    "user_info,allowed",
    [
        ({"email": "a@example.org", "verified_email": True}, True),
        ({"email": "a@example.org", "verified_email": False}, False),
        ({"email": "a@example.org"}, False),
        ({"email": "a@other.org", "verified_email": True}, False),
    ],
)
def test_google_domain_allow_list_requires_verified_email(
    database, app, monkeypatch, user_info, allowed
):
    """Only emails that Google has verified can satisfy `EMAIL_DOMAIN_ALLOW_LIST`."""
    from pydatalab import config
    from pydatalab.errors import UserRegistrationForbidden
    from pydatalab.routes.v0_1.auth import google_logged_in

    monkeypatch.setattr(config.CONFIG, "EMAIL_DOMAIN_ALLOW_LIST", ["example.org"])
    monkeypatch.setattr(config.CONFIG, "AUTO_ACTIVATE_ACCOUNTS", True)

    identifier = "google-verified-email"
    database.users.delete_many({"identities.identifier": identifier})
    fake_resp = MagicMock(ok=True)
    fake_resp.json.return_value = {"id": identifier, **user_info}
    fake_blueprint = MagicMock()
    fake_blueprint.session.get.return_value = fake_resp

    with app.test_request_context():
        if allowed:
            google_logged_in(fake_blueprint, token={"access_token": "fake-token"})
        else:
            with pytest.raises(UserRegistrationForbidden):
                google_logged_in(fake_blueprint, token={"access_token": "fake-token"})

    user = database.users.find_one({"identities.identifier": identifier})
    assert (user is not None) is allowed


def test_github_org_allow_list_only_applies_to_registration(database, app, monkeypatch):
    """Existing users can log in via GitHub even if they are not in an allowed org."""
    from flask_login import current_user

    from pydatalab import config
    from pydatalab.routes.v0_1.auth import github_logged_in

    monkeypatch.setattr(config.CONFIG, "GITHUB_ORG_ALLOW_LIST", ["123"])
    monkeypatch.setattr(config.CONFIG, "AUTO_ACTIVATE_ACCOUNTS", True)

    database.users.insert_one(
        {
            "display_name": "Existing GitHub User",
            "account_status": "active",
            "identities": [
                {
                    "identifier": "98765",
                    "identity_type": "github",
                    "name": "octocat",
                    "verified": True,
                }
            ],
        }
    )

    with app.test_request_context():
        github_logged_in(
            _fake_github_blueprint(98765, is_org_member=False),
            token={"access_token": "fake-token"},
        )
        assert current_user.is_authenticated
        assert current_user.display_name == "Existing GitHub User"


def test_google_domain_allow_list_only_applies_to_registration(database, app, monkeypatch):
    """Existing users can log in via Google even if their domain is not on the allow list,
    but new users with such domains cannot register."""
    from pydatalab import config
    from pydatalab.errors import UserRegistrationForbidden
    from pydatalab.routes.v0_1.auth import google_logged_in

    monkeypatch.setattr(config.CONFIG, "EMAIL_DOMAIN_ALLOW_LIST", ["datalab-org.io"])

    def _fake_blueprint(google_id, email):
        fake_resp = MagicMock()
        fake_resp.ok = True
        fake_resp.json.return_value = {"id": google_id, "email": email, "name": email}
        fake_blueprint = MagicMock()
        fake_blueprint.session.get.return_value = fake_resp
        return fake_blueprint

    with app.test_request_context():
        with pytest.raises(UserRegistrationForbidden):
            google_logged_in(
                _fake_blueprint("google-id-new", "new@gmail.com"),
                token={"access_token": "fake-token"},
            )
    assert database.users.find_one({"identities.identifier": "google-id-new"}) is None

    database.users.insert_one(
        {
            "display_name": "Existing Google User",
            "account_status": "active",
            "identities": [
                {
                    "identifier": "google-id-existing",
                    "identity_type": "google",
                    "name": "existing@gmail.com",
                    "verified": True,
                }
            ],
        }
    )

    with app.test_request_context():
        google_logged_in(
            _fake_blueprint("google-id-existing", "existing@gmail.com"),
            token={"access_token": "fake-token"},
        )
        from flask_login import current_user

        assert current_user.is_authenticated
        assert current_user.display_name == "Existing Google User"


@pytest.fixture
def capture_verification_tokens(monkeypatch):
    """Capture verification tokens sent by `PATCH /users/<id>` instead of emailing them."""
    import pydatalab.routes.v0_1.users

    sent: list[dict] = []
    monkeypatch.setattr(
        pydatalab.routes.v0_1.users,
        "_send_magic_link_email",
        lambda **kwargs: sent.append(kwargs),
    )
    return sent


@pytest.fixture
def ensure_demo_users(
    database, user_id, user_api_key, another_user_id, another_user_api_key, group_id
):
    """Re-create the demo users, roles and API keys used by the contact email tests, as
    earlier tests in this module delete all users and API keys."""
    from hashlib import sha512

    for _id, api_key, display_name in (
        (user_id, user_api_key, "Test User"),
        (another_user_id, another_user_api_key, "Another User"),
    ):
        database.users.update_one(
            {"_id": _id},
            {
                "$setOnInsert": {
                    "contact_email": "test@example.org",
                    "display_name": display_name,
                    "account_status": "active",
                    "groups": [{"immutable_id": group_id}],
                }
            },
            upsert=True,
        )
        database.roles.update_one({"_id": _id}, {"$setOnInsert": {"role": "user"}}, upsert=True)
        key_hash = sha512(api_key.encode("utf-8")).hexdigest()
        database.api_keys.update_one(
            {"hash": key_hash},
            {
                "$setOnInsert": {
                    "user": _id,
                    "name": "testing API key",
                    "hash": key_hash,
                    "type": "api_key",
                }
            },
            upsert=True,
        )


@pytest.fixture
def restore_user(database, user_id, ensure_demo_users):
    """Restore the test user's document after a test that modifies its identities."""
    original = database.users.find_one({"_id": user_id})
    yield
    database.users.replace_one({"_id": user_id}, original)


def test_unverified_contact_email_does_not_grant_magic_link_login(
    client,
    unauthenticated_session_client,
    app,
    database,
    user_id,
    capture_verification_tokens,
    restore_user,
):
    """A user who adds someone else's email as their contact email must not be able to
    capture that person's login when they later sign in with a magic link."""
    victim_email = "victim-takeover@datalab-org.io"

    response = client.patch(f"/users/{user_id}", json={"contact_email": victim_email})
    assert response.status_code == 200
    assert database.users.find_one(
        {
            "_id": user_id,
            "identities": {"$elemMatch": {"identifier": victim_email, "verified": False}},
        }
    )

    with app.app_context():
        token = _generate_and_store_token(victim_email, intent="register")
    with app.extensions["mail"].record_messages():
        response = unauthenticated_session_client.get(f"/login/email?token={token}")
    assert response.status_code == 307

    victim = database.users.find_one({"identities.identifier": victim_email})
    assert victim["_id"] != user_id
    assert victim["account_status"] == "unverified"
    with unauthenticated_session_client.session_transaction() as sess:
        assert sess["_user_id"] == str(victim["_id"])

    # The unverified claim has been released from the other account
    attacker = database.users.find_one({"_id": user_id})
    assert not any(i["identifier"] == victim_email for i in attacker["identities"])
    assert attacker["contact_email"] is None

    database.users.delete_one({"_id": victim["_id"]})


def test_unverified_contact_email_does_not_bypass_login_only(
    client, unauthenticated_client, app, database, user_id, monkeypatch, restore_user
):
    """An unverified contact email must not count as an existing account when email is
    login-only, either when requesting or following a magic link."""
    from pydatalab import config

    monkeypatch.setattr(config.CONFIG, "LOGIN_ONLY_AUTH_METHODS", ["email"])
    victim_email = "victim-login-only@datalab-org.io"
    database.users.update_one(
        {"_id": user_id},
        {
            "$push": {
                "identities": {
                    "identity_type": "email",
                    "identifier": victim_email,
                    "name": victim_email,
                    "verified": False,
                }
            }
        },
    )

    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": victim_email, "referrer": "datalab.example.org"},
        )
        assert response.status_code == 403
        assert len(outbox) == 0

    with app.app_context():
        token = _generate_and_store_token(victim_email, intent="login")
    response = unauthenticated_client.get(f"/login/email?token={token}")
    assert response.status_code == 403
    # Following the link proves ownership of the email, so the other account's unverified
    # claim is released even though no account can be registered for it
    assert database.users.count_documents({"identities.identifier": victim_email}) == 0


def test_verification_link_requires_requesting_account_session(
    client,
    session_client,
    another_user_id,
    app,
    database,
    user_id,
    capture_verification_tokens,
    restore_user,
):
    """Verification links only verify the email on the account that requested them,
    from a session logged in to that account."""
    from flask.testing import FlaskClient

    email = "verify-me@datalab-org.io"
    response = client.patch(f"/users/{user_id}", json={"contact_email": email})
    assert response.status_code == 200
    token = capture_verification_tokens[-1]["token"]

    def is_verified():
        return bool(
            database.users.find_one(
                {
                    "_id": user_id,
                    "identities": {"$elemMatch": {"identifier": email, "verified": True}},
                }
            )
        )

    # Use separate clients for each session, rather than switching the session's user
    app.test_client_class = FlaskClient

    # Following the link while logged out does not verify the email
    response = app.test_client().get(f"/login/email?token={token}")
    assert response.status_code == 403, response.get_data(as_text=True)
    assert not is_verified()

    # Nor does following it while logged in as someone else
    other_client = app.test_client()
    with other_client.session_transaction() as sess:
        sess["_user_id"] = str(another_user_id)
    response = other_client.get(f"/login/email?token={token}")
    assert response.status_code == 403, response.get_data(as_text=True)
    assert not is_verified()

    # Following it as the requesting account verifies the email
    response = session_client.get(f"/login/email?token={token}")
    assert response.status_code == 307, response.get_data(as_text=True)
    assert is_verified()


def test_verification_link_without_user_id_is_rejected(
    session_client, app, database, user_id, restore_user
):
    """Verification tokens issued before they were bound to an account are rejected."""
    email = "legacy-verify@datalab-org.io"
    database.users.update_one(
        {"_id": user_id},
        {
            "$push": {
                "identities": {
                    "identity_type": "email",
                    "identifier": email,
                    "name": email,
                    "verified": False,
                }
            }
        },
    )
    with app.app_context():
        token = _generate_and_store_token(email, intent="verify")
    response = session_client.get(f"/login/email?token={token}")
    assert response.status_code == 400
    assert database.users.find_one(
        {"_id": user_id, "identities": {"$elemMatch": {"identifier": email, "verified": False}}}
    )


def test_contact_email_claims(
    client,
    another_client,
    database,
    user_id,
    another_user_id,
    capture_verification_tokens,
    ensure_demo_users,
):
    """An unverified claim on an email does not block another account from adding it,
    but an email verified by another account cannot be claimed."""
    email = "contested@datalab-org.io"
    originals = {_id: database.users.find_one({"_id": _id}) for _id in (user_id, another_user_id)}
    try:
        assert client.patch(f"/users/{user_id}", json={"contact_email": email}).status_code == 200
        response = another_client.patch(f"/users/{another_user_id}", json={"contact_email": email})
        assert response.status_code == 200
        assert database.users.count_documents({"identities.identifier": email}) == 1
        assert database.users.find_one({"_id": another_user_id, "identities.identifier": email})
        assert database.users.find_one({"_id": user_id})["contact_email"] is None

        database.users.update_one(
            {"_id": another_user_id, "identities.identifier": email},
            {"$set": {"identities.$.verified": True}},
        )
        response = client.patch(f"/users/{user_id}", json={"contact_email": email})
        assert response.status_code == 409
        assert database.users.find_one({"_id": another_user_id, "identities.identifier": email})
    finally:
        for _id, doc in originals.items():
            database.users.replace_one({"_id": _id}, doc)


def test_magic_link_ignores_claim_made_after_release(
    unauthenticated_session_client,
    app,
    database,
    user_id,
    monkeypatch,
    restore_user,
):
    """An unverified claim on an email that appears between the release of claims and
    the account lookup (e.g., from a concurrent profile update) must neither be verified
    by, nor log in, the owner of the email who follows a magic link."""
    import pydatalab.routes.v0_1.auth

    victim_email = "victim-race@datalab-org.io"
    database.users.update_one(
        {"_id": user_id},
        {
            "$push": {
                "identities": {
                    "identity_type": "email",
                    "identifier": victim_email,
                    "name": victim_email,
                    "verified": False,
                }
            },
            "$set": {"contact_email": victim_email},
        },
    )
    # Simulate the claim being (re-)inserted just after the release has run
    monkeypatch.setattr(
        pydatalab.routes.v0_1.auth, "_release_unverified_email_claims", lambda *_, **__: None
    )

    def follow_magic_link():
        with app.app_context():
            token = _generate_and_store_token(victim_email, intent="register")
        with app.extensions["mail"].record_messages():
            return unauthenticated_session_client.get(f"/login/email?token={token}")

    # The claim blocks the creation of the owner's account (identities are unique across
    # users), but must not log them in to the claimant's account nor verify the claim
    response = follow_magic_link()
    assert response.status_code == 409
    with unauthenticated_session_client.session_transaction() as sess:
        assert "_user_id" not in sess
    claimant = database.users.find_one({"_id": user_id})
    assert any(
        i["identifier"] == victim_email and not i["verified"] for i in claimant["identities"]
    )
    assert database.users.count_documents({"identities.identifier": victim_email}) == 1

    # Retrying, with the claim no longer re-inserted, releases it and signs the owner in
    monkeypatch.undo()
    response = follow_magic_link()
    assert response.status_code == 307
    victim = database.users.find_one({"identities.identifier": victim_email})
    assert victim["_id"] != user_id
    assert victim["identities"][0]["verified"] is True
    with unauthenticated_session_client.session_transaction() as sess:
        assert sess["_user_id"] == str(victim["_id"])
    claimant = database.users.find_one({"_id": user_id})
    assert not any(i["identifier"] == victim_email for i in claimant["identities"])

    database.users.delete_one({"_id": victim["_id"]})


def test_unrequested_link_notice(monkeypatch):
    """Link emails ask recipients to report links they did not request, naming the
    maintainer's contact email when one is configured."""
    from pydatalab import config
    from pydatalab.models.people import Person
    from pydatalab.routes.v0_1.auth import _unrequested_link_notice

    monkeypatch.setattr(config.CONFIG, "DEPLOYMENT_METADATA", None)
    notice = _unrequested_link_notice()
    assert "did not request this link" in notice
    assert "administrator" in notice

    monkeypatch.setattr(
        config.CONFIG,
        "DEPLOYMENT_METADATA",
        config.DeploymentMetadata(
            maintainer=Person(display_name="Admin", contact_email="admin@datalab-org.io")
        ),
    )
    assert "admin@datalab-org.io" in _unrequested_link_notice()


@pytest.mark.parametrize(
    "referrer",
    [
        "https://attacker.example/collect",
        "https://datalab.example.org.attacker.example",
        "//attacker.example",
        "datalab.example.org",
        "https://datalab.example.org",
    ],
)
def test_magic_link_ignores_client_referrer(
    unauthenticated_client, app, database, monkeypatch, referrer
):
    """The emailed magic link must always point at `APP_URL`, whatever referrer the
    client sends, otherwise anyone who knows a user's email address could have their
    login token sent to a host they control."""
    from pydatalab import config

    monkeypatch.setattr(config.CONFIG, "APP_URL", "https://datalab.example.org/")
    database.magic_links.delete_many({})

    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": "referrer-test@datalab-org.io", "referrer": referrer},
        )
        assert response.status_code == 200
        assert len(outbox) == 1

    token = database.magic_links.find_one()["jwt"]
    body = outbox[0].body
    assert f"https://datalab.example.org?token={token}" in body
    assert "attacker" not in body
    assert body.count(token) == 1


def test_magic_link_foreign_referrer_is_logged(unauthenticated_client, app, monkeypatch):
    from pydatalab.routes.v0_1 import auth

    warning = MagicMock()
    monkeypatch.setattr(auth.LOGGER, "warning", warning)

    with app.extensions["mail"].record_messages():
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": "logged@datalab-org.io", "referrer": "https://attacker.example"},
        )
        assert response.status_code == 200
    assert warning.call_count == 1
    assert "https://attacker.example" in warning.call_args.args

    warning.reset_mock()
    with app.extensions["mail"].record_messages():
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": "logged@datalab-org.io", "referrer": "https://datalab.example.org"},
        )
        assert response.status_code == 200
    assert warning.call_count == 0


def test_magic_link_requires_app_url(unauthenticated_client, app, database, monkeypatch):
    """Without `APP_URL` there is no trusted address to build the link from, so no
    magic links should be generated or sent."""
    from pydatalab import config

    monkeypatch.setattr(config.CONFIG, "APP_URL", None)
    database.magic_links.delete_many({})

    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"email": "no-app-url@datalab-org.io", "referrer": "https://attacker.example"},
        )
        assert response.status_code == 403
        assert "APP_URL" in response.json["message"]
        assert len(outbox) == 0
    assert database.magic_links.count_documents({}) == 0
