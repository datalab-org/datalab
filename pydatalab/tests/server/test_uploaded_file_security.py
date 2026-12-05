"""Tests that a file uploaded by one user cannot act as another user who opens it.

Uploaded files are served inline by `GET /files/<file_id>/<filename>`, from the same
origin as the API. Without protection, a script in an uploaded file (e.g., HTML or SVG)
runs with the session of whoever opens it, and can then call the API as them, e.g., to
create an API key or, for an admin, to change roles (GHSA-c349-vj7h-rcj5).

The file route defends against this with two response headers:

- `Content-Security-Policy: sandbox` stops the browser from running scripts in the file,
  and gives it an opaque origin rather than that of the API.
- `X-Content-Type-Options: nosniff` stops the browser from treating, e.g., a text file
  as HTML.

PDFs only get `nosniff`, as the media block shows them in an iframe and Chrome's PDF
viewer does not load in a sandbox.

These tests check that the server sends these headers; enforcing them is left to the
browser. They do not cover a reverse proxy that removes or replaces the headers.
"""

import io

import pytest

STOLEN_KEY_NAME = "key-minted-by-uploaded-file"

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
    it as being from the API origin.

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
