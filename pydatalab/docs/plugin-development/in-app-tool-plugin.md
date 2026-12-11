# Developing an in-app tool plugin

This tutorial follows the
[Hello in-app example](https://github.com/Matgenix/datalab-in-app-tool-plugin-example),
a tool that uses the frontend SDK to display the signed-in user and how many
samples they can access.

Read the shared [tool plugin development guide](tool-plugin.md) first for the
project workflow, provider contract, testing, and release checklist. This page
focuses on the in-app implementation.

## How it works

An in-app tool runs inside the datalab webapp. datalab loads the tool's compiled
frontend bundle and mounts its component below the navigation bar. The
component uses the frontend SDK. The provider's default browser policy
protects the bundle route.

```mermaid
sequenceDiagram
    participant Browser as datalab browser
    participant API as datalab API
    participant Host as ToolHost
    participant Bundle as Plugin bundle
    Browser->>API: GET /info/tools
    Browser->>API: POST /tools/hello-in-app/launch
    API-->>Browser: in_app launch accepted
    Host->>API: GET /tools/plugins/hello-in-app/frontend/tool.js
    API-->>Host: Compiled frontend bundle
    Bundle->>Host: datalabToolSdk.register(component)
    Host->>Browser: Mount component below navbar
```

The example displays one sentence: `Hello <user>. You can access <N> sample(s).`

## Walk through the example

Generate the example with the [project generation steps](tool-plugin.md#create-the-project)
and the following Copier answers.

```text
tool_name = Hello in-app
tool_id = hello-in-app
distribution_name = datalab-hello-in-app-tool
tool_ui_kind = in-app
tool_open_mode = same_tab
add_item_table_action = false
```

| File | Purpose |
|---|---|
| `pyproject.toml` | Declares the package and `pydatalab.tools` entry point |
| `src/datalab_hello_in_app_tool/provider.py` | Registers metadata and serves the *compiled frontend bundle* |
| `frontend/src/main.js` | Registers the component with `datalabToolSdk` |
| `frontend/src/ToolView.vue` | Calls the SDK and renders one sentence |
| `src/datalab_hello_in_app_tool/static/frontend/tool.js` | Compiled frontend bundle served by the datalab API |

The provider declares `InAppToolUI` in its metadata.

```python
metadata = ToolMetadata(
    name="Hello in-app",
    description="Show the signed-in user and how many samples they can access.",
    ui=InAppToolUI(),
)
```

The default provider `launch()` is sufficient for an in-app tool.

The frontend bundle registers its component with the frontend SDK.

```javascript
window.datalabToolSdk.register(ToolView);
```

### Open from an item table

Hello in-app opens from the Tools menu. To add a selected-items action to
your own tool, set `add_item_table_action = true`. Copier asks for an action
ID, label, table IDs, and selection limits.

```python
launch_actions = (
    ItemTableSelectionAction(
        id="open-selected",
        label="Open selected",
        tables=("samples",),
        min_items=1,
        max_items=10,
    ),
)
```

The generated Vue component reads the selection from the frontend SDK.

```javascript
const { actionId, itemRefcodes } = sdk.selection.current();
```

The selection contains the action ID and ordered item refcodes. Fetch the
current item data through the datalab API so its permission checks apply.

## Access and trust model

An in-app tool uses the signed-in datalab browser session through the frontend
SDK's API helpers.

```javascript
const [currentUser, sampleResponse] = await Promise.all([
  sdk.api.get("/get-current-user/"),
  sdk.api.get("/samples/"),
]);
```

The API applies the signed-in user's permissions. Deployment administrators
must review the source, dependencies, and compiled frontend bundle before
installing or updating the plugin.

Hello in-app uses the core API for data access. If your tool needs a
server-side analysis route, add it to the provider blueprint and check
permissions on each requested item.

```mermaid
flowchart LR
    UI[In-app frontend component] --> SDK[datalabToolSdk.api]
    SDK --> Cookie[Browser session cookie]
    Cookie --> API[datalab API]
    API --> Permissions[Current-user permission checks]
    Permissions --> Data[Allowed user data]
```

## Run the example

For the project generated at `../my-datalab-tool`, add this editable source
to the datalab checkout's root `plugins.toml`.

```toml
dependencies = ["datalab-hello-in-app-tool"]

[tool.uv.sources]
datalab-hello-in-app-tool = { path = "../my-datalab-tool", editable = true }
```

Build the frontend bundle and install the plugin using the shared guide.
[Developing tool plugins](tool-plugin.md#test-and-run-locally)

Sign in to datalab, click **Tools**, and choose **Hello in-app**. It opens
at `/tools/hello-in-app`. For the published example, follow the repository's
[installation guide](https://github.com/Matgenix/datalab-in-app-tool-plugin-example/blob/main/INSTALL.md).

## Common errors

| Symptom | What to check |
|---|---|
| Tool is absent | Check that the plugin is installed and the tool is enabled. Look for provider errors in the API startup log. |
| Tool page cannot load the frontend bundle | Check that the wheel contains `static/frontend/tool.js` and the user has an active datalab browser session |
| SDK version error | Check the frontend SDK version declared by the provider |
