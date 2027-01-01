import re

import pytest

from pydatalab.blocks.base import (
    DataBlock,
    generate_js_callback_single_float_parameter,
    generate_random_id,
    js_string_literal,
)
from pydatalab.models.blocks import DataBlockResponse
from pydatalab.models.utils import NEW_BLOCK_ID_REGEX, is_valid_block_id

MALICIOUS_BLOCK_IDS = [
    "probe' + (window[\"__datalab_blockid_probe\"]=1337) + '",
    'probe" + alert(1) + "',
    "probe\\",
    "probe</script><script>alert(1)</script>",
    "probe\nalert(1)",
    "probe\n",
    "probe\u2028alert(1)",
    "$where",
    "blocks.evil",
    "",
    "a" * 65,
    "probé",
]


def test_base_block():
    block = DataBlock(item_id="test-id")
    test_event = {"event_name": "null_event", "kwargs": {"a": 1, "b": 2, "c": 1.2, "d": "string"}}
    block.process_events(test_event)
    assert block.data["kwargs"]["a"] == 1
    assert block.data["kwargs"]["b"] == 2
    assert block.data["kwargs"]["c"] == 1.2
    assert block.data["kwargs"]["d"] == "string"


def test_process_events_ignores_events_without_event_name():
    """Malformed events without an `event_name` should be skipped rather than raising."""
    block = DataBlock(item_id="test-id")
    block.process_events({"kwargs": {"a": 1}})
    assert "errors" not in block.data


def test_callback():
    callback = generate_js_callback_single_float_parameter(
        "set_wavelength", "wavelength", block_id="test", throttled=False
    )
    assert (
        callback
        == """const block_event = new CustomEvent('block-event', {
    detail: {
        block_id: 'test',
        event_name: 'set_wavelength',
        wavelength: (cb_obj.value ?? cb_obj.text),
    }, bubbles: true
});
document.dispatchEvent(block_event);"""
    )


def test_heavy_and_server_authoritative_keys_ignored_from_web():
    """Test that large plot data and server-authoritative fields posted by a client are neither
    loaded from the request nor written to the database.

    The webapp strips these keys from `blocks_obj` before saving an item; this pins the
    server-side behaviour that makes that safe, i.e. that sending them or not produces
    an identical database document.
    """
    import copy

    from pydatalab.apps import BLOCK_TYPES

    block_type = BLOCK_TYPES["comment"]
    excluded = ("bokeh_plot_data", "b64_encoded_image", "computed", "processed", "metadata")

    web_data = {
        "block_id": "block-1",
        "blocktype": "comment",
        "item_id": "test-item",
        "title": "A comment",
        "freeform_comment": "hello",
        "bokeh_plot_data": {"large": "x" * 1000},
        "b64_encoded_image": {"1": "y" * 1000},
        "computed": {"peaks": [1, 2, 3]},
        "metadata": {"acquired": "from the web"},
    }
    stored_data = {
        "block_id": "block-1",
        "blocktype": "comment",
        "item_id": "test-item",
        "computed": {"peaks": [9, 9]},
        "metadata": {"acquired": "from the database"},
    }

    with_heavy_keys = block_type.from_web(
        copy.deepcopy(web_data), stored_data=copy.deepcopy(stored_data)
    ).to_db()

    stripped = {k: v for k, v in web_data.items() if k not in excluded}
    without_heavy_keys = block_type.from_web(
        copy.deepcopy(stripped), stored_data=copy.deepcopy(stored_data)
    ).to_db()

    assert with_heavy_keys == without_heavy_keys

    # Plot data is never stored, and the stored values of the server-authoritative
    # fields win over whatever the client sent.
    assert "bokeh_plot_data" not in with_heavy_keys
    assert "b64_encoded_image" not in with_heavy_keys
    assert with_heavy_keys["computed"] == {"peaks": [9, 9]}
    assert with_heavy_keys["metadata"] == {"acquired": "from the database"}

    # The same holds on the first save of a block, when there is no stored state.
    assert (
        block_type.from_web(copy.deepcopy(web_data), stored_data=None).to_db()
        == block_type.from_web(copy.deepcopy(stripped), stored_data=None).to_db()
    )


def test_generated_block_ids_are_valid():
    for _ in range(100):
        block_id = generate_random_id()
        assert is_valid_block_id(block_id)
        assert re.fullmatch(NEW_BLOCK_ID_REGEX, block_id)


@pytest.mark.parametrize("block_id", MALICIOUS_BLOCK_IDS)
def test_js_callback_rejects_malicious_block_ids(block_id):
    """Block IDs that could break out of the generated JS (or MongoDB field paths)
    must be rejected before any code is generated."""
    assert not is_valid_block_id(block_id)
    with pytest.raises(ValueError):
        generate_js_callback_single_float_parameter("set_wavelength", "wavelength", block_id)


@pytest.mark.parametrize(
    "event_name, parameter",
    [("set_x'", "x"), ("set_x", "x: alert(1), y"), ("", "x"), ("set_x", "1x")],
)
def test_js_callback_rejects_non_identifier_names(event_name, parameter):
    with pytest.raises(ValueError):
        generate_js_callback_single_float_parameter(event_name, parameter, "test")


@pytest.mark.parametrize("value", MALICIOUS_BLOCK_IDS + ["abc", "a b_c-1"])
def test_js_string_literal_cannot_break_out(value):
    """The encoded literal must be a single quoted string containing no characters
    that could terminate it, escape from it, or close a `<script>` element."""
    encoded = js_string_literal(value)
    assert encoded.startswith("'") and encoded.endswith("'")
    body = encoded[1:-1]
    for char in "'\"<>&\n\r\u2028\u2029`$":
        assert char not in body
    # Only `\\u` escapes are emitted, so every backslash must start one
    assert body.count("\\") == body.count("\\u")


def test_js_string_literal_leaves_safe_ids_unchanged():
    assert js_string_literal("abc123") == "'abc123'"
    assert js_string_literal("block-1_a") == "'block-1_a'"


@pytest.mark.parametrize("block_id", MALICIOUS_BLOCK_IDS)
def test_block_from_web_rejects_malicious_block_ids(block_id):
    from pydatalab.apps import BLOCK_TYPES

    with pytest.raises(ValueError):
        BLOCK_TYPES["xrd"].from_web(
            {"block_id": block_id, "blocktype": "xrd", "item_id": "test-item"}
        )


@pytest.mark.parametrize("block_id", MALICIOUS_BLOCK_IDS)
def test_block_model_rejects_malicious_block_ids(block_id):
    import pydantic

    with pytest.raises(pydantic.ValidationError):
        DataBlockResponse(block_id=block_id, blocktype="comment")
