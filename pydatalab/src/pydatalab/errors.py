from collections.abc import Callable, Iterable
from typing import Any

from flask import Response, jsonify
from pydantic import ValidationError
from werkzeug.exceptions import Forbidden, HTTPException, RequestEntityTooLarge

from pydatalab.logger import LOGGER


class UserRegistrationForbidden(Forbidden):
    """Raised when a user tries to register via OAuth without the appropriate
    properties/credentials, e.g., public membership of a GitHub organization
    that is on the allow list.
    """

    description: str = """<html><head></head>
    <body>
    <h1>403 Forbidden</h1>

<h2>Unable to create account</h2>

<p>No user data will be stored as a result of this interaction, but you may wish to clear your cookies for this site.</p>

<p>
The OAuth identity used for registration is not on the allow list,
or this login method cannot be used to register new accounts on this instance.
If you already have an account, please log in with a method you have previously
connected to it, then connect this identity from your account settings.
If you believe this to be an error, please first verify with the deployment manager
that you are allowed to make an account.
</p>

<p>If this was not an error, you may wish to revoke any permissions given to the datalab OAuth application.</p>
</body>
</html>
"""


def handle_http_exception(exc: HTTPException) -> tuple[Response, int]:
    """Return a specific error message and status code if the exception stores them."""
    response = {
        "title": exc.__class__.__name__,
        "message": exc.description,
        "status": "error",
    }
    status_code = exc.code if exc.code else 400

    return jsonify(response), status_code


def render_unauthorised_user_template(exc: UserRegistrationForbidden) -> tuple[Response, int]:
    """Return a rich HTML page on user account creation failure."""
    return Response(response=exc.description), exc.code


def handle_large_file_exception(exc: RequestEntityTooLarge) -> tuple[Response, int]:
    """Return a JSON response with a specific error message about the request/file size."""
    from flask import current_app, request

    limit = request.max_content_length or 0
    view_func = current_app.view_functions.get(request.endpoint) if request.endpoint else None
    if getattr(view_func, "_allow_large_request_body", False):
        message = f"""Uploaded file is too large.
The maximum file size is {limit / 1024**3:.2f} GB.
Contact your datalab administrator if you need to upload larger files."""
    else:
        message = f"""Request body is too large.
The maximum request size for this endpoint is {limit / 1024**2:.2f} MiB."""

    response = {
        "title": exc.__class__.__name__,
        "status": "error",
        "message": message,
    }
    return jsonify(response), 413


def handle_pydantic_validation_error(exc: ValidationError) -> tuple[Response, int]:
    """Handle pydantic validation errors separately from other exceptions.
    These always come from malformed data, so should not necessarily trigger the
    Flask debugger.
    """
    LOGGER.critical("Pydantic validation error: %s", exc, exc_info=True)
    response = {
        "title": exc.__class__.__name__,
        "message": str(exc.args[:]) if exc.args else "",
        "status": "error",
    }
    return jsonify(response), 500


def handle_generic_exception(exc: Exception) -> tuple[Response, int]:
    """Return a specific error message and status code if the exception stores them."""

    LOGGER.exception("An unhandled exception occurred: %s", exc)

    response = {
        "title": "Internal Server Error",
        "message": exc.__class__.__name__ + " " + str(exc.args) if exc.args else "",
        "status": "error",
    }
    return jsonify(response), 500


ERROR_HANDLERS: Iterable[tuple[Any, Callable[[Any], tuple[Response, int]]]] = [
    (UserRegistrationForbidden, render_unauthorised_user_template),
    (RequestEntityTooLarge, handle_large_file_exception),
    (HTTPException, handle_http_exception),
    (Exception, handle_generic_exception),
]
