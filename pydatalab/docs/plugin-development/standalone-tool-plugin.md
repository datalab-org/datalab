# Developing a standalone tool plugin

The generated project has a tool provider installed in the datalab API and a
standalone service on its own origin. Start the service separately.

The [standalone Hello example](https://github.com/Matgenix/datalab-standalone-tool-plugin-example)
uses Flask and Gunicorn. It exchanges the authorization code for a tool access
token, checks the user ID with one datalab API request, renders the result,
and discards the token. Its cookies last only for the handoff.

Read the shared tool plugin guide first. The same handoff applies when you
use a different service framework. [Developing tool plugins](tool-plugin.md)

## Browser authorization and service exchange

```mermaid
sequenceDiagram
    actor Browser
    participant API as datalab API
    participant Service as Standalone service

    Browser->>API: Start tool launch
    API-->>Browser: Service login URL with launch code fragment
    Browser->>Service: Clear fragment and POST launch code
    Service-->>Browser: Redirect to datalab with launch code and PKCE challenge
    Browser->>API: Clear fragment and authorize as the signed-in user
    API-->>Browser: Navigate to service callback with authorization code fragment
    Browser->>Service: Clear fragment and POST authorization code
    Service->>API: Exchange authorization code with client credentials and PKCE verifier
    API-->>Service: User ID, display name, and tool access token
    Service->>API: Get current user with tool access token
    API-->>Service: Current user
    Service-->>Browser: Render result after verifying the user ID
```

The launch code is bound to the datalab user who started the launch. datalab
checks the signed-in user and consumes the launch code before issuing the
authorization code. The service exchanges it with its client credentials
and the PKCE verifier. Both codes are single-use and share the expiry set
when the launch code was issued. The tool access token stays on the server.

The handoff is specific to datalab and uses RFC 7636 PKCE with the `S256`
challenge method. The service sends the challenge for browser authorization
and keeps the verifier for the exchange.

## Generated files

| File | Purpose |
|---|---|
| `provider.py` | Tool metadata, launch code issuance, service authentication, and authorization code exchange |
| `config.py` | URL and secret validation shared by the provider and service |
| `service.py` | Standalone Flask service that exchanges the code and renders the result |
| `templates/page.html` | One small landing, fragment bridge, result, and error template |
| `.env.example` | Variable names and deliberately unusable placeholders |
| `Dockerfile` | Optional standalone service image |

The standalone service imports `config.py` and `service.py` without a
`datalab-server` dependency. The datalab API loads `provider.py` through the
`pydatalab.tools` entry point.

## Tool provider

The provider declares service authentication for its exchange route.

```python
class HelloStandaloneToolProvider(ToolProvider):
    route_auth = ToolRouteAuth.SERVICE

    def authenticate_service_request(self) -> bool:
        # Compare the fixed client ID and configured secret in constant time.
        ...
```

`launch()` issues a launch code tied to a fixed callback URL and a five-minute
lifetime. The Hello example uses its tool ID as its client ID.

```python
client_id = TOOL_ID
launch_code = grants.issue_service_launch(
    client_id,
    settings.callback_url,
    lifetime_seconds=5 * 60,
)
return f"{settings.login_url}#datalab_launch_code={launch_code}"
```

The provider's `/exchange` route accepts an authorization code and PKCE
verifier from the authenticated service.

```python
result = exchange_authorized_service_launch_code(
    authorization_code,
    code_verifier,
    tool_id=TOOL_ID,
    client_id=TOOL_ID,
    tool_session_lifetime_seconds=5 * 60,
)
```

Keep this route restricted to the browser-authorized exchange. The client
credentials identify the service, and datalab's browser session identifies the
user.

## Standalone service

The reference app has only `/`, `/healthz`, `/datalab-login`, and
`/datalab-callback`. The two handoff GETs use the same tiny page template. Its
nonce-authorized script reads the fragment, clears the address bar before
validation, and submits the expected field to the same origin.

The login POST checks the request origin and CSRF cookie, stores the PKCE
verifier in a signed five-minute HttpOnly cookie, and redirects to the datalab
authorization page. That page submits back to datalab and opens the fixed
service callback with the authorization code in the URL fragment.

The callback POST checks the request origin and its own CSRF cookie, retrieves
the verifier, and exchanges the authorization code. It sends the tool access
token in a server-side `DATALAB-API-KEY` request to `/v0.1/get-current-user/`.
It renders the result only if the response's `immutable_id` matches the
exchange's `user_id`. Keep the token out of browser state and logs. Launch
again to refresh the result. A new launch replaces the browser's PKCE cookie.

## Installation and URLs

Follow the [Hello standalone installation guide](https://github.com/Matgenix/datalab-standalone-tool-plugin-example/blob/main/INSTALL.md)
to install the tool plugin and start the service from the same release. See
[deployment](../deployment.md#plugin-provided-standalone-services) for shared
HTTPS, proxy, and logging requirements.

| Term | Used for |
|---|---|
| Tool public URL | The browser's base URL for the standalone service. Hello accepts only a scheme, host, and optional port. A JupyterHub public URL can also include a path prefix. |
| Browser-facing datalab API URL | The base URL the browser opens for authorization. |
| Internal datalab API URL | The base URL the standalone service calls for exchange and subsequent API requests. It can be the same as the browser-facing URL. |
| datalab webapp URL | The address users open in their browser. The API uses the configured `APP_URL` to recognize the webapp's origin. |

Set both datalab API URLs before `/v0.1`, retaining any reverse-proxy prefix.

## Managing delegated tool sessions

Services that keep a browser login or user workspace must recover the immutable
datalab user ID from their existing session and pass it as `expected_user_id`.
Verify that the exchange returns the same ID before changing user state.
Keep tool access tokens in protected server-side storage and define how the
service handles expiry, logout, and account switches.

A tool access token uses the account's data permissions at the effective
`user` role. Its tool ID ties it to a tool that must remain enabled. The
token can access data beyond the launch selection whenever the account's
permissions allow it. datalab blocks tool access tokens from actions such
as editing account profiles or creating long-lived item access.

The provider chooses a `ToolSessionPolicy` when issuing the launch code.

| Policy | Effect |
|---|---|
| `REPLACE` | Issues a new session and invalidates previous sessions for that user and tool. |
| `REUSE_OR_REPLACE` | Reuses the canonical session for that user and tool when the service presents its eligible tool access token. Otherwise it replaces previous sessions. |
| `INDEPENDENT` | Issues a separate session that can coexist with other sessions. |

Renewal requires `REUSE_OR_REPLACE`, `allow_session_renewal=True` on the
launch grant, and an explicit `renew_existing_session` request from the
service. When eligible, the same tool access token gets a later expiry
within datalab's lifetime limits. The service is responsible for any user
confirmation and for retaining the token it offers for reuse.

[`datalab-jupyter`](https://github.com/Matgenix/datalab-jupyter) illustrates
session reuse and renewal for JupyterHub and passes a selection code to the user
server for an **Open in notebook** launch.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Tool is absent | Check that the plugin is installed and the tool is enabled. Look for provider errors in the API startup log. |
| Launch opens but fails | Check the tool public URL, service health, and matching provider and service versions. |
| Authorization fails | Sign into datalab as the launch user and start again for a fresh launch code. |
| Callback fails | Check the PKCE and CSRF cookies, and start again if the authorization code expired or was consumed. |
| Service returns a generic error | Check the exchange response, current-user request, and immutable user ID comparison. |
