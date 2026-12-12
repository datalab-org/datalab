# This file was edited with the assistance of an AI model and requires human review from the contributor.
"""Unit tests for the JSON and pretty log formatters in `pydatalab.logger`."""

import io
import json
import logging

import pytest

from pydatalab.logger import (
    AnsiColorFormatter,
    JSONFormatter,
    LogContextFilter,
    pretty_print_json_logs,
    request_id_var,
)

REQUIRED_FIELDS = ("ts", "level", "logger", "msg", "request_id", "source", "pid", "kind")


@pytest.fixture
def capture():
    """Yields a logger and a function returning everything its handler has written,
    with the handler's formatter selectable per test."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(LogContextFilter())
    logger = logging.getLogger("pydatalab.tests.logger")
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.DEBUG)

    def _set_formatter(formatter: logging.Formatter):
        handler.setFormatter(formatter)
        return logger, stream.getvalue

    yield _set_formatter
    logger.handlers = []


def _json_lines(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines()]


def test_json_formatter_required_fields(capture):
    logger, output = capture(JSONFormatter())
    logger.info("Hello %s", "world")

    (line,) = _json_lines(output())
    assert all(field in line for field in REQUIRED_FIELDS)
    assert line["msg"] == "Hello world"
    assert line["level"] == "info"
    assert line["logger"] == "pydatalab.tests.logger"
    assert line["request_id"] is None
    assert line["kind"] == "app"
    assert isinstance(line["pid"], int)
    assert "test_logger:test_json_formatter_required_fields:" in line["source"]
    assert line["ts"].endswith("Z")
    assert len(line["ts"]) == len("2026-12-05T14:03:11.123Z")
    assert "user_id" not in line
    assert "exception" not in line


@pytest.mark.parametrize(
    "level, name",
    [
        (logging.DEBUG, "debug"),
        (logging.INFO, "info"),
        (logging.WARNING, "warning"),
        (logging.ERROR, "error"),
        (logging.CRITICAL, "critical"),
    ],
)
def test_json_formatter_level_names(capture, level, name):
    logger, output = capture(JSONFormatter())
    logger.log(level, "message")
    assert _json_lines(output())[0]["level"] == name


def test_json_formatter_request_id(capture):
    logger, output = capture(JSONFormatter())
    full_id = "0123456789abcdef0123456789abcdef"
    token = request_id_var.set(full_id)
    try:
        logger.info("in a request")
    finally:
        request_id_var.reset(token)
    assert _json_lines(output())[0]["request_id"] == full_id


def test_json_formatter_merges_extras(capture):
    logger, output = capture(JSONFormatter())

    class Unserialisable:
        def __str__(self):
            return "unserialisable!"

    logger.info(
        "With extras",
        extra={
            "task_id": "abc",
            "duration_ms": 1.5,
            "nested": {"a": [1, 2]},
            "obj": Unserialisable(),
            "kind": "access",
            # Must not overwrite the contract fields
            "ts": "not-a-timestamp",
            "pid": "not-a-pid",
            "source_override": "some.module:func:1",
        },
    )
    (line,) = _json_lines(output())
    assert line["task_id"] == "abc"
    assert line["duration_ms"] == 1.5
    assert line["nested"] == {"a": [1, 2]}
    assert line["obj"] == "unserialisable!"
    assert line["kind"] == "access"
    assert line["ts"] != "not-a-timestamp"
    assert isinstance(line["pid"], int)
    assert line["source"] == "some.module:func:1"
    assert "source_override" not in line
    assert "full_request_id" not in line


def test_json_formatter_exception_is_single_line(capture):
    logger, output = capture(JSONFormatter())
    try:
        raise ValueError("bad value")
    except ValueError:
        logger.exception("Something failed")

    text = output()
    assert len(text.strip().splitlines()) == 1
    (line,) = _json_lines(text)
    assert line["level"] == "error"
    assert line["msg"] == "Something failed"
    assert "Traceback" in line["exception"]
    assert "ValueError: bad value" in line["exception"]


def test_pretty_formatter_smoke(capture):
    logger, output = capture(AnsiColorFormatter())
    logger.info("Plain message")
    text = output()
    assert "Plain message" in text
    assert "(PID:" in text
    assert "kind=" not in text


def test_pretty_formatter_shows_extras(capture):
    logger, output = capture(AnsiColorFormatter())
    logger.info("Task %s: done", "abc", extra={"block_type": "xrd", "note": "has spaces"})
    text = output()
    assert 'Task abc: done block_type=xrd note="has spaces"' in text
    # Extras come before the PID/source suffix
    assert text.index("block_type=xrd") < text.index("(PID:")


def test_pretty_formatter_hides_access_extras(capture):
    logger, output = capture(AnsiColorFormatter())
    logger.info('"GET /info" 200 in 1.0ms', extra={"kind": "access", "method": "GET"})
    assert "method=" not in output()


def test_pretty_formatter_shortens_request_ids(capture):
    logger, output = capture(AnsiColorFormatter())
    token = request_id_var.set("0123456789abcdef0123456789abcdef")
    try:
        logger.info("in a request")
    finally:
        request_id_var.reset(token)
    token = request_id_var.set("block_task_cleanup")
    try:
        logger.info("in a named job")
    finally:
        request_id_var.reset(token)
    text = output()
    assert "01234567" in text
    assert "0123456789" not in text
    assert "block_task_cleanup" in text


def test_pretty_print_json_logs(capture):
    logger, output = capture(JSONFormatter())
    token = request_id_var.set("0123456789abcdef0123456789abcdef")
    try:
        logger.warning("Watch out", extra={"block_type": "xrd"})
        try:
            raise RuntimeError("kaboom")
        except RuntimeError:
            logger.exception("It broke")
    finally:
        request_id_var.reset(token)

    stream = io.StringIO("not json at all\n" + output() + "[1, 2]\n")
    out = io.StringIO()
    pretty_print_json_logs(stream, out)
    lines = out.getvalue().splitlines()

    assert lines[0] == "not json at all"
    assert "WARN" in lines[1]
    assert "Watch out block_type=xrd" in lines[1]
    assert "01234567" in lines[1]
    assert "It broke" in lines[2]
    assert "RuntimeError: kaboom" in out.getvalue()
    assert lines[-1] == "[1, 2]"


@pytest.mark.parametrize("log_format", ["pretty", "json"])
def test_gunicorn_logger_uses_datalab_handler_in_json_mode(monkeypatch, log_format):
    pytest.importorskip("gunicorn")
    from gunicorn.config import Config

    import pydatalab.logger
    from pydatalab.config import CONFIG
    from pydatalab.gunicorn_logging import GunicornLogger

    console_handler = logging.StreamHandler(io.StringIO())
    monkeypatch.setattr(CONFIG, "LOG_FORMAT", log_format)
    monkeypatch.setattr(pydatalab.logger, "CONSOLE_HANDLER", console_handler)

    error_log = logging.getLogger("gunicorn.error")
    original_handlers = list(error_log.handlers)
    try:
        GunicornLogger(Config())
        if log_format == "json":
            assert console_handler in error_log.handlers
            assert not any(getattr(h, "_gunicorn", False) for h in error_log.handlers)
        else:
            assert console_handler not in error_log.handlers
            assert any(getattr(h, "_gunicorn", False) for h in error_log.handlers)
    finally:
        error_log.handlers = original_handlers


@pytest.mark.parametrize(
    "email, expected",
    [
        ("jane@cam.ac.uk", "j***@cam.ac.uk"),
        ("Jane.Doe+tag@example.org", "J***@example.org"),
        ("  jane@cam.ac.uk ", "j***@cam.ac.uk"),
        ("a@b@cam.ac.uk", "a***@cam.ac.uk"),
        ("@cam.ac.uk", "***@cam.ac.uk"),
        ("jane", "j***"),
        ("", ""),
        (None, "None"),
        (12345, "1***"),
    ],
)
def test_mask_email(email, expected):
    from pydatalab.logger import mask_email

    assert mask_email(email) == expected


def test_mask_emails_in_text():
    from pydatalab.logger import mask_emails_in_text

    text = "{'jane@cam.ac.uk': (550, b'No such user')}, sent from <noreply@datalab.example.org>"
    masked = mask_emails_in_text(text)
    assert (
        masked == "{'j***@cam.ac.uk': (550, b'No such user')}, sent from <n***@datalab.example.org>"
    )
    assert mask_emails_in_text("no addresses here") == "no addresses here"
    assert mask_emails_in_text(ValueError("bad jane@cam.ac.uk")) == "bad j***@cam.ac.uk"


def test_debug_is_off_by_default():
    """`CONFIG.DEBUG` defaults to off; the test suite (and `invoke dev.serve`) enable it."""
    from pydatalab.config import ServerConfig

    assert ServerConfig.model_fields["DEBUG"].default is False
