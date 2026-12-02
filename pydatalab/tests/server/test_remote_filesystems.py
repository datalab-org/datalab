import datetime
import json
import os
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
    in edge cases: already-escaped spaces, mixtures etc.

    Previously, spaces were escaped and the path quoted for a shell, as scp was
    called via `shell=True`. Since GHSA-rh23-7qgc-2qvv, scp is called without a
    shell, so any spaces escaped as `\\ ` by the directory listing must instead
    be unescaped into plain spaces.

    """
    from pydatalab.file_utils import _split_ssh_path

    assert _split_ssh_path(r"ssh://host:path with spaces") == ("host", "path with spaces")
    assert _split_ssh_path(r"ssh://host:path with spaces/in two places/") == (
        "host",
        "path with spaces/in two places/",
    )
    assert _split_ssh_path(
        r"ssh://host:path with spaces/in two places/with\ some already\ escaped"
    ) == ("host", "path with spaces/in two places/with some already escaped")
    assert _split_ssh_path(r"ssh://host:path_without_spaces") == ("host", "path_without_spaces")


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
  stat*) echo 0 ;;
  *) echo '[{"type": "directory", "name": "/remote", "contents": []}]' ;;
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


def test_scp_sync_unescapes_spaces(fake_ssh_tools, tmp_path):
    """Directory listings store spaces escaped as `\\ `; these must reach scp as plain
    spaces now that no shell is involved."""
    from pydatalab.file_utils import _sync_file_with_remote

    dest = tmp_path / "store" / "file"
    _sync_file_with_remote(r"ssh://fake.host:/data/dir\ with\ spaces/file name.txt", str(dest))
    assert fake_ssh_tools["scp"]()[2] == "fake.host:/data/dir with spaces/file name.txt"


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


@pytest.mark.parametrize(
    "relative_path",
    ["/etc/passwd", "../outside", "a/../../outside", "a/b/..", "..", "", "a\x00b"],
)
def test_validate_remote_relative_path_rejects(relative_path):
    from werkzeug.exceptions import BadRequest

    from pydatalab.file_utils import _validate_remote_relative_path

    with pytest.raises(BadRequest):
        _validate_remote_relative_path(relative_path)


@pytest.mark.parametrize(
    "relative_path,expected",
    [("file.txt", "file.txt"), ("a/b/file.txt", "a/b/file.txt"), ("a//./b", "a/b")],
)
def test_validate_remote_relative_path_accepts(relative_path, expected):
    from pydatalab.file_utils import _validate_remote_relative_path

    assert _validate_remote_relative_path(relative_path) == expected


def test_local_remote_symlink_escape(tmp_path):
    from werkzeug.exceptions import BadRequest

    from pydatalab.file_utils import _check_local_remote_path_within_root

    root = tmp_path / "root"
    root.mkdir()
    (root / "inside.txt").write_text("ok")
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    (root / "link.txt").symlink_to(secret)

    _check_local_remote_path_within_root(str(root / "inside.txt"), root)
    with pytest.raises(BadRequest):
        _check_local_remote_path_within_root(str(root / "link.txt"), root)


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
