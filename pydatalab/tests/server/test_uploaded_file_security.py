"""Tests that uploaded files are served with headers that stop scripts in them from running
with the session of whoever opens them (GHSA-c349-vj7h-rcj5).

Uploaded files are served from the same origin as the API, so without these headers a
script in an uploaded file (e.g., HTML or SVG) could call the API as the user who opens it:

- `Content-Security-Policy: sandbox` stops the browser from running scripts in the file,
  and gives it an opaque origin rather than that of the API.
- `X-Content-Type-Options: nosniff` stops the browser from treating, e.g., a text file
  as HTML.

PDFs only get `nosniff`, as the media block shows them in an iframe and Chrome's PDF
viewer does not load in a sandbox.

The headers depend only on the filename, not the contents of the file. These tests check
that the server sends them; enforcing them is left to the browser.
"""

import io

import pytest

CONTENT = b"<!doctype html><html><body><script>alert(1)</script></body></html>"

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


@pytest.fixture
def upload(client, insert_default_sample, default_sample):  # pylint: disable=unused-argument
    """Returns a function that uploads a file and returns the URL path it is served at."""

    def _upload(filename: str, content: bytes = CONTENT) -> str:
        response = client.post(
            "/upload-file/",
            buffered=True,
            content_type="multipart/form-data",
            data={
                "item_id": default_sample.item_id,
                "file": [(io.BytesIO(content), filename)],
                "type": "application/octet-stream",
                "replace_file": "null",
                "relativePath": "null",
            },
        )
        assert response.status_code == 201, response.json
        return f"/files/{response.json['file_id']}/{filename}"

    return _upload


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
    "filename",
    [
        # Types that browsers will run scripts from when opened directly
        "poc.html",
        "poc.htm",
        "POC2.HTML",
        "poc.xhtml",
        "poc.xml",
        "poc.svg",
        # Scripts, which could be loaded by one of the above
        "poc.js",
        "poc.mjs",
        # Harmless-looking types, in case the browser sniffs the content
        "poc.txt",
        "poc.csv",
        "poc.png",
        "poc.unknownextension",
        "poc",
        # Only a file that is served as a PDF is exempt, not one with "pdf" in its name
        "poc.pdf.html",
        "pdf",
        "poc.pdf.svg",
    ],
)
def test_uploaded_file_is_served_isolated(filename, upload, client):
    """Every type of file other than PDF must be served with both headers, and must
    otherwise be unchanged.

    """
    response = client.get(upload(filename))

    assert response.status_code == 200
    assert response.data == CONTENT
    assert_file_is_isolated(response)


@pytest.mark.parametrize(
    "filename, content",
    [("real.pdf", b"%PDF-1.4"), ("disguised.pdf", CONTENT)],
    ids=["pdf", "disguised-html"],
)
def test_uploaded_pdf_is_not_sandboxed(filename, content, upload, client):
    """PDFs are exempt from the sandbox so that the media block can display them.

    The exemption depends on the extension and not the contents, so HTML renamed to `.pdf`
    is exempt too. It must be served as a PDF with `nosniff`, so that browsers do not
    treat it as HTML.

    """
    response = client.get(upload(filename, content))

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert "sandbox" not in response.headers.get("Content-Security-Policy", "")
