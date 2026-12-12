# Developing tool plugins

A tool plugin is a trusted Python package that exposes a tool provider to
datalab. The provider makes a tool available in the Tools catalog. Follow this
guide for both supported UI types, then use the
[in-app](in-app-tool-plugin.md) or [standalone](standalone-tool-plugin.md)
tutorial for a complete minimal implementation.

For other audiences, see [Using tools](../tools.md) or
[Installing and maintaining plugins](../plugins.md#installing-and-maintaining-plugins).

## Key terms

| Term | Meaning |
|---|---|
| Tool | The capability a user opens from the Tools menu or an item table. |
| Tool plugin | The Python package installed in the datalab API. |
| Tool provider | The `ToolProvider` subclass loaded through the `pydatalab.tools` entry point group. |
| Tool ID | The provider's stable ID used in entry points, configuration, URLs, and delegated sessions. |
| Client ID | The identifier paired with a client secret to authenticate a standalone service. A plugin can use the tool ID as its client ID or configure a separate one. |
| Launch code | A short-lived, single-use code issued when a standalone tool starts its handoff. The server-side record is a launch grant. |
| Authorization code | A short-lived, single-use code issued after browser authorization. The standalone service submits it with its PKCE verifier to obtain a tool access token. |
| Selection code | An optional short-lived, single-use handoff for selected items. Redeeming it requires an active tool access token for the same user and tool. |
| Delegated tool session | Temporary datalab API access issued for a user and tool. Its bearer credential is a tool access token. |
| Tool context | An immutable snapshot of the user's ID, display name, role, and group IDs passed to the provider or returned by an exchange. |

## Choose the UI type

| | In-app | Standalone |
|---|---|---|
| UI location | Inside the datalab webapp, below its navigation | A separate page |
| Data access | Frontend SDK and the browser session | Tool access token |
| Best for | Focused interfaces that should feel native to datalab | Complete applications and working environments |
| Additional deployment | None beyond the plugin package | Required when `launch()` targets a separate service |

Choose in-app unless the tool needs to own its full page, runtime, or service.
Both types execute trusted Python in the datalab API process. In-app tools also
execute their reviewed JavaScript bundle in the signed-in datalab page.

## Create the project

Generate a repository from the Copier template rather than forking it:

```shell
uvx copier copy --trust \
  https://github.com/Matgenix/datalab-tool-plugin-template \
  ../my-datalab-tool
cd ../my-datalab-tool
```

Copier asks for the display name, tool ID, Python distribution name, UI type,
browser open mode, and optional selected-items action. Keep the tool ID stable
after release.

Install the generated development environment and run its initial checks:

```shell
uv sync --locked --all-extras --dev
uv run pytest
uv run pre-commit run --all-files
```

For an in-app tool, build the generated frontend after each frontend change:

```shell
cd frontend
corepack yarn install --frozen-lockfile
corepack yarn build
cd ..
```

Commit both `frontend/yarn.lock` and the generated
`src/<package>/static/frontend/tool.js`; they are reviewed and shipped as part
of the trusted plugin.

The generated project keeps its answers in `.copier-answers.yml`. To incorporate
a later template release, run `uvx copier update`, review and resolve the diff,
rebuild the frontend if present, and rerun all checks.

## Implement the provider

The Python distribution exposes a zero-argument `ToolProvider` subclass through
an entry point:

```toml
[project.entry-points."pydatalab.tools"]
example-tool = "example_tool.provider:ExampleToolProvider"
```

The entry-point name must equal the provider's lowercase, hyphenated `id` class
attribute. The provider declares immutable `ToolMetadata` and can define:

- `launch(context, grants)`: return `None` for an in-app tool, or the HTTP(S)
  launch URL for a standalone tool;
- `is_available(context)`: decide whether the current user can see and launch
  the tool and access its browser-authenticated provider routes; and
- `blueprint`: expose provider-owned Flask routes.

datalab discovers providers once when the API starts. A provider that fails to
load is logged and skipped; duplicate IDs are rejected. Restart the API after
installing, removing, or changing a plugin package.

Keep `is_available()` small and reliable. datalab evaluates it for catalog
visibility, launch permission, and browser-authenticated provider requests
other than `OPTIONS`.
An exception makes that tool unavailable for the request. Service-authenticated
routes and tool access token requests use their own authentication checks.

### Provider routes and data permissions

Add routes only through the provider blueprint. datalab mounts it below
`/tools/plugins/<tool-id>/` for each supported API alias and applies the route's
declared authentication policy:

- The default browser policy requires an active browser session and verifies
  provider availability. It checks the origin on methods other than `GET`,
  `HEAD`, and `OPTIONS`. `OPTIONS` can pass through for CORS preflight.
- `ToolRouteAuth.SERVICE` is for machine-to-machine calls. Implement
  `authenticate_service_request()` to verify the standalone service's
  credentials. The handlers still enforce the permissions needed for their
  operations.

To identify the browser user through a datalab launch, use
`issue_service_launch()`, the browser authorization route, PKCE `S256`, and
`exchange_authorized_service_launch_code()`. Reserve
`exchange_service_launch_code()` for confidential service calls without a
browser handoff.

Route authentication controls who can call a provider route. The provider
still applies object-level permissions to its database queries. Use the
normal datalab API or permission-aware server services to load data.

Direct Flask app registration and changes to core blueprints are unsupported.
The canonical endpoints are `GET /v0.1/info/tools`,
`POST /v0.1/tools/<tool-id>/launch`, and provider routes below
`/v0.1/tools/plugins/<tool-id>/...`.

The core launch route accepts request bodies up to 64 KiB. Browser
authorization and selection code redemption accept up to 4 KiB each. The
lower of the route's limit and the server-wide limit applies. Larger bodies
return HTTP 413.

## Add a selected-items action

Either UI type can contribute an action to item tables:

```python
metadata = ToolMetadata(
    name="Example comparison",
    description="Compare selected items.",
    ui=InAppToolUI(),
    launch_actions=(
        ItemTableSelectionAction(
            id="compare-selected",
            label="Compare selected",
            tables=("samples", "inventory", "collection-items"),
            min_items=2,
            max_items=20,
        ),
    ),
)
```

Supported table IDs are `samples`, `inventory`, `equipment`, and
`collection-items`. Limits must satisfy
`1 <= min_items <= max_items <= 100`.

datalab passes the action ID and an ordered, deduplicated list of immutable
item refcodes. Treat the refcodes as untrusted input and reload each item
through a permission-aware interface.

An in-app tool reads the action and refcodes from the frontend SDK.

```javascript
const { actionId, itemRefcodes } = sdk.selection.current();
```

A standalone provider receives the action and refcodes in
`ToolLaunchExchange.selection`. It can pass them to its service directly or
issue a selection code for later redemption. A launch from the Tools menu has
no selection. [Item comparison](https://github.com/Matgenix/datalab-item-comparison-tool)
demonstrates in-app selection. [`datalab-jupyter`](https://github.com/Matgenix/datalab-jupyter)
demonstrates a standalone **Open in notebook** action.

## Complete the UI-specific implementation

The in-app provider serves one compiled frontend bundle at the frontend entry
point (`InAppToolUI.entrypoint`). The bundle calls
`window.datalabToolSdk.register(ToolView)` synchronously to register its component.
Use the versioned frontend SDK for authenticated API calls, navigation, host
components, dialogs, and selection. Private webapp stores and source paths
are internal to datalab. Continue with the
[in-app tutorial](in-app-tool-plugin.md).

The generated standalone variant contains a tool provider in the datalab API
and a separately started standalone service. If you replace Flask or Gunicorn,
follow the [standalone tutorial](standalone-tool-plugin.md) for browser
authorization, PKCE, client authentication, user ID checks, and server-side
token handling.

Trusted provider code sets the delegated tool session policy on the launch
grant. The default replaces other sessions for the same user and tool. See
[Managing delegated tool sessions](standalone-tool-plugin.md#managing-delegated-tool-sessions)
for reuse, independent sessions, and renewal.

## Test and run locally

Keep provider tests independent of a running datalab instance where possible.
At minimum, test metadata and UI kind, entry-point/provider construction,
availability decisions, launch behavior, selection constraints, and every
provider route's authentication and permission behavior. In-app projects should
also build the frontend in CI.

To exercise the tool in datalab, add the generated distribution as an editable
path in the datalab checkout's root `plugins.toml`, following the generated
`INSTALL.md`, then run:

```shell
cd pydatalab
uv run invoke dev.install
```

Restart the native API, or rebuild the development Compose stack with
`docker compose --profile dev up --build`. Sign in as a normal user, open
the tool from **Tools**, and test each selected-items action at its minimum
and maximum selection sizes.

## Package and distribute

Before publishing a release:

1. Write user instructions for the tool's normal workflow and a plugin-specific
   deployment guide containing the exact distribution name, extras, settings,
   and any companion services.
2. Run the Python tests, frontend build if present, and pre-commit checks.
3. Run `uv build` and inspect the wheel to ensure expected package data is
   present. For standalone projects, also build and health-check the independent
   service image from the same revision.
4. Tag a semantic version and publish an immutable release artifact. State the
   compatible datalab versions and preserve upgrade notes in the changelog.

For a separately hosted standalone application, version its service artifact
alongside the provider and document health checks, storage and retention,
resource limits, credentials, and any privileged host resources. Administrators
must opt into that service explicitly; installing the provider never starts it.
The production boundary is defined in
[Plugin-provided standalone services](../deployment.md#plugin-provided-standalone-services).

Never place secrets, launch codes, tool access tokens, or user data in examples,
logs, release artifacts, or committed configuration.
