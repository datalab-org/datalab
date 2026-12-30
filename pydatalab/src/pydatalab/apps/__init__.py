"""This module provides a convenience wrapper for loading all
'app' blocks, which may or may not be available.

"""

import warnings
from typing import TYPE_CHECKING

from pydantic.warnings import PydanticDeprecatedSince20

if TYPE_CHECKING:
    # This import is required to prevent circular imports for application-specific blocks
    from pydatalab.blocks.base import DataBlock  # noqa

from pydatalab.blocks import COMMON_BLOCKS


def _check_error(e):
    if "circular" in str(e):
        raise ImportError(e) from e


def load_app_blocks():
    app_blocks: list[type["DataBlock"]] = []

    try:
        # A dummy block that is used to check that bad blocks do not break the import
        from pydatalab.apps._canary import AsyncCanaryBlock, CanaryBlock

        app_blocks.append(CanaryBlock)
        app_blocks.append(AsyncCanaryBlock)
    except ImportError as e:
        _check_error(e)

    try:
        from pydatalab.apps.cv import CVBlock

        app_blocks.append(CVBlock)
    except ImportError as e:
        _check_error(e)

    try:
        from pydatalab.apps.echem import CycleBlock

        app_blocks.append(CycleBlock)
    except ImportError as e:
        _check_error(e)

    try:
        from pydatalab.apps.eis import EISBlock

        app_blocks.append(EISBlock)
    except ImportError as e:
        _check_error(e)

    try:
        from pydatalab.apps.ftir import FTIRBlock

        app_blocks.append(FTIRBlock)
    except ImportError as e:
        _check_error(e)

    try:
        from pydatalab.apps.nmr import NMRBlock

        app_blocks.append(NMRBlock)
    except ImportError as e:
        _check_error(e)

    try:
        from pydatalab.apps.raman import RamanBlock

        app_blocks.append(RamanBlock)
    except ImportError as e:
        _check_error(e)

    try:
        from pydatalab.apps.tga import MassSpecBlock

        app_blocks.append(MassSpecBlock)
    except ImportError as e:
        _check_error(e)

    try:
        from pydatalab.apps.uvvis import UVVisBlock

        app_blocks.append(UVVisBlock)
    except ImportError as e:
        _check_error(e)

    try:
        from pydatalab.apps.xrd import XRDBlock

        app_blocks.append(XRDBlock)
    except ImportError as e:
        _check_error(e)

    return app_blocks


BLOCKS = COMMON_BLOCKS + load_app_blocks()
BLOCK_TYPES: dict[str, type["DataBlock"]] = {block.blocktype: block for block in BLOCKS}


def is_block_type_available(block_type: str, item_type: str | None = None) -> bool:
    """Whether an installed block type is available for creating a new block."""
    from pydatalab.config import CONFIG

    globally_available = block_type in BLOCK_TYPES and (
        CONFIG.BLOCK_TYPE_ALLOW_LIST is None or block_type in CONFIG.BLOCK_TYPE_ALLOW_LIST
    )
    if not globally_available or item_type is None:
        return globally_available

    from pydatalab.models import get_item_block_type_allow_list

    item_block_type_allow_list = get_item_block_type_allow_list(item_type)
    return item_block_type_allow_list is None or block_type in item_block_type_allow_list


def warn_for_unknown_block_types() -> None:
    """Warn about configured block types that were not registered at startup."""
    from pydatalab.config import CONFIG
    from pydatalab.logger import LOGGER

    if CONFIG.BLOCK_TYPE_ALLOW_LIST is not None:
        unknown_block_types = sorted(set(CONFIG.BLOCK_TYPE_ALLOW_LIST) - BLOCK_TYPES.keys())
        if unknown_block_types:
            LOGGER.warning(
                "Ignoring unknown block types in BLOCK_TYPE_ALLOW_LIST: %s",
                ", ".join(unknown_block_types),
            )

    item_type_allow_list = CONFIG.ITEM_TYPE_ALLOW_LIST
    if item_type_allow_list is None:
        return

    for entry in item_type_allow_list:
        if entry.block_type_allow_list is None:
            continue
        unknown_block_types = sorted(set(entry.block_type_allow_list) - BLOCK_TYPES.keys())
        if unknown_block_types:
            LOGGER.warning(
                "Ignoring unknown block types for item type %r in ITEM_TYPE_ALLOW_LIST: %s",
                entry.type,
                ", ".join(unknown_block_types),
            )


def load_block_plugins():
    """Search through any registered entrypoints at 'pydatalab.apps.plugins'
    and load them as DataBlock subclasses.
    """
    from importlib.metadata import entry_points

    from pydatalab.blocks.base import DataBlock

    block_plugins: dict[str, type[DataBlock]] = {}
    for entry_point in entry_points(group="pydatalab.apps.plugins"):
        # Plugins may not yet be migrated to pydantic v2, so tolerate the v2
        # deprecation warnings their models emit at import time (e.g. extra `Field`
        # kwargs like `datalab_exclude_*`) rather than letting them error out plugin
        # loading. datalab's own deprecations are still surfaced as errors.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", PydanticDeprecatedSince20)
            block = entry_point.load()

        if not issubclass(block, DataBlock):
            raise ValueError(f"Plugin {block} must be a subclass of DataBlock")

        block_plugins[block.blocktype] = block

        if block.blocktype not in BLOCK_TYPES:
            BLOCK_TYPES[block.blocktype] = block
            BLOCKS.append(block)

    return block_plugins


load_block_plugins()


def load_block_extensions():
    """Search through any registered entry points at 'pydatalab.block_extensions' and
    register them as extensions of existing block types.

    Must run after all blocks have been loaded, so that plugins can also extend blocks
    from other plugins.
    """
    from importlib.metadata import entry_points

    from pydatalab.blocks.extensions import register_block_extension
    from pydatalab.logger import LOGGER

    extensions = []
    for entry_point in entry_points(group="pydatalab.block_extensions"):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", PydanticDeprecatedSince20)
            extension = entry_point.load()

        register_block_extension(extension)
        if extension.blocktype not in BLOCK_TYPES:
            LOGGER.warning(
                "Block extension %r extends block type %r, which is not installed",
                extension.name,
                extension.blocktype,
            )
        extensions.append(extension)

    return extensions


load_block_extensions()
# Run once the registry is complete, so this applies wherever blocks are loaded
# (app, workers, CLI) without changing the startup order of `create_app`
warn_for_unknown_block_types()


def load_item_plugins():
    """Search through any registered entry points at 'pydatalab.item_types' and
    register them as custom `Item` subclasses, making them available through the
    generic item endpoints and at `/info/types`.

    Each entry point must resolve to a concrete `Item` subclass declaring its
    own unique `type` literal; `register_item_model` enforces this and mutates
    the global `ITEM_MODELS`/`ITEM_SCHEMAS` registries in place.
    """
    from importlib.metadata import entry_points

    from pydatalab.models import register_item_model

    item_plugins = []
    for entry_point in entry_points(group="pydatalab.item_types"):
        # As with block plugins, tolerate the pydantic v2 deprecation warnings
        # emitted at import time by plugins that have not yet migrated.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", PydanticDeprecatedSince20)
            model = entry_point.load()

        register_item_model(model)
        item_plugins.append(model)

    return item_plugins


load_item_plugins()
