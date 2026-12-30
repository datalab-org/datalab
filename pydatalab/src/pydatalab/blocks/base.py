import functools
import pprint
import random
import re
import string
import traceback
import warnings
from collections.abc import Callable, Sequence
from typing import Any

import bson

from pydatalab import __version__
from pydatalab.blocks.extensions import BLOCK_EXTENSIONS
from pydatalab.logger import LOGGER
from pydatalab.models.blocks import DataBlockResponse
from pydatalab.models.utils import validate_block_id

__all__ = (
    "generate_random_id",
    "DataBlock",
    "generate_js_callback_single_float_parameter",
    "js_string_literal",
)

_JS_IDENTIFIER_REGEX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_JS_SAFE_LITERAL_CHARS = frozenset(string.ascii_letters + string.digits + " _-")


def js_string_literal(value: str) -> str:
    """Encode a Python string as a single-quoted JavaScript string literal that is
    safe to interpolate into generated JS code, e.g., Bokeh `CustomJS` callbacks.

    Only ASCII letters, digits, spaces, `_` and `-` are emitted verbatim; every other
    character (quotes, backslashes, `<`, `>`, `&`, line terminators, non-ASCII, ...)
    is emitted as a `\\uXXXX` escape (surrogate pairs above the BMP), so the
    result can never terminate the literal or a surrounding `<script>` element.

    Prefer passing data to `CustomJS` via its `args` where possible; this
    function is for the cases where a value must be embedded in the code itself.

    """
    if not isinstance(value, str):
        raise TypeError(f"Expected a string to encode for JS, got {type(value)!r}")
    encoded: list[str] = []
    for char in value:
        if char in _JS_SAFE_LITERAL_CHARS:
            encoded.append(char)
            continue
        for code_unit in _utf16_code_units(char):
            encoded.append(f"\\u{code_unit:04x}")
    return "'" + "".join(encoded) + "'"


def _utf16_code_units(char: str) -> tuple[int, ...]:
    code_point = ord(char)
    if code_point <= 0xFFFF:
        return (code_point,)
    code_point -= 0x10000
    return (0xD800 + (code_point >> 10), 0xDC00 + (code_point & 0x3FF))


def generate_js_callback_single_float_parameter(
    event_name: str, parameter: str, block_id: str, throttled: bool = False
) -> str:
    """Generates a Bokeh JS callback that can be attached
    to a widget and used to trigger datalab block events with
    a single named parameter.

    Parameters:
        event_name: The name of the block method to call; must be a valid identifier.
        parameter: The name of the parameter to update; must be a valid identifier.
        block_id: The ID of the block to target for the event; must be a valid block ID
            (see `pydatalab.models.utils.BLOCK_ID_REGEX`).
        throttled: Whether to bind to the widget's `value` or `value_throttled`.

    Raises:
        ValueError: If any of the provided names or IDs are not in the expected format.

    """
    for name, value in (("event_name", event_name), ("parameter", parameter)):
        if not isinstance(value, str) or not _JS_IDENTIFIER_REGEX.match(value):
            raise ValueError(f"Invalid {name} {value!r}: must be a valid identifier.")

    # Validated for defence in depth; the value is also safely encoded below.
    validate_block_id(block_id)

    event_target: str = (
        "(cb_obj.value_throttled ?? cb_obj.value ?? cb_obj.text)"
        if throttled
        else "(cb_obj.value ?? cb_obj.text)"
    )

    code = f"""
const block_event = new CustomEvent('block-event', {{
    detail: {{
        block_id: {js_string_literal(block_id)},
        event_name: {js_string_literal(event_name)},
        {parameter}: {event_target},
    }}, bubbles: true
}});
document.dispatchEvent(block_event);
"""
    return code.strip()


def event(func: Callable | None = None) -> Callable:
    """Decorator to register an event with a block."""

    def decorator(f):
        @functools.wraps(f)
        def wrapper(*args, **kwargs):
            # Strip the block ID from the event if passed by the app
            kwargs.pop("block_id", None)
            return f(*args, **kwargs)

        wrapper._is_event = True
        return wrapper

    if func:
        return decorator(func)

    return decorator


class classproperty:
    """Decorator that creates a class-level property."""

    def __init__(self, method=None):
        self.method = method

    def __get__(self, instance, cls=None):
        return self.method(cls)


def generate_random_id():
    """This function generates a random 15-length string for use as an id for a datablock. It
    should be sufficiently random that there is a negligible risk of ever generating
    the same id twice, so this is a unique id that can be used as a unique database refrence
    and also can be used as id in the DOM. Note: uuid.uuid4() would do this too, but I think
    the generated ids are too long and ugly.

    The ids here are HTML id friendly, using lowercase letters and numbers. The first character
    is always a letter.
    """
    randlist = [random.choice("abcdefghijklmnopqrstuvwxyz")] + random.choices(  # noqa: S311
        "abcdefghijklmnopqrstuvwxyz0123456789", k=14
    )
    return "".join(randlist)


############################################################################################################
# Resources (base classes to be extended)
############################################################################################################


class DataBlock:
    """Base class for a data block."""

    block_db_model = DataBlockResponse

    name: str = "base"
    """The human-readable block name specifying which technique
    or file format it pertains to.
    """

    blocktype: str = "generic"
    """A short (unique) string key specifying the type of block."""

    description: str = "Generic Block"
    """A longer description outlining the purpose and capability
    of the block."""

    accepted_file_extensions: tuple[str, ...] | None
    """A list of file extensions that the block will attempt to read."""

    defaults: dict[str, Any] = {}
    """Any default values that should be set if they are not
    supplied during block init.
    """

    plot_functions: Sequence[Callable[[], None]] | None = None
    """A list of methods that will generate plots for this block."""

    multi_file: bool = False
    """Whether this block can accept multiple files as input."""

    version: str = __version__
    """The implementation version of this particular block."""

    def __init__(
        self,
        item_id: str | None = None,
        init_data: dict | None = None,
        unique_id: str | None = None,
    ):
        """Create a data block object for the given `item_id`.

        Parameters:
            item_id: The item to which the block is attached.
            init_data: A dictionary of data to initialise the block with.
            unique_id: A unique id for the block, used in the DOM and database.

        """
        if init_data is None:
            init_data = {}

        if item_id is None:
            raise RuntimeError(f"Must supply `item_id` to make {self.__class__.__name__}.")

        LOGGER.debug(
            "Creating new block '%s' associated with item_id '%s'",
            self.__class__.__name__,
            item_id,
        )
        self.block_id = (
            unique_id or generate_random_id()
        )  # this is supposed to be a unique id for use in html and the database.
        self.data = {
            "item_id": item_id,
            "blocktype": self.blocktype,
            "block_id": self.block_id,
            **self.defaults,
        }

        # convert ObjectId file_ids to string to make handling them easier when sending to and from web
        if "file_id" in self.data:
            self.data["file_id"] = str(self.data["file_id"])

        if "title" not in self.data:
            self.data["title"] = self.name
        self.data.update(
            init_data
        )  # this could overwrite blocktype and block_id. I think that's reasonable... maybe
        LOGGER.debug(
            "Initialised block %s for item ID %s",
            self.__class__.__name__,
            item_id,
        )

    def to_db(self) -> dict:
        """returns a dictionary with the data for this
        block, ready to be input into mongodb"""

        LOGGER.debug(
            "Casting block %s to database object, data: %s", self.__class__.__name__, self.data
        )
        exclude_fields: set[str] = {
            f
            for (f, s) in self.block_db_model.model_json_schema()["properties"].items()
            if s.get("datalab_exclude_from_db")
        }
        return self.block_db_model(**self.data).model_dump(
            exclude=exclude_fields,
            exclude_unset=True,
            exclude_none=True,
        )

    def get_block_file(self, file_id: str, update_if_live: bool = True) -> dict[str, Any]:
        """Look up a file attached to this block's item.

        Blocks should always use this rather than looking up files directly. A block runs as
        whoever is viewing its item, so a block that could read any file the viewer can access
        could copy files from other items into this one, where other users could see them.

        Parameters:
            file_id: The database ID of the file.
            update_if_live: Whether to first sync the file from its remote copy, if it has one.

        Raises:
            OSError: If the file is not attached to this block's item, or the current user
                cannot access it.

        Returns:
            The stored file information.

        """
        from pydatalab.file_utils import _get_item_file_info

        return _get_item_file_info(file_id, self.data["item_id"], update_if_live=update_if_live)

    def get_extension_data(self) -> dict[str, Any] | None:
        """Load the data that this block shares with its [extensions][pydatalab.blocks.extensions.BlockExtension].

        Blocks can override this to save each extension from having to parse the block's files.
        It is only called if the block has extensions, after the block's plots have been made.

        Returns:
            A dictionary of data to pass to each extension, or `None` if the block is not ready
            for its extensions to run, e.g., because it has no files yet.

        """
        return {}

    def run_extensions(self) -> list[str]:
        """Run all extensions registered for this block type, storing each result under
        the extension's name in `self.data["computed"]`.

        A failing extension does not affect the block or its other extensions. Its previous
        result is removed, as it may no longer match the block's data.

        Returns:
            Any warnings to show to the user.

        """
        extensions = BLOCK_EXTENSIONS.get(self.blocktype, [])
        if not extensions:
            return []

        messages: list[str] = []
        names = {extension.name for extension in extensions}
        previous = self.data.get("computed")
        computed = {k: v for k, v in (previous or {}).items() if k not in names}

        with warnings.catch_warnings(record=True) as captured_warnings:
            # Extension code should not fail due to the server's own warning filters
            warnings.simplefilter("default")
            try:
                extension_data = self.get_extension_data()
            except Exception as e:
                LOGGER.warning(
                    "Could not load extension data for %s", self.blocktype, exc_info=True
                )
                messages.append(f"Could not load the data needed by extensions: {e}")
                extension_data = None

            if extension_data is not None:
                for extension in extensions:
                    try:
                        result = extension.compute(self, extension_data)
                        if result:
                            # Check now that the result can be stored, as otherwise it would
                            # prevent the whole block from being saved
                            bson.encode(result)
                            computed[extension.name] = result
                    except Exception as e:
                        LOGGER.warning(
                            "Extension %r of block type %r failed",
                            extension.name,
                            self.blocktype,
                            exc_info=True,
                        )
                        messages.append(f"Extension {extension.name!r} failed: {e}")

        if computed or previous:
            self.data["computed"] = computed

        return messages + [str(w.message) for w in captured_warnings]

    def to_web(self) -> dict[str, Any]:
        """Returns a JSON serializable dictionary to render the data block on the web."""
        block_errors = []
        block_warnings = []
        if self.plot_functions:
            for plot in self.plot_functions:
                with warnings.catch_warnings(record=True) as captured_warnings:
                    try:
                        plot()
                    except Exception as e:
                        tb_list = traceback.extract_tb(e.__traceback__)
                        last = tb_list[-1]
                        block_errors.append(f"{self.__class__.__name__} raised error: {e}")
                        LOGGER.warning(
                            "Could not create plot for %s due to error at %s:%s in %s → %r:\n\t%s: %s",
                            self.__class__.__name__,
                            last.filename,
                            last.lineno,
                            last.name,
                            last.line,
                            type(e).__name__,
                            e,
                        )
                        LOGGER.debug(
                            "The full data for the errored block is:\n%s",
                            pprint.pformat(self.data),
                        )
                    finally:
                        if captured_warnings:
                            block_warnings.extend(
                                [
                                    f"{self.__class__.__name__} raised warning: {w.message}"
                                    for w in captured_warnings
                                ]
                            )

        # Opportunistically convert the data to a dict if it is already a pydantic model
        if not isinstance(self.data, dict):
            self.data = self.data.dict()

        # Run separately from the plots, so that extensions still run if plotting fails
        block_warnings.extend(
            f"{self.__class__.__name__} raised warning: {message}"
            for message in self.run_extensions()
        )

        # If the last plotting run did not raise any errors or warnings, remove any old ones
        if block_errors:
            self.data["errors"] = block_errors
        else:
            self.data.pop("errors", None)
        if block_warnings:
            self.data["warnings"] = block_warnings
        else:
            self.data.pop("warnings", None)

        return self.block_db_model(**self.data).model_dump(exclude_unset=True, exclude_none=True)

    def process_events(self, events: list[dict] | dict):
        """Handle any supported events passed to the block."""
        if isinstance(events, dict):
            events = [events]

        for event in events:
            # Match the event to any registered by the block; malformed events
            # without an `event_name` are skipped.
            if (event_name := event.pop("event_name", None)) in self.event_names:
                # Bind the method to the instance before calling
                bound_method = self.__class__.events_by_name[event_name].__get__(
                    self, self.__class__
                )
                try:
                    LOGGER.debug("Processing event %s with params %s", event_name, event)
                    bound_method(**event)
                except Exception as e:
                    LOGGER.error(
                        "Error processing event %s for block %s: %s",
                        event_name,
                        self.__class__.__name__,
                        e,
                    )
                    self.data["errors"] = [
                        f"{self.__class__.__name__}: Error processing event {event}: {e}"
                    ]

    @event()
    def null_event(self, **kwargs):
        """A null debug event that does nothing but logs its kwargs and overwrites the data dict with the args."""
        LOGGER.debug(
            "Null event received by block %s with kwargs: %s", self.__class__.__name__, kwargs
        )
        self.data["kwargs"] = kwargs["kwargs"]

    @classmethod
    def _get_events(cls) -> dict[str, Callable]:
        events = {}
        # Loop over parent classes to find events
        for c in cls.__mro__:
            for name, method in c.__dict__.items():
                if hasattr(method, "_is_event"):
                    events[name] = method

        return events

    @classproperty
    def event_names(cls) -> set[str]:
        """Return a list of event names supported by this block."""
        return set(cls.events_by_name.keys())

    @classproperty
    def events_by_name(cls) -> dict[str, Callable]:
        """Returns a dict of registered events for this block."""
        return {
            name: method
            for name, method in cls._get_events().items()
            if getattr(method, "_is_event", False)
        }

    @classmethod
    def from_web(cls, data: dict, stored_data: dict | None = None):
        """Initialise the block state from data passed via web request
        with a given item and block ID.

        Parameters:
            data: The block data to initialiaze the block with.
            stored_data: The stored database state of the block, if any,
                used to preserve server-authoritative fields that cannot
                be set from the web.

        """
        block = cls(
            item_id=data.get("item_id"),
            unique_id=validate_block_id(data.get("block_id")),
        )
        block.update_from_web(data, stored_data=stored_data)
        return block

    def update_from_web(self, data: dict, stored_data: dict | None = None):
        """Update the block with validated data received from a web request.
        Will strip any fields that are "computed" or otherwise not controllable
        by the user, restoring their stored database values where available.

        Parameters:
            data: A dictionary of data to update the block with.
            stored_data: The stored database state of the block, if any.

        """
        LOGGER.debug(
            "Updating block %s from web request",
            self.__class__.__name__,
        )
        exclude_fields: set[str] = {
            f
            for (f, s) in self.block_db_model.model_json_schema()["properties"].items()
            if s.get("datalab_exclude_from_load")
        }
        [data.pop(f, None) for f in exclude_fields]
        self.data.update(self.block_db_model(**data).model_dump(exclude_unset=True))
        # Fields stripped above (e.g., `metadata`, `computed`) are server-authoritative:
        # writable only via block events or block code, never from the web payload.
        # Without restoring them from the stored state here, the model defaults
        # materialised by `.dict()` above would overwrite them in the database on
        # every subsequent save of the block or its item.
        if stored_data:
            for field in exclude_fields:
                if field in stored_data:
                    self.data[field] = stored_data[field]
        return self
