# This file was edited with the assistance of an AI model and requires human review from the contributor.

"""Tests for the per-request access log lines, request IDs and log context
(user ID, background task fields) as rendered by the JSON log formatter."""

import io
import json
import logging

import pytest

from pydatalab.models.tasks import BlockProcessingTaskSpec, Task, TaskStatus, TaskType

ACCESS_FIELDS = ("method", "path", "route", "status", "duration_ms", "bytes", "client_ip")


@pytest.fixture
def json_logs():
    """Attach a JSON-formatted handler to the main logger for the duration of the
    test, returning a function that parses everything logged so far."""
    from pydatalab.logger import LOGGER, JSONFormatter, LogContextFilter

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JSONFormatter())
    handler.addFilter(LogContextFilter())
    LOGGER.addHandler(handler)

    def _lines() -> list[dict]:
        return [json.loads(line) for line in stream.getvalue().splitlines()]

    yield _lines
    LOGGER.removeHandler(handler)


def _access_lines(lines: list[dict], path: str | None = None) -> list[dict]:
    return [
        line
        for line in lines
        if line["kind"] == "access" and (path is None or line["path"] == path)
    ]


def test_access_line_fields(unauthenticated_client, json_logs):
    response = unauthenticated_client.get("/info?secret=token")
    assert response.status_code == 200

    (line,) = _access_lines(json_logs(), "/info")
    assert all(field in line for field in ACCESS_FIELDS)
    assert line["method"] == "GET"
    assert line["path"] == "/info"
    assert "secret" not in json.dumps(line)
    assert line["route"] == "info.get_info"
    assert line["status"] == 200
    assert isinstance(line["duration_ms"], float)
    assert line["bytes"] == len(response.data)
    assert line["client_ip"] == "127.0.0.1"
    assert line["level"] == "info"
    assert line["request_id"] == response.headers["X-Request-ID"]
    assert line["source"].startswith("pydatalab.routes.v0_1.info:get_info:")


def test_access_line_for_versioned_route(unauthenticated_client, json_logs):
    response = unauthenticated_client.get("/v0.1/info")
    assert response.status_code == 200
    (line,) = _access_lines(json_logs(), "/v0.1/info")
    assert line["route"] == "info.get_info"


def test_access_line_404_has_null_route(unauthenticated_client, json_logs):
    response = unauthenticated_client.get("/this-route-does-not-exist")
    assert response.status_code == 404
    (line,) = _access_lines(json_logs(), "/this-route-does-not-exist")
    assert line["route"] is None
    assert line["status"] == 404


def test_access_line_client_ip_from_forwarded_for(unauthenticated_client, json_logs):
    unauthenticated_client.get("/info", headers={"X-Forwarded-For": "203.0.113.7, 198.51.100.2"})
    unauthenticated_client.get("/info", headers={"X-Forwarded-For": "203.0.113.9"})
    first, second = _access_lines(json_logs(), "/info")
    assert first["client_ip"] == "198.51.100.2"
    assert second["client_ip"] == "203.0.113.9"


def test_valid_incoming_request_id_is_reused(unauthenticated_client, json_logs):
    request_id = "3f9c0a1b2c3d4e5f60718293a4b5c6d7"
    response = unauthenticated_client.get("/info", headers={"X-Request-ID": request_id})
    assert response.headers["X-Request-ID"] == request_id
    (line,) = _access_lines(json_logs(), "/info")
    assert line["request_id"] == request_id


@pytest.mark.parametrize(
    "bad_id", ["short", "has spaces in it", "x" * 65, "semi;colon-injection", "slash/in/the/id"]
)
def test_invalid_incoming_request_id_is_replaced(unauthenticated_client, json_logs, bad_id):
    response = unauthenticated_client.get("/info", headers={"X-Request-ID": bad_id})
    returned = response.headers["X-Request-ID"]
    assert returned != bad_id
    assert len(returned) >= 8
    (line,) = _access_lines(json_logs(), "/info")
    assert line["request_id"] == returned


def test_generated_request_ids_are_unique(unauthenticated_client):
    ids = {unauthenticated_client.get("/info").headers["X-Request-ID"] for _ in range(5)}
    assert len(ids) == 5


@pytest.mark.parametrize(
    "url", ["/healthcheck/is_ready", "/healthcheck/is_alive", "/v0.1/healthcheck/is_ready"]
)
def test_successful_healthcheck_is_not_logged(unauthenticated_client, json_logs, url):
    response = unauthenticated_client.get(url)
    assert response.status_code == 200
    assert "X-Request-ID" in response.headers
    assert not _access_lines(json_logs())


def test_failed_healthcheck_is_logged(unauthenticated_client, json_logs, monkeypatch):
    import pydatalab.mongo

    def unreachable():
        raise RuntimeError("database unreachable")

    monkeypatch.setattr(pydatalab.mongo, "check_mongo_connection", unreachable)
    response = unauthenticated_client.get("/healthcheck/is_ready")
    assert response.status_code == 502
    (line,) = _access_lines(json_logs(), "/healthcheck/is_ready")
    assert line["status"] == 502
    assert line["route"] == "healthcheck.is_ready"


def test_user_id_for_authenticated_request(client, user_id, json_logs):
    response = client.get("/samples/")
    assert response.status_code == 200
    (line,) = _access_lines(json_logs(), "/samples/")
    assert line["user_id"] == str(user_id)
    assert "@" not in line["user_id"]


def test_no_user_id_for_anonymous_request(unauthenticated_client, json_logs):
    unauthenticated_client.get("/samples/")
    (line,) = _access_lines(json_logs(), "/samples/")
    assert "user_id" not in line


def test_background_task_lines_have_task_fields(app, user_id, database, json_logs):
    import pydatalab.routes.v0_1.blocks as blocks_mod

    blocks_mod._app = app
    task_id = "test-logging-async-error"
    database.tasks.insert_one(
        Task(
            task_id=task_id,
            type=TaskType.BLOCK_PROCESSING,
            creator_id=user_id,
            status=TaskStatus.PENDING,
            spec=BlockProcessingTaskSpec(item_id="x", block_id="y"),
        ).model_dump()
    )

    try:
        blocks_mod._process_block_async(
            task_id,
            {"blocktype": "nonexistent_type", "block_id": "y", "item_id": "x"},
            None,
            str(user_id),
        )
    finally:
        database.tasks.delete_one({"task_id": task_id})
        blocks_mod._app = None

    task_lines = [line for line in json_logs() if line.get("task_id") == task_id]
    assert [line["task_status"] for line in task_lines] == ["processing", "error"]
    for line in task_lines:
        assert line["block_type"] == "nonexistent_type"
        assert line["item_id"] == "x"
        assert line["kind"] == "app"
        assert line["user_id"] == str(user_id)
    started, failed = task_lines
    assert "duration_ms" not in started
    assert isinstance(failed["duration_ms"], float)
    assert failed["level"] == "error"
    assert "Traceback" in failed["exception"]


@pytest.fixture
def debug_json_logs(json_logs):
    """As `json_logs`, with the main logger at debug level for the duration of the test."""
    from pydatalab.logger import LOGGER

    previous_level = LOGGER.level
    LOGGER.setLevel(logging.DEBUG)
    yield json_logs
    LOGGER.setLevel(previous_level)


def test_magic_link_log_lines_mask_email(unauthenticated_client, app, database, debug_json_logs):
    """Log lines about magic links and the accounts they create never contain the
    raw email address, only its masked form."""
    email = "masked-logging@datalab-org.io"
    database.magic_links.delete_many({})
    with app.extensions["mail"].record_messages() as outbox:
        response = unauthenticated_client.post(
            "/login/magic-link", json={"email": email, "referrer": "datalab.example.org"}
        )
        assert response.status_code == 200
        assert len(outbox) == 1

    token = database.magic_links.find_one({"email": email})["jwt"]
    response = unauthenticated_client.post("/login/email", json={"token": token})
    assert response.status_code == 200

    lines = debug_json_logs()
    assert email not in json.dumps(lines)
    messages = [line["msg"] for line in lines]
    assert "Magic-link login for m***@datalab-org.io via 'email' token" in messages
    assert any(
        message.startswith("Sending email to m***@datalab-org.io with subject ")
        for message in messages
    )
    assert any(
        message.startswith("Inserting new ") and "m***@datalab-org.io" in message
        for message in messages
    )

    database.users.delete_many({"identities.identifier": email})
    database.magic_links.delete_many({})


def test_rejected_registration_log_line_masks_email(unauthenticated_client, debug_json_logs):
    email = "banned_email@gmail.com"
    response = unauthenticated_client.post(
        "/login/magic-link", json={"email": email, "referrer": "datalab.example.org"}
    )
    assert response.status_code == 403

    lines = debug_json_logs()
    assert email not in json.dumps(lines)
    assert "Did not allow b***@gmail.com to register an account" in [line["msg"] for line in lines]
