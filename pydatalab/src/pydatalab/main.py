import datetime
import inspect
import os
import pathlib
import re
import time
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from dotenv import dotenv_values
from flask import Flask, g, redirect, request, session, url_for
from flask_compress import Compress
from flask_cors import CORS
from flask_login import current_user, logout_user
from markupsafe import escape
from werkzeug.exceptions import Forbidden
from werkzeug.middleware.proxy_fix import ProxyFix

import pydatalab.mongo
from pydatalab import __version__
from pydatalab.config import CONFIG
from pydatalab.feature_flags import (
    AI_API_KEY_ENV_VARS,
    RUNTIME_CONFIG_ENV_VARS,
    check_feature_flags,
)
from pydatalab.logger import LOGGER, request_id_var
from pydatalab.login import LOGIN_MANAGER, require_opened_as_page
from pydatalab.send_email import MAIL
from pydatalab.utils import BSONProvider

COMPRESS = Compress()


def create_app(
    config_override: dict[str, Any] | None = None, env_file: pathlib.Path | None = None
) -> Flask:
    """Create the main `Flask` app with the given config.

    Parameters:
        config_override: Config value overrides to use
            within the `Flask` app.

    Returns:
        The `Flask` app with all associated endpoints.

    """
    app = Flask(__name__, instance_relative_config=True)

    if config_override:
        CONFIG.update(config_override)

    app.config.from_prefixed_env()
    app.config.update(CONFIG.model_dump())

    # This value will still be overwritten by any dotenv values
    app.config["MAIL_DEBUG"] = app.config.get("MAIL_DEBUG") or CONFIG.TESTING

    # percolate datalab mail settings up to the `MAIL_` env vars/app config
    # for use by Flask Mail
    if CONFIG.EMAIL_AUTH_SMTP_SETTINGS is not None:
        mail_settings = CONFIG.EMAIL_AUTH_SMTP_SETTINGS.model_dump()
        for key in mail_settings:
            app.config[key] = mail_settings[key]

    # Load config values from a provided .env file into the flask app config
    # This useful for non-datalab settings like OAuth secrets
    if isinstance(env_file, bool) and not env_file:
        # If env_file is explicitly set to, do not load any .env file
        LOGGER.info("Not loading any env file")
    else:
        app.config.update(dotenv_values(dotenv_path=env_file))

    # Docker and other production environments inject these documented values
    # at runtime. Process environment values take precedence over dotenv files.
    app.config.update(
        {key: os.environ[key] for key in RUNTIME_CONFIG_ENV_VARS if key in os.environ}
    )

    # Testing config: to enable OAuth2 on dev servers without https, we need to control the
    # OAUTHLIB_INSECURE_TRANSPORT setting. If this is provided in the .env file, we also need
    # to set it as an environment variable for the underlying oauthlib library to pick it up
    if app.config.get("OAUTHLIB_INSECURE_TRANSPORT"):
        os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = app.config["OAUTHLIB_INSECURE_TRANSPORT"]

    # Set LLM API keys as env vars if present in the flask config
    for key in AI_API_KEY_ENV_VARS:
        if app.config.get(key):
            os.environ[key] = app.config[key]

    LOGGER.info("Launching datalab version %s", __version__)

    check_feature_flags(app)

    if CONFIG.BEHIND_REVERSE_PROXY:
        # Fix headers for reverse proxied app:
        # https://flask.palletsprojects.com/en/2.2.x/deploying/proxy_fix/
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)  # type: ignore

    if CONFIG.USE_X_ACCEL_REDIRECT and not CONFIG.BEHIND_REVERSE_PROXY:
        # X-Accel-Redirect hands downloads off to nginx; without a proxy in front
        # to intercept the header, clients would receive empty-bodied responses.
        LOGGER.warning(
            "USE_X_ACCEL_REDIRECT is enabled but BEHIND_REVERSE_PROXY is False: "
            "file/export downloads will return empty responses unless an nginx "
            "proxy is configured to honour the X-Accel-Redirect header."
        )

    # datalab serves two kinds of client, which need different CORS treatment:
    #
    #   - the first-party web app, which authenticates with an ambient session cookie.
    #     Cookies are attached by the browser without the caller doing anything, so
    #     this origin must be named explicitly, and is taken from `APP_URL`.
    #   - third-party apps, which authenticate with a `DATALAB-API-KEY` header. That
    #     is an explicit credential that a browser will never attach on its own, so
    #     the API can be opened to any origin provided cookies are *not* allowed.
    #
    # Only the first regime is restricted; the public API stays reachable from
    # anywhere via the fallback handler below.
    # Registered *before* `CORS()` deliberately: Flask runs `after_request` handlers
    # in reverse registration order, and flask-cors bails out if the response already
    # carries an `Access-Control-Allow-Origin`. Registering this first means it runs
    # last, i.e. only fills in the wildcard for requests flask-cors declined to match.
    @app.after_request
    def add_public_api_cors_headers(response):
        """Apply open, cookie-less CORS to any request not already handled as a
        credentialed origin, so that API-key clients can call the API from anywhere.

        Requests from any other origin that *do* carry cookies receive a wildcard
        `Access-Control-Allow-Origin`, which browsers reject for credentialed
        requests - which is the intent: the session cookie is never exposed to them.

        """
        if "Access-Control-Allow-Origin" in response.headers:
            return response

        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, DATALAB-API-KEY"
        # The response varies by origin, since the `APP_URL` origin gets a different
        # header set; without this a shared cache could serve the wrong one.
        response.headers.add("Vary", "Origin")
        return response

    def _credentialed_cors_origin() -> str | None:
        """The single origin allowed to make cookie-authenticated cross-origin
        requests, derived from the configured web app URL.

        Returns:
            The `scheme://host[:port]` origin of `APP_URL`, or `None` if it is unset
            or malformed.

        """
        if not CONFIG.APP_URL:
            return None

        parsed = urlparse(CONFIG.APP_URL)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"

        LOGGER.warning("Ignoring malformed `APP_URL` for credentialed CORS: %s", CONFIG.APP_URL)
        return None

    credentialed_origin = _credentialed_cors_origin()
    if credentialed_origin:
        CORS(
            app,
            resources={r"/*": {"origins": [credentialed_origin]}},
            supports_credentials=True,
        )
    else:
        # No `APP_URL`, so no origin is trusted with an ambient session: the API stays
        # reachable by API-key clients via the wildcard fallback above, and same-origin
        # web apps are unaffected since CORS never applies to them. `feature_flags`
        # already warns about `APP_URL` being unset, which also affects login
        # redirects, notification emails and export provenance.
        LOGGER.info(
            "`APP_URL` is not set, so no origin is permitted to make cookie-authenticated "
            "requests. Set it to the URL of the associated web app if that app is served "
            "from a different origin than this API."
        )

    # CORS only controls which origins may *read* responses: it does not stop a browser
    # from *sending* a "simple" cross-site request (e.g., a `multipart/form-data` form
    # POST) with the ambient session cookie attached. Two further layers stop other
    # sites from forging state-changing requests as a logged-in user (CSRF):
    #
    #   1. `SameSite=Lax` on the session cookie, so browsers do not attach it to
    #      cross-site subrequests. The web app at `APP_URL` is normally same-site with
    #      the API (e.g., `app.example.org` and `api.example.org`), so is unaffected.
    #      Deployments serving the app and API from different sites must set
    #      `SESSION_COOKIE_SAMESITE="None"` (which also requires HTTPS), and rely on (2).
    #   2. An `Origin` check on unsafe methods for cookie-authenticated requests,
    #      which holds regardless of cookie policy or browser.
    if app.config.get("SESSION_COOKIE_SAMESITE") is None:
        app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    # Override the default provider with a version that can handle ObjectIDs and returns isofromat dates
    app.json = BSONProvider(app)

    # Lifetime of sessions for users who opt in to "remember me" at login (see `wrapped_login_user`);
    # other sessions end when the browser is closed
    app.permanent_session_lifetime = datetime.timedelta(hours=CONFIG.SESSION_LIFETIME)

    # Must use the full path so that this object can be mocked for testing
    flask_mongo = pydatalab.mongo.flask_mongo
    flask_mongo.init_app(app, connectTimeoutMS=100, serverSelectionTimeoutMS=100)

    for extension in (LOGIN_MANAGER, MAIL, COMPRESS):
        extension.init_app(app)

    pydatalab.mongo.create_default_indices()
    pydatalab.mongo.run_startup_migrations()

    if CONFIG.FILE_DIRECTORY is not None:
        pathlib.Path(CONFIG.FILE_DIRECTORY).mkdir(parents=False, exist_ok=True)

    @app.before_request
    def assign_request_id():
        """Tag the current context with an ID for log correlation, reusing a valid
        `X-Request-ID` header set by a reverse proxy (e.g., nginx's `$request_id`)."""
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request_id_var.set(incoming if VALID_REQUEST_ID_RE.fullmatch(incoming) else uuid4().hex)
        g.start_time = time.perf_counter()

    @app.before_request
    def limit_request_body_size():
        """Only allow request bodies up to `MAX_CONTENT_LENGTH` on views that handle
        file uploads; everything else (e.g., JSON, which is read fully into memory)
        is limited to the much smaller `MAX_JSON_CONTENT_LENGTH`.

        """
        view_func = app.view_functions.get(request.endpoint) if request.endpoint else None
        if not getattr(view_func, "_allow_large_request_body", False):
            request.max_content_length = min(
                CONFIG.MAX_JSON_CONTENT_LENGTH, app.config["MAX_CONTENT_LENGTH"]
            )

    @app.after_request
    def log_request(response):
        """Write a single access log line per request handled (except successful
        healthchecks), and echo the request ID back in the `X-Request-ID` header."""
        request_id = request_id_var.get()
        if request_id:
            response.headers[REQUEST_ID_HEADER] = request_id

        if (
            request.blueprint is not None
            and request.blueprint.rsplit("/", 1)[-1] == "healthcheck"
            and response.status_code < 400
        ):
            return response

        duration_ms = 1000 * (time.perf_counter() - g.start_time)

        # Attribute the line to the route that handled the request, rather than to this hook
        source = None
        view_func = app.view_functions.get(request.endpoint) if request.endpoint else None
        if view_func is not None:
            view_func = inspect.unwrap(view_func)
            code = getattr(view_func, "__code__", None)
            if code is not None:
                source = f"{view_func.__module__}:{view_func.__name__}:{code.co_firstlineno}"

        LOGGER.info(
            '"%s %s" %s in %.1fms',
            request.method,
            request.path,
            response.status_code,
            duration_ms,
            extra={
                "source_override": source,
                "kind": "access",
                "method": request.method,
                "path": request.path,
                "route": _route_name(request.endpoint),
                "status": response.status_code,
                "duration_ms": round(duration_ms, 3),
                "bytes": None if response.is_streamed else response.calculate_content_length(),
                "client_ip": _client_ip(),
            },
        )
        return response

    @app.teardown_request
    def clear_request_id(_exc):
        """Stop the request ID leaking onto lines logged after the request, by the same thread."""
        request_id_var.set(None)

    # Registered after `assign_request_id` so that rejected requests are still logged
    @app.before_request
    def reject_cross_origin_state_changes():
        """Reject state-changing requests sent by a browser from an origin other than
        the API itself or the web app at `APP_URL`.

        Requests authenticated with a `DATALAB-API-KEY` header are exempt: browsers
        never attach that header on their own, so it cannot be forged cross-site.
        Requests with neither an `Origin` nor a `Sec-Fetch-Site` header did not come
        from a modern browser, and so cannot carry a forged session either.

        """
        if request.method in ("GET", "HEAD", "OPTIONS", "TRACE"):
            return None

        if request.headers.get("DATALAB-API-KEY"):
            return None

        origin = request.headers.get("Origin")
        if origin is not None:
            # Compare only the host for the API's own origin, as `request.scheme` may be
            # `http` behind a TLS-terminating proxy if `BEHIND_REVERSE_PROXY` is unset
            if origin == credentialed_origin or urlparse(origin).netloc == request.host:
                return None
            LOGGER.warning(
                "Rejected cross-origin %s %s from origin %r", request.method, request.path, origin
            )
            raise Forbidden("Cross-origin request rejected.")

        # Without an `Origin` header, fall back to the browser's fetch metadata, if any
        if request.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
            LOGGER.warning(
                "Rejected cross-site %s %s without an Origin header", request.method, request.path
            )
            raise Forbidden("Cross-site request rejected.")

        return None

    # Register any custom item models declared in the config so that they are
    # served via the generic item endpoints and appear in `/info/types`.
    from pydatalab.models import load_custom_item_models

    load_custom_item_models(CONFIG.CUSTOM_ITEM_MODELS)

    register_endpoints(app)

    from pydatalab.models import warn_for_unknown_item_types

    warn_for_unknown_item_types()
    LOGGER.info("App created.")

    @app.route(f"{CONFIG.ROOT_PATH}logout")
    def logout():
        """Logs out the local user from the current session."""
        require_opened_as_page("The logout link must be opened directly in the browser.")
        logout_user()
        # Don't leave a long-lived session cookie behind after a "remember me" session
        session.permanent = False
        return redirect(request.environ.get("HTTP_REFERER", "/"))

    @app.route(CONFIG.ROOT_PATH)
    def index():
        """Landing page endpoint that renders a rudimentary welcome page based on the currently
        authenticated user.

        Warning:
            Does not use a Jinja template, so care must be taken in validating
            the embedded inputs.

        """
        from pydatalab.routes import OAUTH_PROXIES

        connected = True
        try:
            pydatalab.mongo.check_mongo_connection()
        except RuntimeError:
            connected = False

        if connected:
            database_string = (
                '<p style="color: DarkSeaGreen">✅ Connected to underlying database</p>'
            )
        else:
            database_string = (
                '<p style="color: FireBrick">❎ Unable to connect to underlying database</p>'
            )

        # Human-readable labels for providers whose blueprint name doesn't title-case
        # nicely; anything not listed falls back to `key.title()`.
        provider_labels = {"orcid": "ORCID", "github": "GitHub"}

        def provider_label(identity_type) -> str:
            key = getattr(identity_type, "value", identity_type)
            return provider_labels.get(key, key.title())

        app_link_string = ""
        if CONFIG.APP_URL:
            app_link_string = f'<p><a href="{CONFIG.APP_URL}">Go to the web app</a></p>'

        links = []
        identities_string = ""

        if connected:
            if current_user.is_authenticated:
                welcome_string = f"<h2>Hello, {escape(current_user.display_name)}!</h2>"

                # List the already-connected identities by provider.
                identities = "".join(
                    f"<li>{provider_label(identity.identity_type)}: {escape(identity.name)}</li>"
                    for identity in current_user.identities
                )
                identities_string = f"<h3>Connected identities:</h3><ul>{identities}</ul>"

                # Offer a connect link for each provider not yet linked.
                for identity_type in OAUTH_PROXIES:
                    if identity_type not in current_user.identity_types:
                        key = getattr(identity_type, "value", identity_type)
                        links.append(
                            f"<a href={url_for(f'{key}.login')}>Connect {provider_label(identity_type)}</a>"
                        )
                links.append(f"<a href={url_for('logout')}>Log out</a>")
            else:
                welcome_string = (
                    "<h2>Welcome!</h2><h4>Please connect an OAuth account to continue:</h4>"
                )
                for identity_type in OAUTH_PROXIES:
                    key = getattr(identity_type, "value", identity_type)
                    links.append(
                        f"<a href={url_for(f'{key}.login')}>Login via {provider_label(identity_type)}</a>"
                    )
        else:
            welcome_string = ""

        links_string = "<ul>" + "".join(f"<li>{link}</li>" for link in links) + "</ul>"

        html = f"""
            <h2><p style="color: CornflowerBlue">Welcome to pydatalab</p></h2>
<p>{welcome_string}</p>
{app_link_string}
{identities_string}
{links_string}
<h3>API status:</h3>
<h4>{database_string}</h4>
"""
        # The page only needs its inline styles
        headers = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"}
        return html, headers

    return app


REQUEST_ID_HEADER = "X-Request-ID"
"""Header used to receive a request ID from a reverse proxy, and to return it to the client."""

VALID_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._-]{8,64}")
"""Incoming request IDs are only reused if they match this pattern; otherwise a new one is generated."""


def _route_name(endpoint: str | None) -> str | None:
    """Return the Flask endpoint without the API version prefix under which the
    blueprint was registered (e.g., `v0.1/items.get_item_by_id` -> `items.get_item_by_id`),
    so that the same route has the same name whichever prefix was used."""
    if endpoint is None:
        return None
    return endpoint.rsplit("/", 1)[-1]


def _client_ip() -> str | None:
    """Return the client IP as seen by the closest proxy: the last entry of
    `X-Forwarded-For` if present (as appended by a single nginx hop), otherwise
    the address of the direct peer."""
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for.strip():
        return forwarded_for.split(",")[-1].strip() or request.remote_addr
    return request.remote_addr


def register_endpoints(app: Flask):
    """Loops through the implemented endpoints, blueprints and error handlers adds them to the app."""
    from pydatalab.errors import ERROR_HANDLERS
    from pydatalab.routes import BLUEPRINTS, OAUTH, __api_version__

    major, minor, patch = __api_version__.split(".")
    versions = ["", f"v{major}", f"v{major}.{minor}", f"v{major}.{minor}.{patch}"]

    for bp in BLUEPRINTS:
        for ver in versions:
            app.register_blueprint(
                bp, url_prefix=f"{CONFIG.ROOT_PATH}{ver}", name=f"{ver}/{bp.name}"
            )

    if CONFIG.ROOT_PATH != "/":
        # Also serve the healthcheck endpoints at the bare root, so that e.g. container
        # healthchecks work without needing to know the configured `ROOT_PATH`
        from pydatalab.routes.v0_1.healthcheck import HEALTHCHECK

        app.register_blueprint(HEALTHCHECK, url_prefix="/", name=f"root/{HEALTHCHECK.name}")

    for bp in OAUTH:  # type: ignore
        app.register_blueprint(OAUTH[bp], url_prefix=f"{CONFIG.ROOT_PATH}login")  # type: ignore

    for exception_type, handler in ERROR_HANDLERS:
        app.register_error_handler(exception_type, handler)
