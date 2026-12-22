import datetime
import errno
import hashlib
import os
import pathlib
import posixpath
import re
import shlex
import shutil
import stat
import subprocess
from typing import Any

from bson.objectid import ObjectId
from pymongo import ReturnDocument
from werkzeug.datastructures import FileStorage
from werkzeug.exceptions import BadRequest, NotFound
from werkzeug.utils import secure_filename

from pydatalab.config import CONFIG, RemoteFilesystem
from pydatalab.logger import LOGGER
from pydatalab.models import File
from pydatalab.models.utils import PyObjectId
from pydatalab.mongo import _get_active_mongo_client, flask_mongo
from pydatalab.permissions import get_default_permissions

LIVE_FILE_CUTOFF = datetime.timedelta(days=31)


class NotModified(RuntimeError):
    """Raised when an update operation is attempted on a file,
    but the content of the file is the same as the existing version
    (as determined by matching hashes).
    """

    ...


def get_space_available_bytes() -> int:
    """For the configured file location, return the number of bytes available to
    this user.

    """
    try:
        return shutil.disk_usage(CONFIG.FILE_DIRECTORY).free
    except FileNotFoundError:
        raise RuntimeError(f"{CONFIG.FILE_DIRECTORY=} was not safely initialised.")


def compute_file_hashes_and_sizes(
    file_path: str | pathlib.Path | FileStorage,
) -> tuple[dict[str, str], int]:
    """Compute MD5 and SHA-256 hashes of a file, reading in chunks, as well as the file size in bytes.

    Args:
        file_path: The path to the file on disk, or a byte stream.

    Returns:
        A dictionary with 'md5' and 'sha256' hex digest strings.

    """
    md5 = hashlib.md5()  # noqa: S324
    sha256 = hashlib.sha256()

    try:
        if isinstance(file_path, FileStorage):
            fp = file_path

        else:
            file_path = pathlib.Path(file_path)
            fp = open(file_path, "rb")
        for chunk in iter(lambda: fp.read(65536), b""):
            md5.update(chunk)
            sha256.update(chunk)

        size = fp.tell()
        fp.seek(0)

    finally:
        if isinstance(file_path, pathlib.Path):
            fp.close()

    return ({"md5": md5.hexdigest(), "sha256": sha256.hexdigest()}, size)


def _split_ssh_path(remote_path: str) -> tuple[str, str]:
    r"""Split a remote path of the form `ssh://hostname:/path/to/file` into
    its hostname and path components.

    The path is returned literally: any path in the directory listing format
    must already have been converted (see `_unescape_listing_path`).

    """
    host_and_path = remote_path.removeprefix("ssh://")
    hostname, path = host_and_path.split(":", 1)
    return hostname, path


def _unescape_listing_path(path: str) -> str:
    r"""Convert a path in the format used by the directory listing (and stored as
    `File.source_path`) into a literal path.

    In that format, spaces in directory names are escaped as `\ ` (see
    `pydatalab.remote_filesystems._fix_tree_paths`), but the final component (the
    file name) is literal. Only the directory part is unescaped, so that a file
    name containing a literal `\ ` is preserved. Escaping inserts a backslash
    before every space, so this is exact for directory names that themselves
    contain `\ `.

    """
    head, tail = posixpath.split(path)
    return posixpath.join(head.replace(r"\ ", " "), tail) if head else tail


def _escape_listing_path(path: str) -> str:
    """Convert a literal path into the directory listing format: the inverse of
    `_unescape_listing_path`."""
    head, tail = posixpath.split(path)
    return posixpath.join(head.replace(" ", r"\ "), tail) if head else tail


def _escape_sftp_glob(path: str) -> str:
    r"""Escape the glob metacharacters `\`, `*`, `?`, `[` and `]` in a remote path.

    In SFTP mode (`scp -s`), scp expands the remote source path as a glob
    pattern on the client side, unescaping any backslashes as it goes.
    Without escaping, a path component such as `\.\.` would be expanded to
    `..` (escaping the configured root, despite passing the lexical checks in
    `_validate_remote_relative_path`), and names such as `a[1].txt` or `b*.txt`
    would copy a different file, or several.

    """
    return re.sub(r"([\\*?\[\]])", r"\\\1", path)


def _validate_remote_relative_path(relative_path: str, root: "str | os.PathLike[str]") -> str:
    r"""Normalise a path relative to the root of a configured remote filesystem,
    refusing any path that would escape that root.

    The path is resolved lexically against the root and the result is returned
    relative to it, with any `.` and `..` components removed. Callers must use
    the returned path (not the original), so that no `..` component is ever
    sent to the remote, where it could be resolved through a symlink.

    The path must be in the directory listing format, i.e., with spaces in
    directory names escaped as `\ ` but a literal file name, which is how it is
    sent by the UI and stored as `File.source_path` (see `_unescape_listing_path`).

    This also accepts paths stored by older versions of the directory listing
    for roots containing spaces, which started by climbing out of the root
    and back in (e.g., `../my\ root/XRD/file.txt` for the root `/data/my root`).

    Args:
        relative_path: The path relative to the remote filesystem root, in the
            directory listing format.
        root: The configured root path of the remote filesystem.

    Returns:
        The normalised, literal relative path.

    Raises:
        BadRequest: If the path is empty, absolute, contains a null byte or
            resolves to the root itself or anywhere outside of it.

    """
    if not isinstance(relative_path, str) or not relative_path or "\x00" in relative_path:
        raise BadRequest(f"Invalid remote file path: {relative_path!r}")
    path = _unescape_listing_path(relative_path)
    if posixpath.isabs(path) or os.path.isabs(path):
        raise BadRequest(f"Invalid remote file path: {relative_path!r}")

    normalised_root = posixpath.normpath(str(root))
    normalised = posixpath.relpath(
        posixpath.normpath(posixpath.join(normalised_root, path)), normalised_root
    )
    if normalised in (".", "..") or normalised.startswith("../"):
        raise BadRequest(f"Invalid remote file path: {relative_path!r}")
    return normalised


def _open_local_remote_file(root: "str | os.PathLike[str]", relative_path: str) -> int:
    """Open a regular file beneath the root of a locally-mounted remote filesystem
    without following any symlinks, and return its file descriptor.

    Each component of the path is opened relative to the file descriptor of its
    parent directory with `O_NOFOLLOW`, so any symlink below the root (including
    one swapped in after an earlier check) makes the open fail, rather than
    escape the root. The configured root itself may be a symlink.

    Callers must stat and read the file through the returned descriptor (and close
    it), rather than reopening the path.

    Args:
        root: The configured root path of the remote filesystem.
        relative_path: The literal relative path, as returned by
            `_validate_remote_relative_path`.

    Raises:
        FileNotFoundError: If the file does not exist.
        BadRequest: If the path contains a symlink, or is not a regular file.

    """
    parts = pathlib.PurePosixPath(relative_path).parts
    if not parts or parts[0] == "/" or any(part in (".", "..") for part in parts):
        raise BadRequest(f"Invalid remote file path: {relative_path!r}")

    no_follow = os.O_NOFOLLOW | os.O_CLOEXEC
    dir_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        for part in parts[:-1]:
            next_dir_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | no_follow, dir_fd=dir_fd)
            os.close(dir_fd)
            dir_fd = next_dir_fd
        # Non-blocking, so that opening e.g. a FIFO cannot hang the request
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NONBLOCK | no_follow, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno == errno.ENOENT:
            raise FileNotFoundError(f"Remote file not found: {relative_path!r}") from exc
        # e.g., ELOOP for a symlink, ENOTDIR for a file used as a directory
        raise BadRequest(f"Invalid remote file path: {relative_path!r}") from exc
    finally:
        os.close(dir_fd)

    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise BadRequest(f"Remote path is not a regular file: {relative_path!r}")
    except BaseException:
        os.close(fd)
        raise
    return fd


def _stat_local_remote_file(root: "str | os.PathLike[str]", relative_path: str) -> os.stat_result:
    """Stat a file beneath a locally-mounted remote filesystem, without following
    symlinks; see `_open_local_remote_file`."""
    fd = _open_local_remote_file(root, relative_path)
    try:
        return os.fstat(fd)
    finally:
        os.close(fd)


def _copy_from_descriptor(fd: int, dest: str) -> None:
    """Copy the contents of an open file descriptor into `dest` (taking ownership
    of, and closing, the descriptor, even if the copy fails)."""
    with os.fdopen(fd, "rb") as source:
        pathlib.Path(dest).parent.mkdir(parents=False, exist_ok=True)
        with open(dest, "wb") as target:
            shutil.copyfileobj(source, target)


def _copy_local_remote_file(
    root: "str | os.PathLike[str]", relative_path: str, dest: str
) -> os.stat_result:
    """Copy a file from beneath a locally-mounted remote filesystem into `dest`,
    without following symlinks, returning the stat of the copied file taken from
    the same file descriptor; see `_open_local_remote_file`."""
    fd = _open_local_remote_file(root, relative_path)
    try:
        stat_result = os.fstat(fd)
    except BaseException:
        os.close(fd)
        raise
    _copy_from_descriptor(fd, dest)
    return stat_result


def _sync_file_with_remote(remote_path: str, src: str) -> None:
    """Copy a file from an ssh-able remote to the local file store.

    Files from locally-mounted remotes are copied with `_copy_local_remote_file`
    instead, which never follows symlinks.

    Arguments:
        remote_path: The original location of the file, as `ssh://hostname:/literal/path`.
        src: The local location of the file.
    """
    if not remote_path.startswith("ssh://"):
        raise RuntimeError(f"Not an ssh remote path: {remote_path!r}")
    else:
        hostname, path = _split_ssh_path(remote_path)
        # Pass arguments as a list (no local shell) and force the SFTP protocol
        # with `-s`, so that the remote path is not interpreted by a remote shell either.
        # scp expands the remote path as a glob in SFTP mode, so it must be escaped
        # to be treated literally.
        scp_command = ["scp", "-s", "--", f"{hostname}:{_escape_sftp_glob(path)}", src]

        pathlib.Path(src).parent.mkdir(parents=False, exist_ok=True)

        LOGGER.debug("Syncing file with %r", scp_command)
        proc = subprocess.Popen(  # noqa: S603,S607
            scp_command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        _, stderr = proc.communicate()
        if stderr:
            raise RuntimeError(
                f"scp command {scp_command} raised the the following errors: {stderr!r}"
            )

    if not os.path.isfile(src):
        raise RuntimeError(f"Something went wrong copying {remote_path} to {src}.")


def _call_remote_stat(path: str):
    """Call `stat` on a remote file.

    Args:
        path: The full remote path.

    Returns:
        The last modified time of the remote file.

    """
    hostname, file_path = _split_ssh_path(path)
    # ssh always runs the remote command through the remote user's shell,
    # so the path must be quoted for that shell.
    command = ["ssh", "--", hostname, f"stat -c %Y -- {shlex.quote(file_path)}"]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)  # noqa: S603,S607
    LOGGER.debug("Calling %r", command)
    try:
        stdout, stderr = process.communicate(timeout=20)
        timestamp = int(stdout.decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Remote stat process {command!r} returned: {exc!r}")
    if stderr:
        raise RuntimeError(f"Remote statprocess {command!r} returned: {stderr!r}")

    return datetime.datetime.fromtimestamp(timestamp, tz=datetime.timezone.utc)


def _check_and_sync_file(file_info: File, file_id: ObjectId) -> File:
    """For a given file, check if the remote version is newer
    than the stored version and sync them if so.

    Args:
        file_info: The `File` metadata object.
        file_id: The `bson.ObjectId` of the file stored in the database
            (used to update the file collection).

    Returns:
        The updated file info, if an update was required,
        otherwise the old file info.

    """
    directories_dict = {fs.name: fs for fs in CONFIG.REMOTE_FILESYSTEMS}
    file_collection = flask_mongo.db.files
    if not file_info.source_server_name or not file_info.source_path:
        raise RuntimeError("Attempted to sync file %s with no known remote", file_info)

    if not file_info.last_modified_remote:
        LOGGER.warning(
            "Unable to sync file %s, no last modified timestamp. Will use saved version.",
            file_info.source_path,
        )
        return file_info

    cached_timestamp = file_info.last_modified_remote
    remote: RemoteFilesystem | None = directories_dict.get(file_info.source_server_name, None)
    if not remote:
        LOGGER.warning(
            "Could not find desired remote for %r in %s, cannot sync file",
            file_info.source_server_name,
            directories_dict,
        )
        return file_info

    try:
        source_path = _validate_remote_relative_path(file_info.source_path, remote.path)
    except BadRequest:
        LOGGER.warning(
            "Refusing to sync file %s with invalid remote path %r",
            file_id,
            file_info.source_path,
        )
        return file_info

    full_remote_path = os.path.join(remote.path, source_path)
    max_age = datetime.timedelta(minutes=CONFIG.REMOTE_CACHE_MAX_AGE)

    if remote.hostname:
        full_remote_path = f"{remote.hostname}:{full_remote_path}"
        # For ssh-able remotes, check age of the local file, rather than the last time the remote file was modified
        remote_timestamp = _call_remote_stat(full_remote_path)
        LOGGER.debug(
            "File %s was last edited at timestamp %s, %s ago",
            full_remote_path,
            remote_timestamp,
            datetime.datetime.now(tz=datetime.timezone.utc) - remote_timestamp,
        )
        if remote_timestamp > cached_timestamp + max_age:
            LOGGER.debug("Updating file %s to latest version", file_info.source_path)
            try:
                _sync_file_with_remote(full_remote_path, file_info.location)  # type: ignore[arg-type]
            except RuntimeError:
                LOGGER.warning(
                    "Unable to sync file %s with %s on server.",
                    file_info.location,
                    full_remote_path,
                )
                return file_info
        else:
            LOGGER.debug("File %s is recent enough, not updating", file_info.source_path)

    else:
        # Stat and copy through a single descriptor, so the file cannot be swapped
        # for a symlink between the two
        try:
            fd = _open_local_remote_file(remote.path, source_path)
        except (BadRequest, OSError) as exc:
            LOGGER.warning(
                "Unable to access remote file %s when checking for latest version: %s",
                full_remote_path,
                exc,
            )
            return file_info
        try:
            remote_timestamp = datetime.datetime.fromtimestamp(
                os.fstat(fd).st_mtime, tz=datetime.timezone.utc
            )
        except BaseException:
            os.close(fd)
            raise
        if remote_timestamp > cached_timestamp + max_age:
            LOGGER.debug("Updating file %s to latest version", file_info.source_path)
            try:
                _copy_from_descriptor(fd, file_info.location)  # type: ignore[arg-type]
            except OSError as exc:
                LOGGER.warning(
                    "Unable to sync file %s with %s: %s", file_info.location, full_remote_path, exc
                )
                return file_info
        else:
            os.close(fd)
            LOGGER.debug("File %s is recent enough, not updating", file_info.source_path)

    if file_info.location is not None:
        local_stat_results = os.stat(file_info.location)

        # If the file has not been updated in the last cutoff period, do not redownload on every access
        is_live = True
        if datetime.datetime.now(tz=datetime.timezone.utc) - remote_timestamp > LIVE_FILE_CUTOFF:
            is_live = False

        hashes, size_bytes = compute_file_hashes_and_sizes(file_info.location)
        updated_file_info = file_collection.find_one_and_update(
            {"_id": file_id, **get_default_permissions(user_only=False)},
            {
                "$set": {
                    "size": size_bytes,
                    "last_modified": datetime.datetime.fromtimestamp(
                        local_stat_results.st_mtime, tz=datetime.timezone.utc
                    ),
                    "last_modified_remote": remote_timestamp,
                    "is_live": is_live,
                    "checksums": hashes,
                },
                "$inc": {"revision": 1},
            },
            return_document=ReturnDocument.AFTER,
        )

        if updated_file_info is None:
            LOGGER.debug(
                "No updates performed on %s, returned %s",
                file_info.source_path,
                updated_file_info,
            )
            return file_info

        return File(**updated_file_info)

    return file_info


_warned_get_file_info_by_id = False


def get_file_info_by_id(file_id: str | ObjectId, update_if_live: bool = True) -> dict[str, Any]:
    """Query the files collection for the given ID.

    !!! warning "Deprecated"
        Blocks should use
        [`DataBlock.get_block_file`][pydatalab.blocks.base.DataBlock.get_block_file]
        instead, which only finds files attached to the block's own item.

    If the `update_if_live` and the file has been updated on the
    remote since it was added to the database, then the new version
    will be copied into the local filestore.

    Arguments:
        file_id: Either the string or ObjectID representatoin of the file ID.
        update_if_live: Whether or not to update the stored file to a
            newer version, if it exists.

    Raises:
        OSError: If the given file ID does not exist in the database.

    Returns:
        The stored file information as a dictonary. Will be empty if the
            corresponding file does not exist on disk.

    """
    # Not a `DeprecationWarning`: blocks show users any warnings raised while they run
    global _warned_get_file_info_by_id
    if not _warned_get_file_info_by_id:
        LOGGER.warning(
            "`get_file_info_by_id` is deprecated: blocks should use `DataBlock.get_block_file` instead"
        )
        _warned_get_file_info_by_id = True

    item_collection = flask_mongo.db.items
    file_id = ObjectId(file_id)

    # Instead of directly querying for a file, we try to find it
    # via attachment to an item, so that we can check that the user
    # has the appropriate permissions for it
    result = item_collection.aggregate(
        [
            {
                "$match": {
                    "file_ObjectIds": {"$in": [file_id]},
                    **get_default_permissions(user_only=False),
                }
            },
            {"$limit": 1},
            {
                "$lookup": {
                    "from": "files",
                    "localField": "file_ObjectIds",
                    "foreignField": "_id",
                    "as": "files",
                }
            },
            {"$project": {"files": 1}},
        ]
    )

    file_info = (
        [d for d in next(result)["files"] if str(d["_id"]) == str(file_id)][0] if result else None
    )

    if not file_info:
        raise OSError(f"could not find file with id: {file_id} in db")

    file_info = File(**file_info)

    if update_if_live and file_info.is_live:
        file_info = _check_and_sync_file(file_info, file_id)

    return file_info.model_dump()


def _get_item_file_info(
    file_id: str | ObjectId, item_id: str, update_if_live: bool = True
) -> dict[str, Any]:
    """Look up a file attached to the given item, if the current user can access the item.
    Used by [`DataBlock.get_block_file`][pydatalab.blocks.base.DataBlock.get_block_file].

    Raises:
        OSError: If no such file is found.

    """
    item_collection = flask_mongo.db.items
    file_id = ObjectId(file_id)

    result = item_collection.aggregate(
        [
            {
                "$match": {
                    "item_id": item_id,
                    "file_ObjectIds": {"$in": [file_id]},
                    **get_default_permissions(user_only=False),
                }
            },
            {"$limit": 1},
            {
                "$lookup": {
                    "from": "files",
                    "localField": "file_ObjectIds",
                    "foreignField": "_id",
                    "as": "files",
                }
            },
            {"$project": {"files": 1}},
        ]
    )

    item = next(result, None) or {"files": []}
    file_info = next((d for d in item["files"] if d["_id"] == file_id), None)

    if not file_info:
        raise OSError(f"could not find file with id: {file_id} in db")

    file_info = File(**file_info)

    if update_if_live and file_info.is_live:
        file_info = _check_and_sync_file(file_info, file_id)

    return file_info.model_dump()


def update_uploaded_file(
    file: FileStorage, file_id: ObjectId, item_id: str, size_bytes: int | None = None
):
    """Replace the file with the given `file_id` with the new file object from the request.

    Parameters:
        file: The Flask file object in the request.
        file_id: The database ID of the file to update.
        item_id: The ID of an item that the file is attached to, which the user must be able to edit.
        size_bytes: A hint for the file size in bytes, will be used to verify ahead of time whether

    Raises:
        NotModified: If the file content is the same as the existing file (as determined by matching hashes).
        NotFound: If the file is not attached to the given item, or the user cannot edit the item.

    """

    last_modified = datetime.datetime.now(tz=datetime.timezone.utc).isoformat()
    file_collection = flask_mongo.db.files

    # Having uploaded the file is not enough to replace it: the user may have since lost
    # access to the item
    if not flask_mongo.db.items.find_one(
        {
            "item_id": item_id,
            "file_ObjectIds": file_id,
            **get_default_permissions(user_only=True),
        },
        projection={"_id": 1},
    ):
        raise NotFound(f"No file {str(file_id)!r} found that the current user can edit.")

    hashes, size_bytes = compute_file_hashes_and_sizes(file)

    if file_collection.find_one(
        {"_id": file_id, **get_default_permissions(user_only=False), "checksums": hashes}
    ):
        # Hashes already match, return no-op
        raise NotModified(
            f"File with id {file_id} has not been modified, hashes match existing version."
        )

    updated_file_entry = file_collection.find_one_and_update(
        {"_id": file_id, **get_default_permissions(user_only=False)},
        {
            "$set": {
                "last_modified": last_modified,
                "source": "remote",
                "is_live": False,
                "size": size_bytes,
                "checksums": hashes,
            },
            "$inc": {"revision": 1},
        },
        return_document=ReturnDocument.AFTER,
    )

    # Also update any items and blocks that have this file attached
    item_collection = flask_mongo.db.items
    item_collection.update_many(
        {
            "file_ObjectIds": {"$in": [file_id]},
            **get_default_permissions(user_only=False),
        },
        {
            "$set": {
                "last_modified": last_modified,
            }
        },
    )

    if not updated_file_entry:
        raise NotFound(f"No file {str(file_id)!r} found that the current user can edit.")

    updated_file_entry = File(**updated_file_entry)

    # overwrite the old file with the new location
    if updated_file_entry.location is None:
        raise RuntimeError("Cannot update file with no location set: %s", updated_file_entry)

    file.save(updated_file_entry.location)

    ret = updated_file_entry.model_dump()
    ret.update({"_id": file_id})
    return ret


def save_uploaded_file(
    file: FileStorage,
    item_ids: list[str] | None = None,
    block_ids: list[str] | None = None,
    last_modified: datetime.datetime | str | None = None,
    size_bytes: int | None = None,
    creator_ids: list[PyObjectId | str] | None = None,
) -> dict:
    """Attempt to save a copy of the file object from the request in the file store, and
    add its metadata to the database.

    Parameters:
        file: The flask file object in the request.
        item_ids: The item IDs to attempt to attach the file to.
        block_ids: The block IDs to attempt to attach the file to.
        last_modified: An isoformat datetime for to track as the last time the filed was modified
            (otherwise use the current datetime).
        size_bytes: A hint for the file size in bytes, will be used to verify ahead of time whether
            the file can be saved.
        creator_ids: A list of IDs for users who will be registered as the creator of this file,
            i.e., retaining write access.

    Returns:
        A dictionary containing the saved metadata for the file.

    """

    from pydatalab.permissions import get_default_permissions

    # validate item_ids
    if not item_ids:
        item_ids = []
    if not block_ids:
        block_ids = []

    for item_id in item_ids:
        if not flask_mongo.db.items.find_one(
            {"item_id": item_id, **get_default_permissions(user_only=True)}
        ):
            raise NotFound(f"No item {item_id!r} found that the current user can edit.")

    if file.filename is None:
        raise BadRequest("Filename is missing.")

    filename = secure_filename(file.filename)
    extension = os.path.splitext(filename)[1]

    if isinstance(last_modified, datetime.datetime):
        last_modified = last_modified.isoformat()

    if not last_modified:
        last_modified = datetime.datetime.now(tz=datetime.timezone.utc).isoformat()

    hashes, size_bytes = compute_file_hashes_and_sizes(file)

    new_file_document = File(
        name=filename,
        original_name=file.filename,  # not escaped
        checksums=hashes,
        location=None,  # file storage location in datalab. Important! will be filled in below
        url_path=None,  # the url used to access this file. Important! will be filled in below
        extension=extension,
        source="uploaded",
        size=size_bytes,
        item_ids=item_ids,
        blocks=block_ids,
        last_modified=last_modified,
        time_added=last_modified,
        metadata={},
        representation=None,
        source_server_name=None,  # not used for source=uploaded
        source_path=None,  # not used for source=uploaded
        last_modified_remote=None,  # not used for source=uploaded
        is_live=False,  # not available for source=uploaded
        revision=1,  # increment with each update
        creator_ids=creator_ids if creator_ids is not None else [],
    )

    # In one transaction, check if we can save the file, insert it into the database
    # and save it, then release the lock
    client = _get_active_mongo_client()
    with client.start_session(causal_consistency=True) as session:
        space = get_space_available_bytes()
        if size_bytes is not None and space < size_bytes:
            raise RuntimeError(
                f"Cannot store file: insufficient space available on disk (required: {size_bytes // 1024**3} GB). Please contact your datalab administrator."
            )
        file_collection = client.get_database().files
        result = file_collection.insert_one(new_file_document.model_dump(), session=session)
        if not result.acknowledged:
            raise RuntimeError(
                f"db operation failed when trying to insert new file. Result: {result}"
            )

        inserted_id = result.inserted_id

        new_directory = os.path.join(CONFIG.FILE_DIRECTORY, str(inserted_id))
        file_location = os.path.join(new_directory, filename)
        pathlib.Path(new_directory).mkdir(exist_ok=False)
        file.save(file_location)

    updated_file_entry = flask_mongo.db.files.find_one_and_update(
        {"_id": inserted_id, **get_default_permissions(user_only=False)},
        {
            "$set": {
                "location": file_location,
            }
        },
        return_document=ReturnDocument.AFTER,
    )

    updated_file_entry = File(**updated_file_entry)

    # update any referenced item_ids
    for item_id in item_ids:
        sample_update_result = flask_mongo.db.items.update_one(
            {"item_id": item_id, **get_default_permissions(user_only=True)},
            {"$push": {"file_ObjectIds": inserted_id}, "$set": {"last_modified": last_modified}},
        )
        if sample_update_result.modified_count != 1:
            raise OSError(
                f"db operation failed when trying to insert new file ObjectId into sample: {item_id}"
            )

    ret = updated_file_entry.model_dump()
    ret.update({"_id": inserted_id})
    return ret


def add_file_from_remote_directory(
    file_entry: dict,
    item_id: str,
    block_ids: list[str] | None = None,
    creator_ids: list[ObjectId | str] | None = None,
):
    """Attaches the file `file_entry` to the item with ID `item_id`."""
    from pydatalab.permissions import get_default_permissions

    file_collection = flask_mongo.db.files
    sample_collection = flask_mongo.db.items
    directories_dict = {fs.name: fs for fs in CONFIG.REMOTE_FILESYSTEMS}

    if not block_ids:
        block_ids = []

    # Check that the user can write to the item before touching any remote files
    if not sample_collection.find_one(
        {"item_id": item_id, **get_default_permissions(user_only=True)}, projection={"_id": 1}
    ):
        raise NotFound(f"No item {item_id!r} found that the current user can edit.")

    toplevel_name = file_entry.get("toplevel_name")
    host: RemoteFilesystem | None = (
        directories_dict.get(toplevel_name) if isinstance(toplevel_name, str) else None
    )
    if host is None:
        raise BadRequest(f"Unknown remote filesystem {toplevel_name!r}.")

    name = file_entry.get("name")
    if not isinstance(name, str) or not name or "/" in name or name in (".", ".."):
        raise BadRequest(f"Invalid remote file name: {name!r}")
    relative_path = file_entry.get("relative_path") or ""
    if not isinstance(relative_path, str):
        raise BadRequest(f"Invalid remote file path: {relative_path!r}")

    filename = secure_filename(name)
    if not filename:
        # e.g., `*` or `...`: there is no safe local name to store a copy under
        raise BadRequest(f"Cannot attach remote file with name {name!r}")
    extension = os.path.splitext(filename)[1]

    # generate the remote url, refusing anything that escapes the configured root
    # `relative_path` comes from the directory listing (spaces in directories escaped),
    # whereas `name` is literal, so the joined path is in the listing format
    remote_path = _validate_remote_relative_path(
        posixpath.join(relative_path.lstrip("/"), name), host.path
    )

    # If we are dealing with a truly remote host
    remote_timestamp: datetime.datetime | None = None
    if host.hostname:
        remote_toplevel_path = f"{host.hostname}:{host.path}"
        full_remote_path = f"{remote_toplevel_path}/{remote_path}"
        if file_entry.get("time") is not None:
            remote_timestamp = datetime.datetime.fromtimestamp(
                int(file_entry["time"]), tz=datetime.timezone.utc
            )

    # Otherwise we assume the file is mounted locally
    else:
        remote_toplevel_path = str(host.path)
        full_remote_path = os.path.join(remote_toplevel_path, remote_path)
        # check that the path is valid before creating any entries; the timestamp
        # is updated from the copied file below
        try:
            stat_result = _stat_local_remote_file(host.path, remote_path)
        except FileNotFoundError:
            raise NotFound(f"Remote file {remote_path!r} not found.")
        remote_timestamp = datetime.datetime.fromtimestamp(
            int(stat_result.st_mtime), tz=datetime.timezone.utc
        )

    new_file_document = File(
        name=filename,
        original_name=file_entry["name"],  # not escaped
        # file storage location in datalab. Important! will be filled in below
        location=None,
        # the URL used to access this file. Important! will be filled in below
        url_path=None,
        extension=extension,
        source="remote",
        size=file_entry["size"],
        item_ids=[item_id],
        blocks=block_ids,
        # last_modified is the last modified time of the db entry in isoformat. For last modified file timestamp, see last_modified_remote_timestamp
        last_modified=datetime.datetime.now(tz=datetime.timezone.utc).isoformat(),
        time_added=datetime.datetime.now(tz=datetime.timezone.utc).isoformat(),
        metadata={},
        representation=None,
        source_server_name=file_entry["toplevel_name"],
        # this is the relative path from the given source_server_name (server directory),
        # stored in the directory listing format (spaces in directory names escaped)
        source_path=_escape_listing_path(remote_path),
        # last modified time as provided from the remote server. May by different than last_modified if the two servers times are not synchrotronized.
        last_modified_remote=remote_timestamp,
        # Whether this file will update (if changes have occured) on access
        is_live=bool(host.hostname),
        # incremented with each update
        version=1,
        creator_ids=creator_ids if creator_ids is not None else [],
    )

    result = file_collection.insert_one(new_file_document.model_dump())
    if not result.acknowledged:
        raise OSError(f"db operation failed when trying to insert new file. Result: {result}")

    inserted_id = result.inserted_id

    new_directory = os.path.join(CONFIG.FILE_DIRECTORY, str(inserted_id))
    new_file_location = os.path.join(new_directory, filename)
    pathlib.Path(new_directory).mkdir(exist_ok=True)
    try:
        if host.hostname:
            _sync_file_with_remote(full_remote_path, new_file_location)
        else:
            # Take the timestamp from the same descriptor as the copied contents
            stat_result = _copy_local_remote_file(host.path, remote_path, new_file_location)
            remote_timestamp = datetime.datetime.fromtimestamp(
                int(stat_result.st_mtime), tz=datetime.timezone.utc
            )
    except BaseException:
        # e.g., the file was replaced by a symlink after the check above
        file_collection.delete_one({"_id": inserted_id})
        shutil.rmtree(new_directory, ignore_errors=True)
        raise
    hashes, size_bytes = compute_file_hashes_and_sizes(new_file_location)

    updated_file_entry = file_collection.find_one_and_update(
        {"_id": inserted_id, **get_default_permissions(user_only=False)},
        {
            "$set": {
                "location": new_file_location,
                "url_path": new_file_location,
                "checksums": hashes,
                "size": size_bytes,
                "last_modified_remote": remote_timestamp,
            }
        },
        return_document=ReturnDocument.AFTER,
    )

    sample_update_result = sample_collection.update_one(
        {"item_id": item_id, **get_default_permissions(user_only=True)},
        {
            "$push": {"file_ObjectIds": inserted_id},
            "$set": {"last_modified": new_file_document.last_modified},
        },
    )
    if sample_update_result.modified_count != 1:
        raise OSError(
            f"db operation failed when trying to insert new file ObjectId into sample: {item_id}"
        )

    return updated_file_entry


def retrieve_file_path(immutable_id):
    """Retrieve the `location` of the file with ID `immutable_id`."""
    file_collection = flask_mongo.db.files
    result = file_collection.find_one(
        {"_id": ObjectId(immutable_id), **get_default_permissions(user_only=False)}
    )
    if not result:
        raise FileNotFoundError(
            f"The file with file_ObjectId: {immutable_id} could not be found in the database"
        )

    result = File(**result)

    return result.location


def remove_file_from_sample(item_id: str | ObjectId, file_id: str | ObjectId) -> None:
    """Detach the file at `file_id` from the item at `item_id`.

    Args:
        item_id: The database ID of the item to alter.
        file_id: The database ID of the file to remove from the item.

    """
    from pydatalab.permissions import get_default_permissions

    item_id, file_id = ObjectId(item_id), ObjectId(file_id)
    sample_collection = flask_mongo.db.items
    file_collection = flask_mongo.db.files
    sample_result = sample_collection.update_one(
        {"item_id": item_id, **get_default_permissions(user_only=True)},
        {
            "$pull": {"file_ObjectIds": file_id},
            "$set": {"last_modified": datetime.datetime.now(tz=datetime.timezone.utc).isoformat()},
        },
    )

    if sample_result.modified_count < 1:
        raise OSError(
            f"Failed to remove {file_id!r} from item {item_id!r}. Result: {sample_result.raw_result}"
        )

    file_collection.update_one(
        {"_id": file_id},
        {"$pull": {"item_ids": item_id}},
    )
