from io import BytesIO
from types import SimpleNamespace

import pytest
from flask import Blueprint, Flask, current_app, request
from flask_login import LoginManager, UserMixin

from pydatalab.config import CONFIG
from pydatalab.login import AuthMethod
from pydatalab.models.people import AccountStatus
from pydatalab.models.utils import UserRole
from pydatalab.routes.v0_1 import tools as tool_routes
from pydatalab.tools import (
    ItemTableSelectionAction,
    StandaloneToolUI,
    ToolMetadata,
    ToolProvider,
    ToolRouteAuth,
)
from pydatalab.tools import registry as registry_module
from pydatalab.tools.registry import (
    TOOL_REGISTRY_EXTENSION,
    ToolRegistry,
    create_tool_registry,
    register_tool_blueprints,
)


@pytest.fixture(scope="module", autouse=True)
def insert_demo_users():
    """Keep these registry unit tests independent of the server's MongoDB fixtures."""


TEST_METADATA = ToolMetadata(
    name="Route test tool",
    description="A provider used to test tool route registration.",
    ui=StandaloneToolUI(),
)


def route_blueprint(name: str, *, nested: bool = False) -> Blueprint:
    parent = Blueprint(name, __name__)
    routes = Blueprint("nested", __name__) if nested else parent

    @routes.get("/route")
    def route():
        current_app.extensions["route_calls"][name] += 1
        return {"status": "ok"}

    if nested:
        parent.register_blueprint(routes)
    return parent


class NestedBrowserTool(ToolProvider):
    id = "nested-browser"
    metadata = TEST_METADATA
    blueprint = route_blueprint("nested-browser", nested=True)


class NestedServiceTool(ToolProvider):
    id = "nested-service"
    metadata = TEST_METADATA
    blueprint = route_blueprint("nested-service", nested=True)
    route_auth = ToolRouteAuth.SERVICE

    def is_available(self, context):
        raise AssertionError("Service routes must not evaluate browser availability")

    def authenticate_service_request(self) -> bool:
        return request.headers.get("X-Tool-Credential") == "valid"


class UnavailableBrowserTool(ToolProvider):
    id = "unavailable-browser"
    metadata = TEST_METADATA
    blueprint = route_blueprint("unavailable-browser")

    def is_available(self, context):
        return False


class AvailableBrowserTool(ToolProvider):
    id = "available-browser"
    metadata = TEST_METADATA
    blueprint = route_blueprint("available-browser")

    def is_available(self, context):
        assert context.user_id == "browser-route-user-id"
        assert context.group_ids == ("browser-route-group-id",)
        return True


class RaisingBrowserTool(ToolProvider):
    id = "raising-browser"
    metadata = TEST_METADATA
    blueprint = route_blueprint("raising-browser")

    def is_available(self, context):
        raise RuntimeError("availability failed")


class LaunchTestTool(ToolProvider):
    id = "launch-test"
    metadata = ToolMetadata(
        name="Launch test",
        description="A provider for request limit tests.",
        ui=StandaloneToolUI(),
        launch_actions=(
            ItemTableSelectionAction(id="select-items", label="Select items", tables=("samples",)),
        ),
    )

    def launch(self, context, grants):
        return "https://tool.example.test/"


class BrowserRouteTestUser(UserMixin):
    id = "browser-route-user"
    account_status = AccountStatus.ACTIVE
    auth_method = AuthMethod.BROWSER_SESSION
    display_name = "Browser Route User"
    role = UserRole.USER
    person = type("Person", (), {"immutable_id": "browser-route-user-id"})()
    groups = (type("Group", (), {"immutable_id": "browser-route-group-id"})(),)


@pytest.fixture
def tool_app(monkeypatch) -> Flask:
    monkeypatch.setattr(CONFIG, "ROOT_PATH", "/")
    monkeypatch.setattr(CONFIG.TOOLS, "DISABLED", set())

    app = Flask(__name__)
    app.secret_key = "tool-registry-test-secret"  # noqa: S105
    app.extensions["route_calls"] = {
        "nested-browser": 0,
        "nested-service": 0,
        "unavailable-browser": 0,
        "available-browser": 0,
        "raising-browser": 0,
    }
    login_manager = LoginManager(app)
    browser_user = BrowserRouteTestUser()

    @login_manager.user_loader
    def load_user(user_id: str):
        return browser_user if user_id == browser_user.id else None

    registry = ToolRegistry()
    for provider in (
        NestedBrowserTool(),
        NestedServiceTool(),
        UnavailableBrowserTool(),
        AvailableBrowserTool(),
        RaisingBrowserTool(),
    ):
        registry.register(provider)
    register_tool_blueprints(app, registry)
    return app


def authenticated_client(app: Flask):
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = BrowserRouteTestUser.id
    return client


def test_discovery_honours_configured_tool_order(monkeypatch):
    entry_points = [
        SimpleNamespace(name="available-browser", load=lambda: AvailableBrowserTool),
        SimpleNamespace(name="nested-browser", load=lambda: NestedBrowserTool),
    ]
    monkeypatch.setattr(registry_module, "entry_points", lambda **_kwargs: entry_points)
    monkeypatch.setattr(CONFIG.TOOLS, "ORDER", ["nested-browser"])

    registry = create_tool_registry()

    assert [provider.id for provider in registry.providers] == [
        "nested-browser",
        "available-browser",
    ]


@pytest.mark.parametrize("api_prefix", ("", "/v0.1.0"))
def test_nested_routes_apply_browser_and_service_authentication(tool_app, api_prefix):
    client = tool_app.test_client()

    browser_response = client.get(f"{api_prefix}/tools/plugins/nested-browser/route")
    missing_service_credential = client.get(f"{api_prefix}/tools/plugins/nested-service/route")
    valid_service_credential = client.get(
        f"{api_prefix}/tools/plugins/nested-service/route",
        headers={"X-Tool-Credential": "valid"},
    )

    assert browser_response.status_code == 401
    assert browser_response.json["message"] == "Authentication required"
    assert missing_service_credential.status_code == 401
    assert missing_service_credential.json["message"] == "Invalid service credentials"
    assert valid_service_credential.status_code == 200
    assert valid_service_credential.json == {"status": "ok"}


def test_partially_registered_provider_routes_fail_closed(monkeypatch):
    monkeypatch.setattr(CONFIG, "ROOT_PATH", "/")
    monkeypatch.setattr(CONFIG.TOOLS, "DISABLED", set())

    blueprint = Blueprint("partially_registered", __name__)

    @blueprint.get("/route")
    def partial_route():
        return {"status": "ok"}

    @blueprint.record
    def fail_registration(_state):
        raise RuntimeError("registration failed")

    class PartiallyRegisteredTool(ToolProvider):
        id = "partially-registered"
        metadata = TEST_METADATA

    PartiallyRegisteredTool.blueprint = blueprint

    app = Flask(__name__)
    registry = ToolRegistry()
    registry.register(PartiallyRegisteredTool())
    register_tool_blueprints(app, registry)

    route = "/tools/plugins/partially-registered/route"
    assert route in {rule.rule for rule in app.url_map.iter_rules()}
    assert app.test_client().get(route).status_code == 404


def test_unavailable_browser_route_requires_login_then_fails_closed(tool_app):
    route = "/tools/plugins/unavailable-browser/route"

    assert tool_app.test_client().get(route).status_code == 401
    response = authenticated_client(tool_app).get(route)

    assert response.status_code == 404
    assert response.json == {"status": "error", "message": "Tool not available"}
    assert tool_app.extensions["route_calls"]["unavailable-browser"] == 0


def test_browser_route_options_remains_exempt(tool_app):
    response = tool_app.test_client().options("/tools/plugins/unavailable-browser/route")

    assert response.status_code == 200
    assert tool_app.extensions["route_calls"]["unavailable-browser"] == 0


def test_available_browser_route_receives_current_user_context(tool_app):
    response = authenticated_client(tool_app).get("/tools/plugins/available-browser/route")

    assert response.status_code == 200
    assert response.json == {"status": "ok"}
    assert tool_app.extensions["route_calls"]["available-browser"] == 1


def test_raising_availability_callback_fails_closed(tool_app):
    response = authenticated_client(tool_app).get("/tools/plugins/raising-browser/route")

    assert response.status_code == 404
    assert tool_app.extensions["route_calls"]["raising-browser"] == 0


@pytest.fixture
def tool_protocol_app(tool_app):
    registry = ToolRegistry()
    registry.register(LaunchTestTool())
    tool_app.extensions[TOOL_REGISTRY_EXTENSION] = registry
    tool_app.register_blueprint(tool_routes.TOOLS)
    return tool_app


@pytest.mark.parametrize(
    ("route", "content_type", "limit", "auth_method"),
    (
        ("launch", "application/json", 64 * 1024, AuthMethod.BROWSER_SESSION),
        (
            "service-launch/authorize",
            "application/x-www-form-urlencoded",
            4 * 1024,
            AuthMethod.BROWSER_SESSION,
        ),
        ("selection/exchange", "application/json", 4 * 1024, AuthMethod.TOOL_ACCESS_TOKEN),
    ),
)
@pytest.mark.parametrize("streamed", (False, True))
def test_tool_routes_reject_oversized_bodies(
    tool_protocol_app, monkeypatch, route, content_type, limit, auth_method, streamed
):
    monkeypatch.setattr(BrowserRouteTestUser, "auth_method", auth_method)
    body = b"x" * (limit + 1)
    environ = (
        {
            "HTTP_TRANSFER_ENCODING": "chunked",
            "wsgi.input_terminated": True,
            "wsgi.input": BytesIO(body),
        }
        if streamed
        else {}
    )
    response = authenticated_client(tool_protocol_app).post(
        f"/tools/launch-test/{route}",
        data=body if not streamed else None,
        content_type=content_type,
        headers={"Origin": "http://localhost"},
        environ_overrides=environ,
    )

    assert response.status_code == 413
    if route == "service-launch/authorize":
        assert response.headers["Cache-Control"] == "no-store"
        assert "form-action 'self'" in response.headers["Content-Security-Policy"]
    else:
        assert response.json["message"] == "Tool request body is too large."


def test_launch_accepts_empty_body_and_a_full_selection(tool_protocol_app):
    client = authenticated_client(tool_protocol_app)
    url = "/tools/launch-test/launch"
    headers = {"Origin": "http://localhost"}

    assert client.post(url, headers=headers).status_code == 200
    response = client.post(
        url,
        headers=headers,
        json={"action": "select-items", "items": [f"abcdefghij:{i:029d}" for i in range(100)]},
    )
    assert response.status_code == 200


def test_tool_limit_preserves_a_stricter_server_limit(tool_protocol_app):
    tool_protocol_app.config["MAX_CONTENT_LENGTH"] = 1024
    client = authenticated_client(tool_protocol_app)

    response = client.post(
        "/tools/launch-test/launch",
        json={"items": ["x" * 1024]},
        headers={"Origin": "http://localhost"},
    )

    assert response.status_code == 413
    assert tool_protocol_app.config["MAX_CONTENT_LENGTH"] == 1024


def test_selection_exchange_rejects_non_object_json(tool_protocol_app, monkeypatch):
    monkeypatch.setattr(BrowserRouteTestUser, "auth_method", AuthMethod.TOOL_ACCESS_TOKEN)

    response = authenticated_client(tool_protocol_app).post(
        "/tools/launch-test/selection/exchange", json=["selection-code"]
    )

    assert response.status_code == 400
    assert response.json["message"] == "A selection code is required"
