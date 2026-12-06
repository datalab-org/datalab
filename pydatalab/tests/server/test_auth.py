# This file was edited with the assistance of an AI model and requires human review from the contributor.

import datetime
import re
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from bson import ObjectId
from flask import session

from pydatalab.routes.v0_1.auth import (
    EMAIL_LOGIN_EXPIRATION,
    EMAIL_LOGIN_SESSION_KEY,
    REMEMBER_ME_SESSION_KEY,
    _check_email_domain,
    _generate_and_store_token,
    _is_safe_oauth_next_path,
    _oauth_next_session_key,
    _redirect_to_referer,
    _store_magic_link,
    redirect_to_ui,
    store_oauth_next_path,
)


def _bound_email_login(app, client, email, intent="register", remember=False):
    """Create an email sign-in as if it had been requested by `client`'s browser,
    returning its token and code."""
    with app.app_context():
        login_id, token, code = _store_magic_link(
            email,
            intent,
            remember=remember,
            lifetime=EMAIL_LOGIN_EXPIRATION,
            with_code=True,
        )
    with client.session_transaction() as sess:
        sess[EMAIL_LOGIN_SESSION_KEY] = str(login_id)
    return token, code


def _token_from_email(message) -> str:
    """Extract the sign-in token from the link in an emailed message."""
    match = re.search(r"#token=([A-Za-z0-9_-]+)", message.body)
    assert match, message.body
    return match.group(1)


def _code_from_email(message) -> str:
    """Extract the sign-in code from an emailed message."""
    match = re.search(r"\b([A-Z2-9]{4}-[A-Z2-9]{4})\b", message.body)
    assert match, message.body
    return match.group(1)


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
        token = _token_from_email(outbox[0])

    doc = database.magic_links.find_one()
    assert "token_hash" in doc
    assert token not in str(doc)

    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post("/login/email", json={"token": token})
        assert response.status_code == 200
        new_user = database.users.find_one({"contact_email": "test@datalab-org.io"})
        assert new_user
        assert new_user["account_status"] == "unverified"
        assert len(outbox) == 1  # Should be a notification to admins


def test_magic_links_expected_failures(unauthenticated_client, app):
    with app.extensions["mail"].record_messages() as outbox:
        # The web app no longer sends a referrer, so only a missing email is rejected
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={"referrer": "datalab.example.org"},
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

        response = unauthenticated_client.post("/login/email", json={"token": "unused"})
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

    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post(
            "/login/magic-link",
            json={
                "email": "remember-me@datalab-org.io",
                "remember": remember,
            },
        )
        assert response.status_code == 200

        token = _token_from_email(outbox[0])
        response = unauthenticated_client.post("/login/email", json={"token": token})
        assert response.status_code == 200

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
    token, _ = _bound_email_login(app, session_client, email, intent="register")

    with app.extensions["mail"].record_messages():
        response = session_client.post("/login/email", json={"token": token})
    assert response.status_code == 200

    assert not database.users.find_one({"_id": user_id, "identities.identifier": email})
    new_user = database.users.find_one({"identities.identifier": email})
    assert new_user["_id"] != user_id
    with session_client.session_transaction() as sess:
        assert sess["_user_id"] == str(new_user["_id"])

    database.users.delete_one({"_id": new_user["_id"]})


def test_magic_link_switches_logged_in_user(session_client, app, database, user_id):
    """Following a login link for another user's email while logged in should log in
    as that user, without modifying either account."""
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
    token, _ = _bound_email_login(app, session_client, email, intent="login")

    response = session_client.post("/login/email", json={"token": token})
    assert response.status_code == 200

    assert not database.users.find_one({"_id": user_id, "identities.identifier": email})
    assert database.users.count_documents({"identities.identifier": email}) == 1
    with session_client.session_transaction() as sess:
        assert sess["_user_id"] == str(other_user_id)

    database.users.delete_one({"_id": other_user_id})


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
def test_redirect_to_referer_strips_token(app, monkeypatch, referer, expected_location):
    """Without `APP_URL`, logins (now only via OAuth, as magic links require `APP_URL`)
    redirect back to the referer, which must not include any `token`, otherwise the UI
    could redirect back to the API in a loop (see #2067)."""
    from pydatalab import config

    monkeypatch.setattr(config.CONFIG, "APP_URL", None)
    monkeypatch.setattr(config.CONFIG, "ROOT_PATH", "/")

    headers = {"Referer": referer} if referer else {}
    with app.test_request_context("/", headers=headers):
        response = _redirect_to_referer()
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
    token, _ = _bound_email_login(
        app, unauthenticated_client, "new-user@datalab-org.io", intent="register"
    )
    response = unauthenticated_client.post("/login/email", json={"token": token})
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

    token, _ = _bound_email_login(
        app, unauthenticated_session_client, victim_email, intent="register"
    )
    with app.extensions["mail"].record_messages():
        response = unauthenticated_session_client.post("/login/email", json={"token": token})
    assert response.status_code == 200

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

    token, _ = _bound_email_login(app, unauthenticated_client, victim_email, intent="login")
    response = unauthenticated_client.post("/login/email", json={"token": token})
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
    response = app.test_client().post("/login/email", json={"token": token})
    assert response.status_code == 403, response.get_data(as_text=True)
    assert not is_verified()

    # Nor does following it while logged in as someone else
    other_client = app.test_client()
    with other_client.session_transaction() as sess:
        sess["_user_id"] = str(another_user_id)
    response = other_client.post("/login/email", json={"token": token})
    assert response.status_code == 403, response.get_data(as_text=True)
    assert not is_verified()

    # Following it as the requesting account verifies the email
    response = session_client.post("/login/email", json={"token": token})
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.json["intent"] == "verify"
    assert is_verified()

    # Verification links can only be used once
    response = session_client.post("/login/email", json={"token": token})
    assert response.status_code == 400, response.get_data(as_text=True)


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
    response = session_client.post("/login/email", json={"token": token})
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
        token, _ = _bound_email_login(
            app, unauthenticated_session_client, victim_email, intent="register"
        )
        with app.extensions["mail"].record_messages():
            return unauthenticated_session_client.post("/login/email", json={"token": token})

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
    assert response.status_code == 200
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


# ──────────────────────────────────────────────
# Browser-bound email sign-in links and codes
# ──────────────────────────────────────────────


@pytest.fixture
def browser_factory(app):
    """Returns a factory of test clients with their own cookie jars, i.e., separate browsers."""
    from flask.testing import FlaskClient

    app.test_client_class = FlaskClient
    return app.test_client


def _request_sign_in(app, browser, email):
    """Request an email sign-in from `browser`, returning the emailed message."""
    with app.extensions["mail"].record_messages() as outbox:
        response = browser.post("/login/magic-link", json={"email": email})
        assert response.status_code == 200, response.get_data(as_text=True)
        assert len(outbox) == 1
    return outbox[0]


def _logged_in_user_id(browser):
    with browser.session_transaction() as sess:
        return sess.get("_user_id")


def test_sign_in_email_contents(app, browser_factory, database):
    """The email links to the confirmation page of the web app at `APP_URL` (with the token
    in the URL fragment), offers a code, and has both plain-text and HTML bodies."""
    database.magic_links.delete_many({})
    message = _request_sign_in(app, browser_factory(), "contents@datalab-org.io")

    token = _token_from_email(message)
    code = _code_from_email(message)
    link = f"https://datalab.example.org/login/confirm#token={token}"
    assert link in message.body
    assert "?token=" not in message.body
    assert message.html is not None
    assert f'href="{link}"' in message.html
    assert code in message.html
    assert "Register" in message.html
    assert "15 minutes" in message.body

    # Only hashes of the token and code are stored
    doc = database.magic_links.find_one()
    assert token not in str(doc)
    assert code.replace("-", "") not in str(doc)


def test_sign_in_email_ignores_referrer(app, browser_factory, database):
    """Any referrer sent by a client is ignored when building the emailed link."""
    with app.extensions["mail"].record_messages() as outbox:
        response = browser_factory().post(
            "/login/magic-link",
            json={"email": "referrer@datalab-org.io", "referrer": "https://attacker.example"},
        )
        assert response.status_code == 200
    assert "attacker" not in outbox[0].body
    assert "attacker" not in outbox[0].html


def test_sign_in_link_only_works_in_requesting_browser(app, browser_factory, database):
    """A link opened in another browser (e.g., by a link scanner) is rejected without being
    used up; it then works once in the requesting browser, and never again."""
    email = "bound-link@datalab-org.io"
    requester = browser_factory()
    token = _token_from_email(_request_sign_in(app, requester, email))

    scanner = browser_factory()
    response = scanner.post("/login/email", json={"token": token})
    assert response.status_code == 403
    assert "browser in which it was requested" in response.json["message"]
    assert _logged_in_user_id(scanner) is None

    response = requester.post("/login/email", json={"token": token})
    assert response.status_code == 200, response.get_data(as_text=True)
    user = database.users.find_one({"identities.identifier": email})
    assert _logged_in_user_id(requester) == str(user["_id"])
    assert database.magic_links.count_documents({"email": email}) == 0

    # Single-use, both in the requesting browser and elsewhere
    assert requester.post("/login/email", json={"token": token}).status_code == 400
    assert scanner.post("/login/email", json={"token": token}).status_code == 400

    database.users.delete_one({"_id": user["_id"]})


def test_sign_in_link_superseded_by_newer_request(app, browser_factory, database):
    """Only the most recent sign-in requested by a browser can be redeemed there."""
    email = "superseded@datalab-org.io"
    browser = browser_factory()
    old_token = _token_from_email(_request_sign_in(app, browser, email))
    new_token = _token_from_email(_request_sign_in(app, browser, email))

    assert browser.post("/login/email", json={"token": old_token}).status_code == 403
    assert browser.post("/login/email", json={"token": new_token}).status_code == 200

    database.users.delete_one({"identities.identifier": email})
    database.magic_links.delete_many({"email": email})


def test_sign_in_code(app, browser_factory, database):
    """The emailed code signs in the requesting browser (ignoring case, spaces and dashes),
    but not any other browser."""
    email = "code@datalab-org.io"
    requester = browser_factory()
    code = _code_from_email(_request_sign_in(app, requester, email))

    other = browser_factory()
    response = other.post("/login/email", json={"code": code})
    assert response.status_code == 400
    assert _logged_in_user_id(other) is None

    response = requester.post("/login/email", json={"code": f" {code.lower()} "})
    assert response.status_code == 200, response.get_data(as_text=True)
    user = database.users.find_one({"identities.identifier": email})
    assert _logged_in_user_id(requester) == str(user["_id"])

    # The link from the same email has been used up along with the code
    assert requester.post("/login/email", json={"code": code}).status_code == 400

    database.users.delete_one({"_id": user["_id"]})


def test_sign_in_code_attempts_are_limited(app, browser_factory, database):
    """After too many incorrect codes the sign-in is discarded, so even the correct code
    (and the link) no longer work."""
    from pydatalab.routes.v0_1.auth import EMAIL_LOGIN_MAX_CODE_ATTEMPTS

    email = "guessing@datalab-org.io"
    browser = browser_factory()
    message = _request_sign_in(app, browser, email)
    code, token = _code_from_email(message), _token_from_email(message)
    wrong_code = "AAAA-AAAA" if code != "AAAA-AAAA" else "BBBB-BBBB"

    for attempt in range(1, EMAIL_LOGIN_MAX_CODE_ATTEMPTS):
        response = browser.post("/login/email", json={"code": wrong_code})
        assert response.status_code == 400
        assert f"{EMAIL_LOGIN_MAX_CODE_ATTEMPTS - attempt} attempt" in response.json["message"]

    response = browser.post("/login/email", json={"code": wrong_code})
    assert response.status_code == 400
    assert "Too many incorrect codes" in response.json["message"]
    assert database.magic_links.count_documents({"email": email}) == 0

    assert browser.post("/login/email", json={"code": code}).status_code == 400
    assert browser.post("/login/email", json={"token": token}).status_code == 400
    assert _logged_in_user_id(browser) is None


def test_expired_sign_in_is_rejected(app, browser_factory, database):
    email = "expired@datalab-org.io"
    browser = browser_factory()
    message = _request_sign_in(app, browser, email)
    database.magic_links.update_one(
        {"email": email},
        {"$set": {"expires_at": datetime.datetime.now(datetime.timezone.utc)}},
    )

    assert (
        browser.post("/login/email", json={"token": _token_from_email(message)}).status_code == 400
    )
    assert browser.post("/login/email", json={"code": _code_from_email(message)}).status_code == 400
    assert _logged_in_user_id(browser) is None
    database.magic_links.delete_many({"email": email})


def test_sign_in_requests_are_rate_limited(app, browser_factory, database):
    from pydatalab.routes.v0_1.auth import EMAIL_LOGIN_MAX_REQUESTS

    email = "rate-limited@datalab-org.io"
    database.magic_links.delete_many({"email": email})
    for _ in range(EMAIL_LOGIN_MAX_REQUESTS):
        _request_sign_in(app, browser_factory(), email)

    with app.extensions["mail"].record_messages() as outbox:
        response = browser_factory().post("/login/magic-link", json={"email": email})
        assert response.status_code == 429
        assert len(outbox) == 0
    database.magic_links.delete_many({"email": email})


def test_pending_sign_in(app, browser_factory, database):
    """The requesting browser (only) can see which email it is about to sign in as."""
    email = "pending@datalab-org.io"
    browser = browser_factory()
    assert browser.get("/login/email/pending").status_code == 404

    _request_sign_in(app, browser, email)
    response = browser.get("/login/email/pending")
    assert response.status_code == 200
    assert response.json["email"] == email

    assert browser_factory().get("/login/email/pending").status_code == 404
    database.magic_links.delete_many({"email": email})


def test_sign_in_redemption_requires_token_or_code(browser_factory):
    response = browser_factory().post("/login/email", json={})
    assert response.status_code == 400
    # The previous GET endpoint that logged in directly from the link no longer exists
    assert browser_factory().get("/login/email?token=abc").status_code == 405


def test_email_sign_in_tokens_cannot_be_unbound(app):
    """Email sign-in tokens can only be created bound to the requesting browser."""
    with app.app_context(), pytest.raises(ValueError):
        _generate_and_store_token("unbound@datalab-org.io", intent="register")


def test_cli_login_tokens_only_for_test_users_in_testing_mode(
    app, browser_factory, database, monkeypatch
):
    """Tokens minted by invoke tasks work in any browser, repeatedly (for the e2e tests),
    but only for test users in testing mode."""
    from pydatalab import config
    from pydatalab.routes.v0_1.auth import TESTING_EMAIL_DOMAIN

    # Test users are created by the invoke tasks before tokens are minted for them
    email = f"cli-user@{TESTING_EMAIL_DOMAIN}"
    database.users.insert_one(
        {
            "display_name": email,
            "account_status": "active",
            "identities": [
                {"identity_type": "email", "identifier": email, "name": email, "verified": True}
            ],
        }
    )
    with app.app_context():
        token = _generate_and_store_token(email, intent="login", channel="cli")
        real_token = _generate_and_store_token(
            "real-person@datalab-org.io", intent="register", channel="cli"
        )

    assert browser_factory().post("/login/email", json={"token": token}).status_code == 403

    monkeypatch.setattr(config.CONFIG, "TESTING", True)
    for _ in range(2):
        browser = browser_factory()
        response = browser.post("/login/email", json={"token": token})
        assert response.status_code == 200, response.get_data(as_text=True)
        assert _logged_in_user_id(browser) is not None

    response = browser_factory().post("/login/email", json={"token": real_token})
    assert response.status_code == 403

    database.users.delete_one({"identities.identifier": email})
    database.magic_links.delete_many({"channel": "cli"})


def test_link_email_templates_escape_values(app):
    """The HTML email is rendered from an autoescaped Jinja template, so values (e.g., the
    deployment's `APP_URL` or maintainer details) cannot inject markup."""
    from pydatalab.routes.v0_1.auth import _render_link_email

    with app.test_request_context("/"):
        text, html_body = _render_link_email(
            heading="Sign in",
            intro='<script>alert("x")</script>',
            button_label="Sign in",
            link='https://datalab.example.org/login/confirm#token=a"onmouseover="alert(1)',
            link_instructions="Copy this link:",
            code="ABCDEFGH",
            validity="Expires soon.",
        )
    assert "<script>" not in html_body
    assert "&lt;script&gt;" in html_body
    assert '"onmouseover=' not in html_body
    assert "ABCD-EFGH" in html_body
    assert "ABCD-EFGH" in text
    assert '<script>alert("x")</script>' in text
