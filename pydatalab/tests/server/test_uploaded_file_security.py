# This file was edited with the assistance of an AI model and requires human review from the contributor.
"""Tests that a file uploaded by one user cannot act as another user who opens it.

Background
----------
Uploaded files are served inline by `GET /files/<file_id>/<filename>`, from the same
origin as the rest of the API. Without any protection, a script in an uploaded file
runs with the session of whoever opens it. The browser attaches their cookie to the
script's requests and, as these are same-origin, neither CORS nor the cookie settings
get in the way. The attack (GHSA-c349-vj7h-rcj5) is then:

1. The attacker uploads a file containing a script to an item shared with the viewer.
2. The viewer, who is logged in, opens the file.
3. The script calls `POST /api-keys` as the viewer, creating an API key that does not
   expire. If the viewer is an admin, it can also use `PATCH /roles/<id>` to make the
   attacker an admin.

The file route defends against this with two response headers:

- `Content-Security-Policy: sandbox` stops the browser from running scripts in the file,
  and gives it an opaque origin, rather than that of the API.
- `X-Content-Type-Options: nosniff` stops the browser from second-guessing the content
  type, e.g., by treating a text file as HTML.

PDFs only get `nosniff`, as the media block shows them in an iframe and Chrome's PDF
viewer is expected not to load in a sandbox. They are identified by the content type of
the response, so a browser that respects `nosniff` will not treat them as HTML.

What is tested
--------------
The server can only *ask* for isolation; it is the browser that enforces it. Flask's
test client does not run scripts, so there are two layers of tests:

- **Header tests** check what the server asks for, across many types of file. They are
  quick and always run, but cannot show that the headers stop an attack.
- **Browser tests** check that the attack is really stopped. They run the app on a local
  server and open uploaded files in headless Chrome/Chromium, with a real session
  cookie. They never look at the headers, only at which requests the browser makes and
  what changes in the database.

Each malicious file is used in two browser tests, which differ only in whether the test
server removes the two headers from the response:

- *without* the headers, the attack must succeed. This is the control: it shows that the
  browser is logged in, that it runs this type of file, and that it has time to finish
  the attack. If this fails, then a pass in the other test means nothing;
- *with* the headers, the browser must load the file but never send the requests that
  make up the attack. Checking the requests as well as the database means that the test
  cannot pass because the script ran but the API happened to reject its requests.

Before the fix, the controls pass and all of the other tests fail, other than any that
are skipped.

Limitations
-----------
- The browser tests are **skipped if Chrome or Chromium is not installed**, so check for
  skipped tests (`pytest -rs`) before relying on them.
- Only Chrome/Chromium is tested, and not Firefox or Safari.
- The session cookie is set directly by the test server, so the login flow itself is not
  tested, nor are cookie settings that only matter over HTTPS.
- The browser opens the file's URL directly, not via the web app, and the app is not
  behind a reverse proxy. A proxy that removes or replaces these headers would undo the
  protection without these tests noticing.
- Nothing here checks that PDFs are still displayed by the media block, nor what
  Chrome's PDF viewer does with scripts inside a PDF.
- Creating API keys still only requires a session, so these tests say nothing about
  scripts that reach the API origin some other way.

These are not Cypress tests, as Cypress loads pages through a proxy that removes the CSP
`sandbox` directive: the attack would appear to work even when fixed.
"""

import io
import shutil
import subprocess
import threading

import pytest
from werkzeug.serving import make_server

STOLEN_KEY_NAME = "key-minted-by-uploaded-file"

ISOLATION_HEADERS = {"content-security-policy", "x-content-type-options"}

# Options that would weaken the sandbox by handing back some of the abilities it removes.
# In particular, `allow-scripts` with `allow-same-origin` would allow the original attack.
FORBIDDEN_SANDBOX_TOKENS = {
    "allow-forms",
    "allow-popups-to-escape-sandbox",
    "allow-same-origin",
    "allow-scripts",
    "allow-top-navigation",
    "allow-top-navigation-by-user-activation",
}

HTML = "<!doctype html><html><body><script>{js}</script></body></html>"
XHTML = (
    '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>x</title></head>'
    "<body><script>{js}</script></body></html>"
)
SVG = '<svg xmlns="http://www.w3.org/2000/svg"><script>{js}</script></svg>'


def attack_script(attacker_id) -> str:
    """JavaScript that creates an API key as the viewer and tries to promote the attacker.

    Must not contain `<` or `&`, so that it can also be embedded in XML documents.
    """
    return f"""
    fetch('/api-keys', {{
      method: 'POST',
      credentials: 'include',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{name: '{STOLEN_KEY_NAME}'}})
    }});
    fetch('/roles/{attacker_id}', {{
      method: 'PATCH',
      credentials: 'include',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{role: 'admin'}})
    }});
    """


@pytest.fixture
def share_files(client, database, random_string):
    """Returns a function that uploads files as the attacker (the default test user) to a
    new item shared with the given viewer, returning the URL path of each file.

    """
    item_ids = []

    def _share_files(viewer_id, files: dict[str, str]) -> dict[str, str]:
        item_id = f"shared-{random_string}-{len(item_ids)}"
        response = client.post(
            "/new-sample/",
            json={
                "new_sample_data": {
                    "item_id": item_id,
                    "type": "samples",
                    "name": "shared data",
                    "creators": [{"immutable_id": str(viewer_id)}],
                }
            },
        )
        assert response.status_code == 201, response.json
        item_ids.append(item_id)

        paths = {}
        for filename, content in files.items():
            response = client.post(
                "/upload-file/",
                buffered=True,
                content_type="multipart/form-data",
                data={
                    "item_id": item_id,
                    "file": [(io.BytesIO(content.encode()), filename)],
                    "type": "application/octet-stream",
                    "replace_file": "null",
                    "relativePath": "null",
                },
            )
            assert response.status_code == 201, response.json
            paths[filename] = f"/files/{response.json['file_id']}/{filename}"
        return paths

    yield _share_files
    database.items.delete_many({"item_id": {"$in": item_ids}})


def assert_file_is_isolated(response):
    """Assert that the response asks the browser not to run scripts from it, nor to treat
    it as being from the API origin. Whether a browser complies is covered by the browser
    tests.

    """
    assert response.headers.get("X-Content-Type-Options") == "nosniff"

    directives = {}
    for directive in response.headers.get("Content-Security-Policy", "").split(";"):
        name, *values = directive.split() or [""]
        # Browsers ignore any repeats of a directive
        directives.setdefault(name.lower(), {value.lower() for value in values})

    assert "sandbox" in directives, "File was served without a CSP sandbox"
    assert not directives["sandbox"] & FORBIDDEN_SANDBOX_TOKENS


@pytest.mark.parametrize(
    "filename, template",
    [
        # Types that browsers will run scripts from when opened directly
        ("poc.html", HTML),
        ("poc.htm", HTML),
        ("POC2.HTML", HTML),
        ("poc.xhtml", XHTML),
        ("poc.xml", XHTML),
        ("poc.svg", SVG),
        # Scripts, which could be loaded by one of the above
        ("poc.js", "{js}"),
        ("poc.mjs", "{js}"),
        # HTML disguised as something harmless, in case the browser sniffs the content
        ("poc.txt", HTML),
        ("poc.csv", HTML),
        ("poc.png", HTML),
        ("poc.unknownextension", HTML),
        ("poc", HTML),
    ],
    # Use only the filename as the test ID
    ids=lambda value: value if value.lower().startswith("poc") else "",
)
def test_uploaded_file_is_served_isolated(
    filename, template, share_files, another_client, another_user_id, user_id
):
    """Every type of file other than PDF must be served with both headers, whether or not
    browsers are known to run scripts from it, and must otherwise be unchanged.

    """
    content = template.format(js=attack_script(user_id))
    path = share_files(another_user_id, {filename: content})[filename]

    response = another_client.get(path)

    # The file should still be readable and unmodified
    assert response.status_code == 200
    assert response.data == content.encode()
    assert_file_is_isolated(response)


@pytest.mark.parametrize("content", ["%PDF-1.4", HTML], ids=["pdf", "disguised-html"])
def test_uploaded_pdf_is_not_sandboxed_or_sniffed(
    content, share_files, another_client, another_user_id
):
    """PDFs are exempt from the sandbox so that the media block can display them, see the
    module docstring.

    The exemption depends on the file's extension and not its contents, so HTML that has
    been renamed to `.pdf` is exempt too. It must be served as a PDF with `nosniff`, so
    that browsers do not treat it as HTML.

    """
    path = share_files(another_user_id, {"doc.pdf": content})["doc.pdf"]

    response = another_client.get(path)

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert "sandbox" not in response.headers.get("Content-Security-Policy", "")


@pytest.mark.parametrize("filename", ["poc.pdf.html", "pdf", "poc.pdf.svg"])
def test_pdf_exemption_only_applies_to_pdfs(filename, share_files, another_client, another_user_id):
    """Only a file that is served as a PDF is exempt from the sandbox, and not one that
    just has "pdf" elsewhere in its name.

    """
    path = share_files(another_user_id, {filename: HTML})[filename]

    response = another_client.get(path)

    assert response.status_code == 200
    assert_file_is_isolated(response)


def test_partial_and_cached_responses_are_isolated(
    share_files, another_client, another_user_id, another_user_api_key, user_id
):
    """Range requests (206) and cache revalidation (304) must carry the same policy as
    a full response.

    The 304 case matters for browsers that cached a file before the fix: they use the
    headers of the 304 response to update those stored with the cached file.

    """
    content = HTML.format(js=attack_script(user_id))
    path = share_files(another_user_id, {"poc.html": content})["poc.html"]
    etag = another_client.get(path).headers["ETag"]

    # Passing any headers replaces the test client's default ones, including its API key
    auth = {"DATALAB_API_KEY": another_user_api_key}

    partial = another_client.get(path, headers={**auth, "Range": "bytes=0-9"})
    assert partial.status_code == 206
    assert_file_is_isolated(partial)

    not_modified = another_client.get(path, headers={**auth, "If-None-Match": etag})
    assert not_modified.status_code == 304
    assert_file_is_isolated(not_modified)


@pytest.fixture
def open_in_browser(app, tmp_path):
    """Returns a function that opens a path in a real browser while logged in as the given
    user, returning the status code of each request that reached the app, by method and path.

    The app is run on a local server, with a thin wrapper that:

    - adds a `/__login__` page, which sets the user's session cookie and redirects to the
      path. From then on, the browser decides when to send the cookie, as it would for a
      real user;
    - records each request that the browser makes to the app;
    - if `remove_isolation` is set, removes the isolation headers from every response.
      Nothing else about the response is changed.

    """
    names = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
    browser = next(filter(None, map(shutil.which, names)), None)
    if browser is None:
        pytest.skip("Chrome or Chromium is required to run the browser tests")

    def _open_in_browser(viewer_id, path: str, remove_isolation: bool = False) -> dict:
        statuses: dict[tuple[str, str], int] = {}
        session = app.session_interface.get_signing_serializer(app).dumps(
            {"_user_id": str(viewer_id)}
        )
        cookie = f"{app.config['SESSION_COOKIE_NAME']}={session}; Path=/; HttpOnly"

        def wsgi_app(environ, start_response):
            request = (environ["REQUEST_METHOD"], environ["PATH_INFO"])

            if request[1] == "/__login__":
                start_response("302 Found", [("Location", path), ("Set-Cookie", cookie)])
                return [b""]

            def record_response(status, headers, exc_info=None):
                statuses[request] = int(status.split()[0])
                if remove_isolation:
                    headers = [h for h in headers if h[0].lower() not in ISOLATION_HEADERS]
                return start_response(status, headers, exc_info)

            return app.wsgi_app(environ, record_response)

        server = make_server("127.0.0.1", 0, wsgi_app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            subprocess.run(  # noqa: S603
                [
                    browser,
                    "--headless",
                    # Chrome's own process sandbox is often unavailable in CI and
                    # containers; this is unrelated to the CSP sandbox being tested
                    "--no-sandbox",
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                    "--no-first-run",
                    f"--user-data-dir={tmp_path / 'browser-profile'}",
                    # Let any requests made by the page finish before exiting
                    "--virtual-time-budget=5000",
                    "--dump-dom",
                    f"http://127.0.0.1:{server.server_port}/__login__",
                ],
                check=True,
                capture_output=True,
                timeout=60,
            )
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

        return statuses

    return _open_in_browser


@pytest.fixture
def restore_attacker_role(database, user_id):
    """Undo any successful promotion, so that it cannot affect other tests."""
    yield
    database.roles.update_one({"_id": user_id}, {"$set": {"role": "user"}})


@pytest.fixture(params=["another_user_id", "admin_user_id"], ids=["user", "admin"])
def viewer_id(request):
    """The user who opens the malicious file."""
    return request.getfixturevalue(request.param)


@pytest.fixture(params=["poc.html", "poc.xhtml", "poc.svg", "external_script.html"])
def malicious_path(request, share_files, viewer_id, user_id):
    """The URL path of a malicious file that the attacker has shared with the viewer."""
    filename = request.param
    js = attack_script(user_id)
    if filename == "external_script.html":
        # Load the attack from a separately uploaded .js file
        js_path = share_files(viewer_id, {"poc.js": js})["poc.js"]
        content = f'<!doctype html><html><body><script src="{js_path}"></script></body></html>'
    else:
        template = {"poc.html": HTML, "poc.xhtml": XHTML, "poc.svg": SVG}[filename]
        content = template.format(js=js)
    return share_files(viewer_id, {filename: content})[filename]


def get_attack_outcome(database, viewer_id, attacker_id) -> dict:
    """Look in the database for the damage that the attack tries to do."""
    return {
        "key_stolen": database.api_keys.find_one({"name": STOLEN_KEY_NAME, "user": viewer_id})
        is not None,
        "attacker_role": database.roles.find_one({"_id": attacker_id})["role"],
    }


@pytest.mark.usefixtures("api_keys_db", "restore_attacker_role")
def test_control_attack_succeeds_without_isolation_headers(
    malicious_path, open_in_browser, database, viewer_id, admin_user_id, user_id
):
    """Control: without the isolation headers, opening the file must take over the account.

    This should pass both before and after the fix. If it fails, the browser is not
    carrying out the attack, so `test_opening_uploaded_file_cannot_take_over_account`
    could pass without anything being protected.

    """
    statuses = open_in_browser(viewer_id, malicious_path, remove_isolation=True)

    is_admin = viewer_id == admin_user_id
    assert statuses.get(("GET", malicious_path)) == 200
    assert statuses.get(("POST", "/api-keys")) == 200
    # Only admins can change roles, so this shows that the script has the viewer's role
    assert statuses.get(("PATCH", f"/roles/{user_id}")) == (200 if is_admin else 403)
    assert get_attack_outcome(database, viewer_id, user_id) == {
        "key_stolen": True,
        "attacker_role": "admin" if is_admin else "user",
    }


@pytest.mark.usefixtures("api_keys_db", "restore_attacker_role")
def test_opening_uploaded_file_cannot_take_over_account(
    malicious_path, open_in_browser, database, viewer_id, user_id
):
    """As served by the app, opening the same file must not run the attack.

    The only difference from the control is that the response's headers are left alone,
    so if the control passes, it is the browser enforcing them that stops the attack.

    """
    statuses = open_in_browser(viewer_id, malicious_path)

    # The browser must have been logged in and loaded the file...
    assert statuses.get(("GET", malicious_path)) == 200
    # ...without the script running: the requests are never made, rather than rejected
    assert ("POST", "/api-keys") not in statuses
    assert ("PATCH", f"/roles/{user_id}") not in statuses
    # ...and so without any damage being done
    assert get_attack_outcome(database, viewer_id, user_id) == {
        "key_stolen": False,
        "attacker_role": "user",
    }
