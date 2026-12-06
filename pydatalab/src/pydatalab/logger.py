# This file was edited with the assistance of an AI model and requires human review from the contributor.
import datetime
import json
import logging
import logging.handlers
import pathlib
import re
import sys
import time
from collections.abc import Callable
from contextvars import ContextVar
from functools import lru_cache, wraps
from typing import Any, TextIO

# Abbreviate the two long level names so that all levels fit in 5 characters
logging.addLevelName(logging.WARNING, "WARN")
logging.addLevelName(logging.CRITICAL, "CRIT")

LOG_FORMAT_STRING = (
    "%(asctime)s %(levelname)-5s %(request_id)s │ %(message)s (PID: %(process)d - %(source)s)"
)

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
"""Holds the ID of the request (or background task) currently being handled
in this context, used to correlate log lines; set per-request in `create_app`."""

PRETTY_REQUEST_ID_WIDTH = 8
"""Request IDs are shown in the pretty format padded/shortened to this width."""

_SHORTENABLE_ID_RE = re.compile(r"^[0-9a-fA-F-]{9,}$")
"""Matches generated (hex or UUID) IDs, which the pretty format shortens to their
first `PRETTY_REQUEST_ID_WIDTH` characters. Named IDs (e.g., periodic job names
such as `block_task_cleanup`) are shown in full."""

_LEVEL_NAMES = {
    logging.DEBUG: "debug",
    logging.INFO: "info",
    logging.WARNING: "warning",
    logging.ERROR: "error",
    logging.CRITICAL: "critical",
}

_STANDARD_RECORD_ATTRS = frozenset(
    logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys()
) | {"message", "asctime", "taskName"}

_CONTEXT_ATTRS = frozenset(
    {"request_id", "full_request_id", "source", "source_override", "user_id", "kind"}
)
"""Attributes set by `LogContextFilter` (or used internally) that are rendered
explicitly by the formatters, rather than as generic `extra` fields."""


def mask_email(email: Any) -> str:
    """Pseudonymise an email address for logging, keeping only its first character
    and full domain, e.g., `"jane@cam.ac.uk"` becomes `"j***@cam.ac.uk"`.

    Any input is accepted, so that this is safe to call on unvalidated data:
    `None` becomes `"None"`, an empty value stays empty, and a value without an
    `@` is treated as a local part only (e.g., `"jane"` becomes `"j***"`).

    Parameters:
        email: The email address (or any other value) to mask.

    Returns:
        The masked address.

    """
    if email is None:
        return "None"
    email = str(email).strip()
    if not email:
        return ""
    local, at, domain = email.rpartition("@")
    if not at:
        local, domain = email, ""
    masked_local = f"{local[0]}***" if local else "***"
    return f"{masked_local}{at}{domain}"


_EMAIL_RE = re.compile(r"[^\s@'\"<>(),;:\[\]{}]+@[^\s@'\"<>(),;:\[\]{}]+")
"""Loosely matches email addresses embedded in free text (e.g., exception messages)."""


def mask_emails_in_text(text: Any) -> str:
    """Apply `mask_email` to every email address found in the given text (e.g., the
    message of an SMTP exception, which may quote the recipient's address).

    Parameters:
        text: The text (or any other value, which is first converted to a string) to mask.

    Returns:
        The text with any email addresses masked.

    """
    return _EMAIL_RE.sub(lambda match: mask_email(match.group(0)), str(text))


def _record_extras(record: logging.LogRecord) -> dict[str, Any]:
    """Return any non-standard attributes attached to the record via `extra={...}`."""
    return {
        key: value
        for key, value in record.__dict__.items()
        if key not in _STANDARD_RECORD_ATTRS
        and key not in _CONTEXT_ATTRS
        and not key.startswith("_")
    }


def _short_request_id(request_id: str | None) -> str:
    """Render a request ID for the fixed-width pretty format."""
    request_id = request_id or ""
    if _SHORTENABLE_ID_RE.match(request_id):
        request_id = request_id[:PRETTY_REQUEST_ID_WIDTH]
    return request_id.ljust(PRETTY_REQUEST_ID_WIDTH)


def _current_user_id() -> str | None:
    """Return the stable database ID of the user authenticated for the current
    request, if any.

    Only a user that flask-login has *already* loaded for this request is used,
    so logging never triggers a database lookup of its own; outside of a request
    (or before the user has been loaded) this returns `None`.
    """
    try:
        from flask import g, has_request_context

        if not has_request_context():
            return None
        user = g.get("_login_user")
        if user is None or not getattr(user, "is_authenticated", False):
            return None
        user_id = getattr(user, "id", None)
        return str(user_id) if user_id is not None else None
    except Exception:
        return None


@lru_cache(maxsize=None)
def _module_from_path(pathname: str) -> str:
    """Resolve a source file path to a dotted module name by walking up
    the package tree, e.g., '.../src/pydatalab/main.py' -> 'pydatalab.main'."""
    path = pathlib.Path(pathname)
    parts = [path.stem]
    parent = path.parent
    while (parent / "__init__.py").exists():
        parts.append(parent.name)
        parent = parent.parent
    return ".".join(reversed(parts))


class LogContextFilter(logging.Filter):
    """Stamps each record with the current request/task ID (`full_request_id`,
    plus a fixed-width `request_id` for the pretty format, blank outside of any
    request), the ID of the authenticated user (if already loaded), the record
    `kind` (defaulting to `"app"`) and a concise 'module:function:lineno' source
    location (unless the record carries a `source_override`)."""

    def filter(self, record: logging.LogRecord) -> bool:
        full_request_id = request_id_var.get()
        record.full_request_id = full_request_id
        record.request_id = _short_request_id(full_request_id)
        record.user_id = _current_user_id()
        if not getattr(record, "kind", None):
            record.kind = "app"
        # Callers can supply `extra={"source_override": ...}` to attribute the
        # record to somewhere other than the line that emitted it (e.g., the
        # matched route for access logs)
        record.source = getattr(record, "source_override", None) or (
            f"{_module_from_path(record.pathname)}:{record.funcName}:{record.lineno}"
        )
        return True


class AnsiColorFormatter(logging.Formatter):
    """Truncating formatter that renders the timestamp, request ID and
    PID/source suffix in grey and the level name in a severity-dependent
    colour, leaving the message itself unstyled."""

    GREY = "\x1b[90m"
    RESET = "\x1b[0m"

    LOGLEVEL_COLORS = {
        logging.DEBUG: "36m",
        logging.INFO: "32m",
        logging.WARNING: "33m",
        logging.ERROR: "1;91m",
        logging.CRITICAL: "1;31m",
    }

    max_width = 2000

    def __init__(self, fmt: str = LOG_FORMAT_STRING):
        super().__init__(fmt)
        self._level_formatters = {}
        for level, color in self.LOGLEVEL_COLORS.items():
            # As each level gets its own formatter, the level name can be
            # coloured and padded statically, keeping any background
            # colour off the padding spaces
            level_name = logging.getLevelName(level)
            padding = " " * max(0, 5 - len(level_name))
            colored_fmt = (
                fmt.replace("%(asctime)s", f"{self.GREY}%(asctime)s{self.RESET}")
                .replace("%(levelname)-5s", f"\x1b[{color}{level_name}{self.RESET}{padding}")
                .replace("%(request_id)s", f"{self.GREY}%(request_id)s{self.RESET}")
                .replace("│", f"\x1b[{color}│{self.RESET}")
                .replace("(PID:", f"{self.GREY}(PID:")
            )
            if "(PID:" in fmt:
                colored_fmt += self.RESET
            self._level_formatters[level] = logging.Formatter(colored_fmt)

    max_extra_value_width = 100

    def _format_extras(self, record: logging.LogRecord) -> str:
        """Render any `extra` fields as short `key=value` pairs. Access lines are
        skipped, as their message already contains the same information."""
        if getattr(record, "kind", None) == "access":
            return ""
        pairs = []
        for key, value in _record_extras(record).items():
            text = value if isinstance(value, str) else json.dumps(value, default=str)
            if isinstance(value, str) and (
                not value or any(c.isspace() or c == "=" for c in value)
            ):
                text = json.dumps(value)
            if len(text) > self.max_extra_value_width:
                text = text[: self.max_extra_value_width] + "[...]"
            pairs.append(f"{key}={text}")
        return " ".join(pairs)

    def format(self, record: logging.LogRecord) -> str:
        extras = self._format_extras(record)
        if extras:
            # Render a copy with the extras appended to the message, so that
            # other handlers see the original record
            record = logging.makeLogRecord(record.__dict__)
            record.msg = f"{record.getMessage()} {extras}"
            record.args = None
        formatter = self._level_formatters.get(record.levelno)
        message = formatter.format(record) if formatter else super().format(record)
        if len(message) > self.max_width:
            message = message[: self.max_width] + "[...]"
        return message


class JSONFormatter(logging.Formatter):
    """Renders each record as a single-line JSON object, for ingestion by log
    aggregators (e.g., Loki).

    Always emits `ts`, `level`, `logger`, `msg`, `request_id`, `source`, `pid` and
    `kind`; adds `user_id` and `exception` when available, and merges any
    `extra={...}` fields as top-level keys (without overwriting the above).
    Values that cannot be serialised to JSON are rendered with `str()`.
    """

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.datetime.fromtimestamp(record.created, tz=datetime.timezone.utc)
        payload: dict[str, Any] = {
            "ts": ts.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": _LEVEL_NAMES.get(record.levelno, record.levelname.lower()),
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "full_request_id", None),
            "source": getattr(record, "source", None)
            or f"{_module_from_path(record.pathname)}:{record.funcName}:{record.lineno}",
            "pid": record.process,
            "kind": getattr(record, "kind", None) or "app",
        }
        user_id = getattr(record, "user_id", None)
        if user_id is not None:
            payload["user_id"] = user_id

        exception = None
        if record.exc_info:
            exception = self.formatException(record.exc_info)
        elif record.exc_text:
            exception = record.exc_text
        if record.stack_info:
            stack = self.formatStack(record.stack_info)
            exception = f"{exception}\n{stack}" if exception else stack
        if exception:
            payload["exception"] = exception

        for key, value in _record_extras(record).items():
            payload.setdefault(key, value)

        return json.dumps(payload, default=str)


CONSOLE_HANDLER: logging.Handler | None = None
"""The handler writing datalab's logs to the console, as created by `setup_log`."""


def setup_log(log_name: str = "pydatalab", log_level: int | None = None) -> logging.Logger:
    """Creates a logger a simple coloured stdout output.

    Verbosity can be set to debug in the config file via
    the DEBUG option, or passed the the function.

    Starts by suppressing the root logger (retaining only
    errors and warnings), then creates a new logger for datalab
    specifically.
    Also quietens the werkzeug logger to warnings and above, as
    access logs are written by the app itself in `create_app`.

    Parameters:
        log_name: The name of the logger.
        log_level: The logging level to use.

    Returns:
        The logger object.

    """
    from pydatalab.config import CONFIG

    global CONSOLE_HANDLER

    json_format = CONFIG.LOG_FORMAT == "json"

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.CRITICAL)
    root_logger.handlers = []

    context_filter = LogContextFilter()

    logger = logging.getLogger(log_name)
    logger.handlers = []
    logger.propagate = False
    if json_format:
        # One JSON object per line on stdout, for collection by e.g. Grafana Alloy
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(JSONFormatter())
    else:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(AnsiColorFormatter())
    stream_handler.addFilter(context_filter)
    logger.addHandler(stream_handler)
    CONSOLE_HANDLER = stream_handler

    # Quieten the werkzeug dev server: access lines are logged by the app
    # itself (see `create_app`), so only warnings and above are kept,
    # rendered through the same handlers as the main logger
    werkzeug_logger = logging.getLogger("werkzeug")
    werkzeug_logger.setLevel(logging.WARNING)
    werkzeug_logger.handlers = []
    werkzeug_logger.addHandler(stream_handler)

    if CONFIG.LOG_FILE is not None:
        # A single handler instance shared between both loggers, so that
        # only one object is ever responsible for rotating the file
        rotating_file_handler = logging.handlers.RotatingFileHandler(
            CONFIG.LOG_FILE, maxBytes=1000000, backupCount=100
        )
        rotating_file_handler.setFormatter(logging.Formatter(LOG_FORMAT_STRING))
        rotating_file_handler.addFilter(context_filter)
        logger.addHandler(rotating_file_handler)
        werkzeug_logger.addHandler(rotating_file_handler)

    if log_level is None:
        log_level = logging.INFO

        if CONFIG.DEBUG:
            log_level = logging.DEBUG

    logger.setLevel(log_level)
    return logger


"""The main logging object to be imported from elsewhere in the package."""
LOGGER = setup_log()


def logged_route(fn: Callable):
    """A decorator that enables logging of inputs (arguments
    and request body) and outputs (server response) when debug
    mode is enabled.

    Args:
        fn: The function to wrap.

    """

    @wraps(fn)
    def wrapped_logged_route(*args, **kwargs):
        from flask import request

        start = time.monotonic_ns()
        try:
            LOGGER.debug(
                "Calling %s with request: %s, JSON payload with keys %s",
                fn.__name__,
                request,
                request.get_json().keys() if request.get_json() else "null",
            )
        except Exception:
            LOGGER.debug(
                "Calling %s with request: %s, Unable to decode JSON payload",
                fn.__name__,
                request,
            )
        try:
            result = fn(*args, **kwargs)

            LOGGER.debug(
                "%s returned in %.3f seconds",
                fn.__name__,
                (time.monotonic_ns() - start) / 1e9,
            )
            return result
        except Exception as exc:
            LOGGER.exception(
                "%s errored in %.3f seconds with %s: %s",
                fn.__name__,
                (time.monotonic_ns() - start) / 1e9,
                exc.__class__.__name__,
                exc,
            )
            raise exc

    return wrapped_logged_route


_JSON_LINE_FIELDS = frozenset(
    {"ts", "level", "logger", "msg", "request_id", "source", "pid", "kind", "user_id", "exception"}
)


def _record_from_json(entry: dict[str, Any]) -> logging.LogRecord:
    """Reconstruct a `LogRecord` from a line written by `JSONFormatter`, so that it
    can be re-rendered in the pretty format."""
    levelno = logging.getLevelName(str(entry.get("level", "info")).upper())
    if not isinstance(levelno, int):
        levelno = logging.INFO
    try:
        created = datetime.datetime.fromisoformat(
            str(entry["ts"]).replace("Z", "+00:00")
        ).timestamp()
    except (KeyError, ValueError):
        created = time.time()
    request_id = entry.get("request_id")
    attrs: dict[str, Any] = {
        key: value
        for key, value in entry.items()
        if key not in _JSON_LINE_FIELDS and key not in _STANDARD_RECORD_ATTRS
    }
    attrs.update(
        {
            "name": entry.get("logger", ""),
            "msg": str(entry.get("msg", "")),
            "args": None,
            "levelno": levelno,
            "levelname": logging.getLevelName(levelno),
            "created": created,
            "msecs": (created - int(created)) * 1000,
            "process": entry.get("pid"),
            "source": entry.get("source"),
            "full_request_id": request_id,
            "request_id": _short_request_id(request_id),
            "user_id": entry.get("user_id"),
            "kind": entry.get("kind", "app"),
            "exc_text": entry.get("exception"),
        }
    )
    return logging.makeLogRecord(attrs)


def pretty_print_json_logs(stream: TextIO, output: TextIO) -> None:
    """Re-render JSON log lines (as written with `LOG_FORMAT="json"`) from `stream`
    in the coloured pretty format, writing them to `output`. Lines that are not
    JSON log records are passed through unchanged."""
    formatter = AnsiColorFormatter()
    for line in stream:
        stripped = line.rstrip("\n")
        try:
            entry = json.loads(stripped)
        except ValueError:
            entry = None
        if isinstance(entry, dict) and "msg" in entry:
            output.write(formatter.format(_record_from_json(entry)) + "\n")
        else:
            output.write(stripped + "\n")
        output.flush()


if __name__ == "__main__":
    # e.g., `docker logs -f datalab-api-1 2>&1 | python -m pydatalab.logger`
    try:
        pretty_print_json_logs(sys.stdin, sys.stdout)
    except (KeyboardInterrupt, BrokenPipeError):
        pass
