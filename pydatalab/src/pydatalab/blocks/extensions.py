"""Block extensions add derived results to a block type that is defined elsewhere, e.g., in
the core package, without replacing or subclassing it."""

import re
from typing import TYPE_CHECKING, Any

from pydatalab import __version__

if TYPE_CHECKING:
    from pydatalab.blocks.base import DataBlock

__all__ = ("BlockExtension", "BLOCK_EXTENSIONS", "register_block_extension")

# Names are used as database keys, so must not contain "." or start with "$"
_EXTENSION_NAME_REGEX = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")


class BlockExtension:
    """Base class for an extension of an existing block type.

    Every time a block of type `blocktype` is processed, `compute` is called and its result
    is stored under `block.data["computed"][name]`.

    """

    name: str
    """A unique key for this extension, under which its results are stored."""

    blocktype: str
    """The `blocktype` of the block to extend, e.g., `"cycle"`."""

    description: str = ""
    """A human-readable description of what the extension computes."""

    version: str = __version__
    """The version of the extension; plugins should set this to their own version."""

    def compute(self, block: "DataBlock", data: dict[str, Any]) -> dict[str, Any] | None:
        """Compute derived results for a block.

        Parameters:
            block: The block being processed. This should be treated as read-only.
            data: The data that the block shares with its extensions, as documented by its
                `get_extension_data` method. This is shared between extensions, so it must
                be copied before being modified.

        Returns:
            A small dictionary of results that can be stored in the database, or `None`
            if there is nothing to store.

        """
        raise NotImplementedError


BLOCK_EXTENSIONS: dict[str, list[BlockExtension]] = {}
"""The registered extensions for each block type, in the order that they will run."""


def register_block_extension(extension: type[BlockExtension]) -> None:
    """Validate a `BlockExtension` subclass and register it for its block type."""
    if not (isinstance(extension, type) and issubclass(extension, BlockExtension)):
        raise ValueError(f"Block extension {extension!r} must be a subclass of BlockExtension")

    name = getattr(extension, "name", None)
    if not isinstance(name, str) or not _EXTENSION_NAME_REGEX.match(name):
        raise ValueError(
            f"Block extension {extension!r} has invalid name {name!r}: "
            f"must match {_EXTENSION_NAME_REGEX.pattern!r}"
        )

    blocktype = getattr(extension, "blocktype", None)
    if not isinstance(blocktype, str) or not blocktype:
        raise ValueError(f"Block extension {name!r} must set the `blocktype` that it extends")

    registered = BLOCK_EXTENSIONS.setdefault(blocktype, [])
    if any(existing.name == name for existing in registered):
        raise ValueError(f"Block type {blocktype!r} already has an extension named {name!r}")

    registered.append(extension())
