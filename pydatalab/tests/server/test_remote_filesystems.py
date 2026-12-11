import datetime
import json
import os
import re
import shlex
import stat
import subprocess as sp
import time
from pathlib import Path

import pytest

from pydatalab.config import CONFIG, RemoteFilesystem
from pydatalab.models import Sample
from pydatalab.remote_filesystems import (
    get_directory_structure,
    get_directory_structures,
)

"""The Unix `tree` utility is required for many of these tests,
this variable checks whether it is installed locally."""
TREE_AVAILABLE = False
_ = sp.call("tree -v", shell=True)  # noqa: S602,S607
if _ == 0:
    TREE_AVAILABLE = True


@pytest.mark.skipif(not TREE_AVAILABLE, reason="`tree` utility not installed locally")
def test_get_directory_structure_local(random_string):
    """Check that the file directory cache is used on the second
    attempt to query a directory.

    """
    dir_name = random_string
    test_dir = RemoteFilesystem(**{"path": Path(__file__).parent.parent, "name": dir_name})
    dir_structure = get_directory_structure(test_dir)
    dir_structure.pop("last_updated")
    assert dir_structure
    assert dir_structure.pop("status") == "updated"
    assert all(k in dir_structure for k in ("type", "name", "contents"))
    assert all(k in dir_structure["contents"][0] for k in ("type", "name", "size", "time"))
    dir_structure_cached = get_directory_structure(test_dir)
    last_updated_cached = dir_structure_cached.pop("last_updated")
    assert dir_structure_cached.pop("status") == "cached"
    assert dir_structure_cached == dir_structure
    assert last_updated_cached

    # This should hit the cache again, with no update in the last modified time
    dir_structure_cached_again = get_directory_structures([test_dir])[0]
    last_updated_cached_again = dir_structure_cached_again.pop("last_updated")
    assert last_updated_cached == last_updated_cached_again
    assert dir_structure_cached_again.pop("status") == "cached"

    # Hit the cache one more time, this time requesting invalidationg (but we should be
    # below the minimum cache age)
    dir_structure_cached_again = get_directory_structures([test_dir], invalidate_cache=True)[0]
    last_updated_cached_again = dir_structure_cached_again.pop("last_updated")
    assert dir_structure_cached_again.pop("status") == "cached"
    assert last_updated_cached == last_updated_cached_again

    try:
        # Set the minimum cache age to 0 and make sure that this does indeed invalidate the cache
        # Need to sleep to allow microsecond precision differences
        CONFIG.REMOTE_CACHE_MIN_AGE = 0
        time.sleep(1)
        dir_structure_cached_again = get_directory_structure(test_dir, invalidate_cache=True)
        last_updated_cached_again = dir_structure_cached_again.pop("last_updated")
        assert last_updated_cached != last_updated_cached_again

        # Test that the cache is not invalidated when requested, even if it is out of date
        CONFIG.REMOTE_CACHE_MAX_AGE = 0
        dir_structure_cached_final = get_directory_structure(test_dir, invalidate_cache=False)
        last_updated_cached_final = dir_structure_cached_final.pop("last_updated")
        assert last_updated_cached_final == last_updated_cached_again
    finally:
        # order of these statements matter as each individual reset will be validated
        CONFIG.REMOTE_CACHE_MAX_AGE = 60
        CONFIG.REMOTE_CACHE_MIN_AGE = 1

    assert get_directory_structures([], invalidate_cache=True) == []


@pytest.mark.skipif(not TREE_AVAILABLE, reason="`tree` utility not installed locally")
def test_get_missing_directory_structure_local(random_string):
    """Check that missing directories do not crash everything, and that
    they still get cached.
    """
    dir_name = random_string
    test_dir = RemoteFilesystem(**{"path": "this_directory_does_not_exist", "name": dir_name})
    dir_structure = get_directory_structure(test_dir)
    assert dir_structure
    assert all(k in dir_structure for k in ("type", "name", "contents"))
    dir_structure_cached = get_directory_structure(test_dir)
    last_updated_cached = dir_structure_cached.pop("last_updated")
    dir_structure.pop("last_updated")
    assert dir_structure_cached == dir_structure
    assert last_updated_cached


@pytest.mark.skipif(not TREE_AVAILABLE, reason="`tree` utility not installed locally")
def test_get_directory_structure_remote(real_mongo_client, random_string):
    """Check that a fake ssh server initially fails, then successfully returns
    once the cache has been mocked.

    """
    dir_name = random_string
    test_dir = RemoteFilesystem(
        **{"name": dir_name, "hostname": "ssh://fake.host", "path": Path(__file__).parent.parent}
    )
    dir_structure = get_directory_structure(test_dir)
    assert dir_structure["contents"][0]["type"] == "error"
    dummy_dir_structure = {
        "contents": [],
        "name": "test",
        "last_updated": datetime.datetime.now(tz=datetime.timezone.utc),
        "type": "toplevel",
    }
    real_mongo_client.get_database().remoteFilesystems.insert_one(dummy_dir_structure)
    dir_structure = get_directory_structure(test_dir)
    assert dir_structure["last_updated"]


def test_scp_escape_spaces():
    """Test that remote ssh paths are split into hostname and path correctly
    in edge cases: spaces, backslashes, mixtures etc.

    Previously, spaces were escaped and the path quoted for a shell, as scp was
    called via `shell=True`. Since GHSA-rh23-7qgc-2qvv, scp is called without a
    shell, and paths are converted from the directory listing format to literal
    paths before reaching `_split_ssh_path` (see `test_listing_path_format`), so
    the path must be returned exactly as given: unescaping it again would turn a
    literal `\\ ` in a name into a space, i.e., a different file.

    """
    from pydatalab.file_utils import _split_ssh_path

    assert _split_ssh_path(r"ssh://host:path with spaces") == ("host", "path with spaces")
    assert _split_ssh_path(r"ssh://host:path with spaces/in two places/") == (
        "host",
        "path with spaces/in two places/",
    )
    assert _split_ssh_path(r"ssh://host:/data/dir\ with\ backslashes/file\ name.txt") == (
        "host",
        r"/data/dir\ with\ backslashes/file\ name.txt",
    )
    assert _split_ssh_path(r"ssh://host:path_without_spaces") == ("host", "path_without_spaces")
    assert _split_ssh_path(r"ssh://host:/data/a:b.txt") == ("host", "/data/a:b.txt")


# Regression tests for adding and syncing files from configured remote filesystems
# (GHSA-c862-ff68-q4mc, GHSA-rh23-7qgc-2qvv):
#
# - user-controlled paths must not be able to escape the configured remote root
#   (path traversal, absolute paths, symlinks);
# - user-controlled paths must never be interpreted by a local shell, and must be
#   quoted for the remote shell when sent over ssh (command injection).

FAKE_SSH = """#!/bin/sh
printf '%s\\n' "$@" > "$FAKE_SSH_LOG"
case "$3" in
  stat*) echo "${FAKE_STAT_MTIME:-0}" ;;
  *)
    if [ -n "$FAKE_TREE_JSON" ]; then
      cat "$FAKE_TREE_JSON"
    else
      echo '[{"type": "directory", "name": "/remote", "contents": []}]'
    fi
    ;;
esac
"""

FAKE_SCP = """#!/bin/sh
printf '%s\\n' "$@" > "$FAKE_SCP_LOG"
for last; do :; done
touch "$last"
"""


@pytest.fixture
def fake_ssh_tools(tmp_path, monkeypatch):
    """Put fake `ssh` and `scp` executables first on the PATH that record their
    arguments (one per line) and return canned output, so that the real
    `subprocess` calls can be exercised without a network connection."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, script in (("ssh", FAKE_SSH), ("scp", FAKE_SCP)):
        exe = bin_dir / name
        exe.write_text(script)
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)

    ssh_log = tmp_path / "ssh.log"
    scp_log = tmp_path / "scp.log"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_SSH_LOG", str(ssh_log))
    monkeypatch.setenv("FAKE_SCP_LOG", str(scp_log))

    def _read(log: Path) -> list[str]:
        return log.read_text().splitlines()

    return {"ssh": lambda: _read(ssh_log), "scp": lambda: _read(scp_log)}


def _injection_payload(canary: Path) -> str:
    return f"x;touch${{IFS}}{canary};#"


def test_scp_sync_does_not_use_shell(fake_ssh_tools, tmp_path):
    from pydatalab.file_utils import _sync_file_with_remote

    canary = tmp_path / "scp-canary"
    remote_path = f"ssh://fake.host:/data/{_injection_payload(canary)}"
    dest = tmp_path / "store" / "file"

    _sync_file_with_remote(remote_path, str(dest))

    assert not canary.exists()
    assert dest.exists()
    assert fake_ssh_tools["scp"]() == [
        "-s",
        "--",
        f"fake.host:/data/{_injection_payload(canary)}",
        str(dest),
    ]


def test_scp_sync_passes_spaces_literally(fake_ssh_tools, tmp_path):
    """Spaces reach scp as plain spaces now that no shell is involved, and a literal
    backslash is only escaped for scp's glob expansion, not removed."""
    from pydatalab.file_utils import _sync_file_with_remote

    dest = tmp_path / "store" / "file"
    _sync_file_with_remote("ssh://fake.host:/data/dir with spaces/file name.txt", str(dest))
    assert fake_ssh_tools["scp"]()[2] == "fake.host:/data/dir with spaces/file name.txt"

    _sync_file_with_remote(r"ssh://fake.host:/data/dir/file\ name.txt", str(dest))
    assert fake_ssh_tools["scp"]()[2] == r"fake.host:/data/dir/file\\ name.txt"


def test_sync_file_with_remote_refuses_local_paths(tmp_path):
    """Local files must only be copied via `_copy_local_remote_file`, which does not
    follow symlinks, so `_sync_file_with_remote` must not copy local paths."""
    from pydatalab.file_utils import _sync_file_with_remote

    source = tmp_path / "source.txt"
    source.write_text("contents")
    with pytest.raises(RuntimeError):
        _sync_file_with_remote(str(source), str(tmp_path / "dest.txt"))
    assert not (tmp_path / "dest.txt").exists()


@pytest.mark.parametrize(
    "path",
    ["/data/x;touch${IFS}CANARY;#", "/data/it's $(touch CANARY) `touch CANARY`", "/data/a b"],
)
def test_remote_stat_quotes_path(fake_ssh_tools, tmp_path, path):
    from pydatalab.file_utils import _call_remote_stat

    canary = tmp_path / "stat-canary"
    path = path.replace("CANARY", str(canary))

    _call_remote_stat(f"ssh://fake.host:{path}")

    assert not canary.exists()
    args = fake_ssh_tools["ssh"]()
    assert args == ["--", "fake.host", "stat -c %Y -- " + shlex.quote(path)]
    # The remote shell must see the path as a single, literal argument
    assert shlex.split(args[2]) == ["stat", "-c", "%Y", "--", path]


def test_remote_tree_quotes_path(fake_ssh_tools, tmp_path):
    from pydatalab.remote_filesystems import _get_latest_directory_structure

    canary = tmp_path / "tree-canary"
    path = f"/remote'; touch {canary}; echo '"
    _get_latest_directory_structure(path, hostname="ssh://fake.host")

    assert not canary.exists()
    args = fake_ssh_tools["ssh"]()
    assert args[:2] == ["--", "ssh://fake.host"]
    assert args[2].startswith("PATH=$PATH:~/ ")
    assert shlex.split(args[2].removeprefix("PATH=$PATH:~/ ")) == [
        "tree",
        "-Jsf",
        path,
        "--timefmt",
        "%s",
    ]


@pytest.mark.parametrize("root", ["/data/root", "/data/root/", "/data/my root", "data/root"])
@pytest.mark.parametrize(
    "relative_path",
    [
        "/etc/passwd",
        "../outside",
        "a/../../outside",
        "..",
        "",
        "a\x00b",
        # resolve to the root itself, which is not a file
        ".",
        "./",
        "a/..",
        "a/b/../..",
        # absolute, also once escaped spaces are removed
        "/data/root/file.txt",
        r"/data/my\ root/file.txt",
        # siblings of the root that share its name as a prefix
        "../root2/file.txt",
        "../my root2/file.txt",
        r"../my\ root2/file.txt",
        # deep traversal
        "../../../../../../../../etc/passwd",
        "a/b/c/../../../../outside",
    ],
)
def test_validate_remote_relative_path_rejects(relative_path, root):
    from werkzeug.exceptions import BadRequest

    from pydatalab.file_utils import _validate_remote_relative_path

    with pytest.raises(BadRequest):
        _validate_remote_relative_path(relative_path, root)


@pytest.mark.parametrize("relative_path", [None, 1, b"file.txt", ["file.txt"]])
def test_validate_remote_relative_path_rejects_non_strings(relative_path):
    from werkzeug.exceptions import BadRequest

    from pydatalab.file_utils import _validate_remote_relative_path

    with pytest.raises(BadRequest):
        _validate_remote_relative_path(relative_path, "/data/root")


@pytest.mark.parametrize(
    "relative_path,root,expected",
    [
        ("file.txt", "/data/root", "file.txt"),
        ("a/b/file.txt", "/data/root", "a/b/file.txt"),
        ("a//./b", "/data/root", "a/b"),
        ("a/b/file.txt", "data/root", "a/b/file.txt"),
        ("a/b/file.txt", "/", "a/b/file.txt"),
        # `..` that stays inside the root is resolved away rather than rejected, so
        # that it is never sent to the remote (where it could be followed through a
        # symlink, e.g., `link/..` is the parent of the link's *target*)
        ("a/b/..", "/data/root", "a"),
        ("link/../secret.txt", "/data/root", "secret.txt"),
        # spaces escaped by the directory listing are unescaped
        (r"dir\ with\ spaces/file name.txt", "/data/root", "dir with spaces/file name.txt"),
        # paths stored by older versions of the directory listing for roots with
        # spaces climbed out of the root and back in with escaped spaces
        (r"../my\ root/XRD/file.txt", "/data/my root", "XRD/file.txt"),
        (r"../my\ root/XRD\ dir/file name.txt", "/data/my root", "XRD dir/file name.txt"),
        (r"../my\ root/XRD/file.txt", "/data/my root/", "XRD/file.txt"),
        (r"../../data\ dir/my\ root/x.txt", "/data dir/my root", "x.txt"),
        # backslashes and glob characters are kept literally here: `\.\.` is a
        # directory literally named `\.\.` and is only made safe for scp by
        # `_escape_sftp_glob`
        (r"\.\./secret.txt", "/data/root", r"\.\./secret.txt"),
        ("a[1].txt", "/data/root", "a[1].txt"),
        ("*", "/data/root", "*"),
        ("...", "/data/root", "..."),
        ("..file", "/data/root", "..file"),
        # only directories are escaped in the listing format: names are literal
        (r"a\ b/c\ d.txt", "/data/root", r"a b/c\ d.txt"),
        (r"c\ d.txt", "/data/root", r"c\ d.txt"),
        # a directory literally named `a\ b` is escaped as `a\\ b`
        (r"a\\ b/x.txt", "/data/root", r"a\ b/x.txt"),
    ],
)
def test_validate_remote_relative_path_accepts(relative_path, root, expected):
    from pydatalab.file_utils import _validate_remote_relative_path

    validated = _validate_remote_relative_path(relative_path, root)
    assert validated == expected
    assert not os.path.isabs(validated)
    assert ".." not in Path(validated).parts
    assert "." not in Path(validated).parts


def test_local_remote_symlink_escape(tmp_path):
    from werkzeug.exceptions import BadRequest

    from pydatalab.file_utils import _open_local_remote_file

    root = tmp_path / "root"
    root.mkdir()
    (root / "inside.txt").write_text("ok")
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    (root / "link.txt").symlink_to(secret)

    fd = _open_local_remote_file(root, "inside.txt")
    with os.fdopen(fd) as f:
        assert f.read() == "ok"
    with pytest.raises(BadRequest):
        _open_local_remote_file(root, "link.txt")


@pytest.fixture
def remote_file_sample(client):
    item_id = "remote-file-security"
    response = client.post(
        "/new-sample/",
        json={"new_sample_data": json.loads(Sample(item_id=item_id).model_dump_json())},
    )
    assert response.status_code == 201, response.json
    yield item_id
    client.post("/delete-sample/", json={"item_id": item_id})


def _add_remote_file(client, item_id, name, relative_path="/", toplevel_name="example_data"):
    return client.post(
        "/add-remote-file-to-sample/",
        json={
            "item_id": item_id,
            "file_entry": {
                "toplevel_name": toplevel_name,
                "relative_path": relative_path,
                "name": name,
                "time": None,
                "size": 0,
            },
        },
    )


def test_add_remote_file_valid(client, remote_file_sample):
    response = _add_remote_file(
        client, remote_file_sample, "example_bmb.xye", relative_path="/XRD/"
    )
    assert response.status_code == 201, response.json
    assert response.json["file_information"]["source_path"] == "XRD/example_bmb.xye"


@pytest.mark.parametrize(
    "name,relative_path",
    [
        ("../conftest.py", "/"),
        ("conftest.py", "/../"),
        ("/etc/passwd", "/"),
        ("/proc/self/environ", "/"),
        ("passwd", "/../../../../../../../../etc/"),
        ("..", "/XRD/"),
    ],
)
def test_add_remote_file_traversal_rejected(
    client, remote_file_sample, database, name, relative_path
):
    n_files_before = database.files.count_documents({})
    response = _add_remote_file(client, remote_file_sample, name, relative_path=relative_path)
    assert response.status_code == 400, response.json
    assert database.files.count_documents({}) == n_files_before


def test_add_remote_file_unknown_remote(client, remote_file_sample):
    response = _add_remote_file(
        client, remote_file_sample, "example_bmb.xye", "/XRD/", toplevel_name="nonexistent"
    )
    assert response.status_code == 400, response.json


def test_add_remote_file_requires_item_write_access(
    client, another_client, remote_file_sample, database
):
    n_files_before = database.files.count_documents({})

    response = _add_remote_file(another_client, remote_file_sample, "example_bmb.xye", "/XRD/")
    assert response.status_code == 404, response.json

    response = _add_remote_file(client, "does-not-exist", "example_bmb.xye", "/XRD/")
    assert response.status_code == 404, response.json

    assert database.files.count_documents({}) == n_files_before


# Regression tests for the follow-up review of GHSA-rh23-7qgc-2qvv:
#
# - in SFTP mode, scp expands the remote path as a glob (and unescapes `\`), so
#   a validated path such as `\.\./secret.txt` would still escape the root unless
#   glob metacharacters are escaped;
# - the directory listing must produce paths that pass validation for roots with
#   spaces, and paths stored by older listings for such roots must keep working.

GLOB_SPECIAL_NAMES = [
    r"\.\./secret.txt",
    r"\.\.",
    "a[1].txt",
    "[!a]*",
    "b*.txt",
    "c?.txt",
    r"d\e.txt",
    "e].txt",
    r"f\*.txt",
    r"g\\.txt",
    "trailing\\",
]


def _glob_unescape(pattern: str) -> str:
    """Undo backslash escaping as `glob(3)` does when matching a pattern."""
    return re.sub(r"\\(.)", r"\1", pattern)


@pytest.mark.parametrize(
    "path,expected",
    [
        ("/data/plain file.txt", "/data/plain file.txt"),
        # shell metacharacters are not glob metacharacters, and must be left alone
        ("/data/x;touch${IFS}y;#'\"`~{a,b}$(z)&|<>", "/data/x;touch${IFS}y;#'\"`~{a,b}$(z)&|<>"),
        (r"/data/\.\./secret.txt", r"/data/\\.\\./secret.txt"),
        ("/data/a[1].txt", r"/data/a\[1\].txt"),
        ("/data/b*.txt", r"/data/b\*.txt"),
        ("/data/c?.txt", r"/data/c\?.txt"),
        (r"/data/d\e.txt", r"/data/d\\e.txt"),
        ("/data/e].txt", r"/data/e\].txt"),
        (r"/data/\*", r"/data/\\\*"),
    ],
)
def test_escape_sftp_glob(path, expected):
    from pydatalab.file_utils import _escape_sftp_glob

    assert _escape_sftp_glob(path) == expected


@pytest.mark.parametrize("name", GLOB_SPECIAL_NAMES)
def test_escape_sftp_glob_round_trips(name):
    """Escaping must be lossless (glob unescapes it back to the literal path) and
    complete (no unescaped glob metacharacter remains)."""
    from pydatalab.file_utils import _escape_sftp_glob

    escaped = _escape_sftp_glob(name)
    assert _glob_unescape(escaped) == name
    # With the escaped pairs removed, no metacharacter may remain
    assert not re.search(r"[\\*?\[\]]", re.sub(r"\\.", "", escaped))


@pytest.mark.parametrize("name", GLOB_SPECIAL_NAMES)
def test_scp_sync_escapes_glob_characters(fake_ssh_tools, tmp_path, name):
    from pydatalab.file_utils import _escape_sftp_glob, _sync_file_with_remote

    dest = tmp_path / "store" / "file"
    _sync_file_with_remote(f"ssh://fake.host:/data/my root/{name}", str(dest))

    args = fake_ssh_tools["scp"]()
    assert args == ["-s", "--", f"fake.host:/data/my root/{_escape_sftp_glob(name)}", str(dest)]
    assert _glob_unescape(args[2]) == f"fake.host:/data/my root/{name}"


def _tree_output(root: str) -> list[dict]:
    """Mimic the output of `tree -Jsf <root>`, which reports full paths."""
    return [
        {
            "type": "directory",
            "name": root,
            "contents": [
                {"type": "file", "name": f"{root}/top.txt", "size": 1, "time": "1700000000"},
                {
                    "type": "directory",
                    "name": f"{root}/XRD dir",
                    "size": 4096,
                    "time": "1700000000",
                    "contents": [
                        {
                            "type": "file",
                            "name": f"{root}/XRD dir/a[1].txt",
                            "size": 1,
                            "time": "1700000000",
                        },
                        {
                            "type": "file",
                            "name": f"{root}/XRD dir/b c*.txt",
                            "size": 1,
                            "time": "1700000000",
                        },
                        {
                            "type": "file",
                            "name": f"{root}/XRD dir/e\\ f.txt",
                            "size": 1,
                            "time": "1700000000",
                        },
                        {
                            "type": "file",
                            "name": f"{root}/XRD dir/e f.txt",
                            "size": 1,
                            "time": "1700000000",
                        },
                        {
                            "type": "directory",
                            "name": f"{root}/XRD dir/sub",
                            "size": 4096,
                            "time": "1700000000",
                            "contents": [
                                {
                                    "type": "file",
                                    "name": f"{root}/XRD dir/sub/d e.txt",
                                    "size": 1,
                                    "time": "1700000000",
                                },
                                {"error": "opening dir"},
                            ],
                        },
                    ],
                },
                {
                    "type": "directory",
                    "name": f"{root}/back\\ slash",
                    "size": 4096,
                    "time": "1700000000",
                    "contents": [
                        {
                            "type": "file",
                            "name": f"{root}/back\\ slash/g.txt",
                            "size": 1,
                            "time": "1700000000",
                        },
                    ],
                },
            ],
        },
        {"type": "report", "directories": 3, "files": 7},
    ]


LISTING_FILES = [
    "XRD dir/a[1].txt",
    "XRD dir/b c*.txt",
    r"XRD dir/e f.txt",
    r"XRD dir/e\ f.txt",
    "XRD dir/sub/d e.txt",
    r"back\ slash/g.txt",
    "top.txt",
]


def _flatten_listing(entries: list[dict]) -> dict[str, dict]:
    """Map the real path (relative to the root) of every file in a listing to its entry."""
    files = {}
    for entry in entries:
        if "error" in entry:
            continue
        if entry["type"] == "directory":
            files.update(_flatten_listing(entry["contents"]))
        else:
            relative_path = entry["relative_path"].replace(r"\ ", " ").strip("/")
            files[f"{relative_path}/{entry['name']}".lstrip("/")] = entry
    return files


@pytest.mark.parametrize("root", ["/data/my root", "/data/root", "/my data/my root", "/"])
def test_fix_tree_paths(root):
    from pydatalab.remote_filesystems import _fix_tree_paths

    contents = _tree_output(root.rstrip("/"))[0]["contents"]
    _fix_tree_paths(contents, root)

    top, xrd, back = contents
    assert (top["name"], top["relative_path"]) == ("top.txt", "/")
    assert (xrd["name"], xrd["relative_path"]) == ("XRD dir", "/")
    assert (back["name"], back["relative_path"]) == (r"back\ slash", "/")
    a, bc, literal, decoy, sub = xrd["contents"]
    assert (a["name"], a["relative_path"]) == ("a[1].txt", r"/XRD\ dir/")
    assert (bc["name"], bc["relative_path"]) == ("b c*.txt", r"/XRD\ dir/")
    # names are never escaped, only the directories in `relative_path`
    assert (literal["name"], literal["relative_path"]) == (r"e\ f.txt", r"/XRD\ dir/")
    assert (decoy["name"], decoy["relative_path"]) == ("e f.txt", r"/XRD\ dir/")
    assert (sub["name"], sub["relative_path"]) == ("sub", r"/XRD\ dir/")
    de, error = sub["contents"]
    assert (de["name"], de["relative_path"]) == ("d e.txt", r"/XRD\ dir/sub/")
    assert error == {"error": "opening dir"}
    (g,) = back["contents"]
    # a backslash before a space in a directory name gains another backslash
    assert (g["name"], g["relative_path"]) == ("g.txt", "/back\\\\ slash/")


@pytest.mark.parametrize("root", ["/data/my root", "/data/my root/", "/my data/my root", "/"])
def test_listing_paths_validate_to_real_paths(root):
    """Every file in a directory listing must pass validation, and resolve to
    its real location, when sent back unchanged by the UI."""
    from pydatalab.file_utils import _validate_remote_relative_path
    from pydatalab.remote_filesystems import _fix_tree_paths

    contents = _tree_output(root.rstrip("/"))[0]["contents"]
    _fix_tree_paths(contents, root)

    files = _flatten_listing(contents)
    assert sorted(files) == LISTING_FILES
    for real_path, entry in files.items():
        sent_path = os.path.join(entry["relative_path"].lstrip("/"), entry["name"])
        assert _validate_remote_relative_path(sent_path, root) == real_path


SSH_ROOT = "/remote data/my root"


@pytest.fixture
def ssh_remote(fake_ssh_tools, tmp_path, monkeypatch):
    """Configure an extra remote filesystem served by the fake `ssh` and `scp`,
    whose root contains spaces."""
    tree_json = tmp_path / "tree.json"
    tree_json.write_text(json.dumps(_tree_output(SSH_ROOT)))
    monkeypatch.setenv("FAKE_TREE_JSON", str(tree_json))

    remote = RemoteFilesystem(name="ssh_remote", hostname="ssh://fake.host", path=SSH_ROOT)
    monkeypatch.setattr(CONFIG, "REMOTE_FILESYSTEMS", [*CONFIG.REMOTE_FILESYSTEMS, remote])
    return remote


def _ssh_called() -> bool:
    return Path(os.environ["FAKE_SSH_LOG"]).exists()


def _scp_called() -> bool:
    return Path(os.environ["FAKE_SCP_LOG"]).exists()


def test_add_ssh_remote_file_from_listing(client, remote_file_sample, ssh_remote, fake_ssh_tools):
    """Attach files exactly as the UI would, from the directory listing of a remote
    whose root contains spaces, with file names containing glob characters and
    literal backslashes."""
    from pydatalab.file_utils import _escape_listing_path, _unescape_listing_path
    from pydatalab.remote_filesystems import _get_latest_directory_structure

    listing = _get_latest_directory_structure(ssh_remote.path, hostname=ssh_remote.hostname)
    files = _flatten_listing(listing)

    assert sorted(files) == LISTING_FILES
    for real_path, scp_path in (
        ("XRD dir/a[1].txt", r"XRD dir/a\[1\].txt"),
        ("XRD dir/b c*.txt", r"XRD dir/b c\*.txt"),
        ("XRD dir/sub/d e.txt", "XRD dir/sub/d e.txt"),
        # a literal backslash in the name, next to a decoy without it
        (r"XRD dir/e\ f.txt", r"XRD dir/e\\ f.txt"),
        ("XRD dir/e f.txt", "XRD dir/e f.txt"),
        # a literal backslash in a directory name
        (r"back\ slash/g.txt", r"back\\ slash/g.txt"),
    ):
        entry = {**files[real_path], "toplevel_name": ssh_remote.name}
        response = client.post(
            "/add-remote-file-to-sample/",
            json={"item_id": remote_file_sample, "file_entry": entry},
        )
        assert response.status_code == 201, response.json
        file_info = response.json["file_information"]
        assert file_info["source_server_name"] == ssh_remote.name
        assert file_info["source_path"] == _escape_listing_path(real_path)
        assert _unescape_listing_path(file_info["source_path"]) == real_path
        assert fake_ssh_tools["scp"]()[2] == f"fake.host:{SSH_ROOT}/{scp_path}"


@pytest.mark.parametrize(
    "relative_path,name,expected_literal_path,expected_scp_path",
    [
        # as stored in the cached listing by previous versions, for roots with spaces
        (r"/../my\ root/XRD\ dir/", "a[1].txt", "XRD dir/a[1].txt", r"XRD dir/a\[1\].txt"),
        # backslashes are passed literally: these name a directory called `\.\.`
        (r"/\.\./", "secret.txt", r"\.\./secret.txt", r"\\.\\./secret.txt"),
        (
            r"/XRD dir/\.\./\.\./",
            "secret.txt",
            r"XRD dir/\.\./\.\./secret.txt",
            r"XRD dir/\\.\\./\\.\\./secret.txt",
        ),
        ("/XRD dir/", "b*.txt", "XRD dir/b*.txt", r"XRD dir/b\*.txt"),
        ("/[XRD]/", "?.txt", "[XRD]/?.txt", r"\[XRD\]/\?.txt"),
        # `..` inside the root is resolved before being sent to the remote
        ("/link/../", "secret.txt", "secret.txt", "secret.txt"),
        # the name is literal: only the directory part is unescaped
        (r"/XRD\ dir/", r"e\ f.txt", r"XRD dir/e\ f.txt", r"XRD dir/e\\ f.txt"),
        ("/", r"e\ f.txt", r"e\ f.txt", r"e\\ f.txt"),
        (r"/back\\ slash/", "g.txt", r"back\ slash/g.txt", r"back\\ slash/g.txt"),
    ],
)
def test_add_ssh_remote_file_paths_are_literal(
    client,
    remote_file_sample,
    ssh_remote,
    fake_ssh_tools,
    relative_path,
    name,
    expected_literal_path,
    expected_scp_path,
):
    from pydatalab.file_utils import _escape_listing_path

    response = _add_remote_file(
        client, remote_file_sample, name, relative_path, toplevel_name=ssh_remote.name
    )
    assert response.status_code == 201, response.json
    source_path = response.json["file_information"]["source_path"]
    assert source_path == _escape_listing_path(expected_literal_path)

    scp_source = fake_ssh_tools["scp"]()[2]
    assert scp_source == f"fake.host:{SSH_ROOT}/{expected_scp_path}"
    # After scp's glob unescaping, the path must still be exactly the stored one
    unescaped_path = _glob_unescape(scp_source).removeprefix("fake.host:")
    assert unescaped_path == f"{SSH_ROOT}/{expected_literal_path}"
    assert ".." not in Path(unescaped_path).parts


@pytest.mark.parametrize(
    "relative_path,name",
    [
        ("/../", "secret.txt"),
        ("/../my root2/", "secret.txt"),
        (r"/../my\ root2/", "secret.txt"),
        ("/XRD dir/../../", "secret.txt"),
        ("/../../../../../../../../etc/", "passwd"),
        ("/", ".."),
        ("/", "."),
        ("/XRD dir/", "../secret.txt"),
        ("/XRD dir/", ""),
    ],
)
def test_add_ssh_remote_file_traversal_rejected(
    client, remote_file_sample, ssh_remote, fake_ssh_tools, database, relative_path, name
):
    n_files_before = database.files.count_documents({})
    response = _add_remote_file(
        client, remote_file_sample, name, relative_path, toplevel_name=ssh_remote.name
    )
    assert response.status_code == 400, response.json
    assert not _scp_called()
    assert database.files.count_documents({}) == n_files_before


@pytest.mark.parametrize("name", ["*", "?", r"\.\.", "...", "[]"])
@pytest.mark.parametrize("toplevel_name", ["ssh_remote", "example_data"])
def test_add_remote_file_without_safe_local_name_rejected(
    client, remote_file_sample, ssh_remote, fake_ssh_tools, database, name, toplevel_name
):
    """Names that `secure_filename` reduces to nothing cannot be stored locally, and
    must be rejected before any database entry is made or any file is copied."""
    n_files_before = database.files.count_documents({})
    response = _add_remote_file(client, remote_file_sample, name, "/", toplevel_name=toplevel_name)
    assert response.status_code == 400, response.json
    assert not _scp_called()
    assert database.files.count_documents({}) == n_files_before


@pytest.mark.skipif(not TREE_AVAILABLE, reason="`tree` utility not installed locally")
def test_add_local_remote_file_with_spaces_from_listing(
    client, remote_file_sample, tmp_path, monkeypatch
):
    """Attach a file from the real `tree` listing of a locally-mounted remote whose
    root and subdirectories contain spaces."""
    from pydatalab.remote_filesystems import _get_latest_directory_structure

    root = tmp_path / "my root"
    (root / "sub dir").mkdir(parents=True)
    (root / "sub dir" / "file name.txt").write_text("contents")
    remote = RemoteFilesystem(name="local_spaces", path=root)
    monkeypatch.setattr(CONFIG, "REMOTE_FILESYSTEMS", [*CONFIG.REMOTE_FILESYSTEMS, remote])

    files = _flatten_listing(_get_latest_directory_structure(root))
    assert list(files) == ["sub dir/file name.txt"]
    entry = files["sub dir/file name.txt"]
    assert entry["relative_path"] == r"/sub\ dir/"

    response = client.post(
        "/add-remote-file-to-sample/",
        json={"item_id": remote_file_sample, "file_entry": {**entry, "toplevel_name": remote.name}},
    )
    assert response.status_code == 201, response.json
    file_info = response.json["file_information"]
    assert file_info["source_path"] == r"sub\ dir/file name.txt"
    assert Path(file_info["location"]).read_text() == "contents"


def _stale_remote_file(source_server_name: str, source_path: str, location: Path):
    """A live remote file, last synced long ago, with a local copy containing `old`."""
    from pydatalab.models import File

    location.parent.mkdir(parents=True, exist_ok=True)
    location.write_text("old")
    return File(
        name=location.name,
        extension=location.suffix,
        location=str(location),
        source="remote",
        source_server_name=source_server_name,
        source_path=source_path,
        last_modified_remote=datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc),
        time_added=datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc),
        item_ids=[],
        blocks=[],
        is_live=True,
    )


@pytest.mark.parametrize(
    "source_path",
    [
        "XRD dir/a[1].txt",
        r"XRD\ dir/a[1].txt",
        # stored by previous versions for roots with spaces
        r"../my\ root/XRD\ dir/a[1].txt",
    ],
)
def test_sync_ssh_remote_file(app, ssh_remote, fake_ssh_tools, tmp_path, monkeypatch, source_path):
    from bson import ObjectId

    from pydatalab.file_utils import _check_and_sync_file

    monkeypatch.setenv("FAKE_STAT_MTIME", str(int(time.time())))
    file_info = _stale_remote_file(ssh_remote.name, source_path, tmp_path / "store" / "a.txt")

    with app.test_request_context():
        _check_and_sync_file(file_info, ObjectId())

    remote_path = f"{SSH_ROOT}/XRD dir/a[1].txt"
    assert shlex.split(fake_ssh_tools["ssh"]()[2]) == ["stat", "-c", "%Y", "--", remote_path]
    assert fake_ssh_tools["scp"]()[2] == rf"fake.host:{SSH_ROOT}/XRD dir/a\[1\].txt"


@pytest.mark.parametrize(
    "source_path",
    [
        "../../etc/passwd",
        "/etc/passwd",
        "../my root2/x.txt",
        r"../my\ root2/x.txt",
        "XRD dir/../..",
        ".",
    ],
)
def test_sync_ssh_remote_file_refuses_paths_outside_root(
    app, ssh_remote, fake_ssh_tools, tmp_path, monkeypatch, source_path
):
    from bson import ObjectId

    from pydatalab.file_utils import _check_and_sync_file

    monkeypatch.setenv("FAKE_STAT_MTIME", str(int(time.time())))
    location = tmp_path / "store" / "x.txt"
    file_info = _stale_remote_file(ssh_remote.name, source_path, location)

    with app.test_request_context():
        assert _check_and_sync_file(file_info, ObjectId()) == file_info

    assert not _ssh_called()
    assert not _scp_called()
    assert location.read_text() == "old"


@pytest.fixture
def local_spaces_remote(tmp_path, monkeypatch):
    """A locally-mounted remote whose root contains spaces, with a sibling directory
    sharing its name as a prefix, and symlinks pointing outside of it."""
    root = tmp_path / "my root"
    (root / "sub dir").mkdir(parents=True)
    (root / "sub dir" / "file name.txt").write_text("new")
    (tmp_path / "outside.txt").write_text("secret")
    (tmp_path / "my root2").mkdir()
    (tmp_path / "my root2" / "x.txt").write_text("secret")
    (root / "link.txt").symlink_to(tmp_path / "outside.txt")
    (root / "linkdir").symlink_to(tmp_path / "my root2")
    # links that stay inside the root are refused too
    (root / "inlink.txt").symlink_to(root / "sub dir" / "file name.txt")
    (root / "inlinkdir").symlink_to(root / "sub dir")
    # a name with a literal backslash, next to a decoy without it
    (root / "sub dir" / "e\\ f.txt").write_text("target")
    (root / "sub dir" / "e f.txt").write_text("decoy")
    remote = RemoteFilesystem(name="local_spaces", path=root)
    monkeypatch.setattr(CONFIG, "REMOTE_FILESYSTEMS", [*CONFIG.REMOTE_FILESYSTEMS, remote])
    return remote


@pytest.mark.parametrize(
    "source_path",
    [
        "sub dir/file name.txt",
        r"sub\ dir/file name.txt",
        # stored by previous versions for roots with spaces
        r"../my\ root/sub\ dir/file name.txt",
    ],
)
def test_sync_local_remote_file(app, local_spaces_remote, tmp_path, source_path):
    from bson import ObjectId

    from pydatalab.file_utils import _check_and_sync_file

    location = tmp_path / "store" / "file name.txt"
    file_info = _stale_remote_file(local_spaces_remote.name, source_path, location)

    with app.test_request_context():
        _check_and_sync_file(file_info, ObjectId())

    assert location.read_text() == "new"


@pytest.mark.parametrize(
    "source_path",
    [
        "../outside.txt",
        "../my root2/x.txt",
        r"../my\ root2/x.txt",
        "link.txt",
        "linkdir/x.txt",
        # `linkdir/..` is lexically the root, but the parent of the link's target on
        # disk: it must be resolved lexically, to a file that does not exist
        "linkdir/../outside.txt",
        # symlinks are never followed, even when they point inside the root
        "inlink.txt",
        "inlinkdir/file name.txt",
        # not regular files
        "sub dir",
        r"sub\ dir",
        "missing.txt",
    ],
)
def test_sync_local_remote_file_refuses_paths_outside_root(
    app, local_spaces_remote, tmp_path, source_path
):
    from bson import ObjectId

    from pydatalab.file_utils import _check_and_sync_file

    location = tmp_path / "store" / "x.txt"
    file_info = _stale_remote_file(local_spaces_remote.name, source_path, location)

    with app.test_request_context():
        assert _check_and_sync_file(file_info, ObjectId()) == file_info

    assert location.read_text() == "old"


# Regression tests for the second follow-up review of GHSA-rh23-7qgc-2qvv:
#
# - files on locally-mounted remotes must be opened without following symlinks,
#   and stat'd and copied through that same descriptor, so that swapping a file
#   (or a parent directory) for a symlink after a check cannot escape the root;
# - in the directory listing format, only directory names are escaped, so file
#   names containing a literal `\ ` must not be unescaped into a different file.


@pytest.mark.parametrize(
    "literal_path,listing_path",
    [
        ("file.txt", "file.txt"),
        ("file name.txt", "file name.txt"),
        ("dir with spaces/file name.txt", r"dir\ with\ spaces/file name.txt"),
        (r"dir/e\ f.txt", r"dir/e\ f.txt"),
        (r"back\ slash/g.txt", r"back\\ slash/g.txt"),
        (r"a\\ b/c\ d.txt", "a\\\\\\ b/c\\ d.txt"),
        ("trailing space /x", r"trailing\ space\ /x"),
        (r"\.\./x", r"\.\./x"),
    ],
)
def test_listing_path_format(literal_path, listing_path):
    """Escaping (directories only) and unescaping must be exact inverses, for any
    combination of spaces and backslashes."""
    from pydatalab.file_utils import _escape_listing_path, _unescape_listing_path

    assert _escape_listing_path(literal_path) == listing_path
    assert _unescape_listing_path(listing_path) == literal_path
    assert _unescape_listing_path(_escape_listing_path(literal_path)) == literal_path


@pytest.mark.skipif(not TREE_AVAILABLE, reason="`tree` utility not installed locally")
def test_add_local_remote_file_literal_backslash_from_listing(
    app, client, remote_file_sample, local_spaces_remote, tmp_path
):
    """Attach and refresh a file whose name contains a literal `\\ ` from the real `tree`
    listing, next to a decoy whose name has a plain space instead."""
    from bson import ObjectId

    from pydatalab.file_utils import _check_and_sync_file
    from pydatalab.remote_filesystems import _get_latest_directory_structure

    files = _flatten_listing(_get_latest_directory_structure(local_spaces_remote.path))
    assert {r"sub dir/e\ f.txt", "sub dir/e f.txt"} <= set(files)

    for real_path, contents in ((r"sub dir/e\ f.txt", "target"), ("sub dir/e f.txt", "decoy")):
        entry = {**files[real_path], "toplevel_name": local_spaces_remote.name}
        response = client.post(
            "/add-remote-file-to-sample/",
            json={"item_id": remote_file_sample, "file_entry": entry},
        )
        assert response.status_code == 201, response.json
        file_info = response.json["file_information"]
        assert Path(file_info["location"]).read_text() == contents

        # refreshing from the stored path must fetch the same file again
        location = tmp_path / "store" / "refreshed.txt"
        stale = _stale_remote_file(local_spaces_remote.name, file_info["source_path"], location)
        with app.test_request_context():
            _check_and_sync_file(stale, ObjectId())
        assert location.read_text() == contents


@pytest.mark.parametrize(
    "source_path,expected_scp_path",
    [
        (r"XRD\ dir/e\ f.txt", r"XRD dir/e\\ f.txt"),
        (r"XRD\ dir/e f.txt", "XRD dir/e f.txt"),
        (r"back\\ slash/g.txt", r"back\\ slash/g.txt"),
    ],
)
def test_sync_ssh_remote_file_literal_backslash(
    app, ssh_remote, fake_ssh_tools, tmp_path, monkeypatch, source_path, expected_scp_path
):
    from bson import ObjectId

    from pydatalab.file_utils import _check_and_sync_file, _unescape_listing_path

    monkeypatch.setenv("FAKE_STAT_MTIME", str(int(time.time())))
    file_info = _stale_remote_file(ssh_remote.name, source_path, tmp_path / "store" / "a.txt")

    with app.test_request_context():
        _check_and_sync_file(file_info, ObjectId())

    literal_path = f"{SSH_ROOT}/{_unescape_listing_path(source_path)}"
    assert shlex.split(fake_ssh_tools["ssh"]()[2]) == ["stat", "-c", "%Y", "--", literal_path]
    assert fake_ssh_tools["scp"]()[2] == f"fake.host:{SSH_ROOT}/{expected_scp_path}"


@pytest.mark.parametrize(
    "name,relative_path,status_code",
    [
        # symlinks are never followed, even when they point inside the root
        ("inlink.txt", "/", 400),
        ("file name.txt", "/inlinkdir/", 400),
        ("link.txt", "/", 400),
        ("x.txt", "/linkdir/", 400),
        # not a regular file
        ("sub dir", "/", 400),
        ("missing.txt", "/", 404),
        ("missing.txt", "/missing dir/", 404),
    ],
)
def test_add_local_remote_file_refuses_symlinks_and_non_files(
    client, remote_file_sample, local_spaces_remote, database, name, relative_path, status_code
):
    n_files_before = database.files.count_documents({})
    response = _add_remote_file(
        client, remote_file_sample, name, relative_path, toplevel_name=local_spaces_remote.name
    )
    assert response.status_code == status_code, response.json
    assert database.files.count_documents({}) == n_files_before


def test_add_local_remote_file_refuses_fifo(
    client, remote_file_sample, local_spaces_remote, database
):
    """Opening a FIFO for reading would block until a writer appears, hanging the request."""
    os.mkfifo(Path(local_spaces_remote.path) / "fifo")
    n_files_before = database.files.count_documents({})
    response = _add_remote_file(
        client, remote_file_sample, "fifo", "/", toplevel_name=local_spaces_remote.name
    )
    assert response.status_code == 400, response.json
    assert database.files.count_documents({}) == n_files_before


@pytest.mark.parametrize("swap", ["file", "directory"])
def test_add_local_remote_file_symlink_swapped_after_check(
    client, remote_file_sample, local_spaces_remote, database, tmp_path, monkeypatch, swap
):
    """Swap the checked file, or its parent directory, for a symlink pointing outside
    the root between the initial check and the copy: the copy must refuse it, and no
    entry may be left behind."""
    import shutil

    from pydatalab import file_utils

    root = Path(local_spaces_remote.path)
    (tmp_path / "evil dir").mkdir()
    (tmp_path / "evil dir" / "file name.txt").write_text("secret")
    real_stat = file_utils._stat_local_remote_file

    def stat_then_swap(*args, **kwargs):
        result = real_stat(*args, **kwargs)
        if swap == "file":
            (root / "sub dir" / "file name.txt").unlink()
            (root / "sub dir" / "file name.txt").symlink_to(tmp_path / "outside.txt")
        else:
            shutil.rmtree(root / "sub dir")
            (root / "sub dir").symlink_to(tmp_path / "evil dir")
        return result

    monkeypatch.setattr(file_utils, "_stat_local_remote_file", stat_then_swap)

    n_files_before = database.files.count_documents({})
    response = _add_remote_file(
        client,
        remote_file_sample,
        "file name.txt",
        r"/sub\ dir/",
        toplevel_name=local_spaces_remote.name,
    )
    assert response.status_code == 400, response.json
    assert database.files.count_documents({}) == n_files_before
    item = client.get(f"/get-item-data/{remote_file_sample}").json
    assert item["item_data"]["file_ObjectIds"] == []


def test_sync_local_remote_file_uses_single_descriptor(
    app, local_spaces_remote, tmp_path, monkeypatch
):
    """Swap the file for a symlink pointing outside the root after it has been opened:
    the refresh must copy the file that was opened (and stat'd), never the link target."""
    from bson import ObjectId

    from pydatalab import file_utils

    root = Path(local_spaces_remote.path)
    real_open = file_utils._open_local_remote_file

    def open_then_swap(*args, **kwargs):
        fd = real_open(*args, **kwargs)
        (root / "sub dir" / "file name.txt").rename(root / "sub dir" / "moved.txt")
        (root / "sub dir" / "file name.txt").symlink_to(tmp_path / "outside.txt")
        return fd

    monkeypatch.setattr(file_utils, "_open_local_remote_file", open_then_swap)

    location = tmp_path / "store" / "file name.txt"
    file_info = _stale_remote_file(local_spaces_remote.name, r"sub\ dir/file name.txt", location)
    with app.test_request_context():
        file_utils._check_and_sync_file(file_info, ObjectId())

    assert location.read_text() == "new"


def test_copy_from_descriptor_closes_on_failure(tmp_path):
    """The source descriptor must be closed even if the destination cannot be created."""
    from pydatalab.file_utils import _copy_from_descriptor

    source = tmp_path / "source.txt"
    source.write_text("contents")
    fd = os.open(source, os.O_RDONLY)

    with pytest.raises(FileNotFoundError):
        _copy_from_descriptor(fd, str(tmp_path / "missing" / "dir" / "dest.txt"))

    with pytest.raises(OSError):
        os.fstat(fd)


def test_sync_local_remote_file_copy_failure(app, local_spaces_remote, tmp_path):
    """A refresh that cannot write its destination keeps the cached file info, rather
    than raising, and does not leak the source descriptor."""
    from bson import ObjectId

    from pydatalab.file_utils import _check_and_sync_file

    file_info = _stale_remote_file(
        local_spaces_remote.name, r"sub\ dir/file name.txt", tmp_path / "store" / "x.txt"
    )
    file_info.location = str(tmp_path / "missing" / "dir" / "x.txt")

    n_fds_before = len(os.listdir("/proc/self/fd"))
    with app.test_request_context():
        assert _check_and_sync_file(file_info, ObjectId()) == file_info
    assert len(os.listdir("/proc/self/fd")) == n_fds_before
    assert not (tmp_path / "missing").exists()
