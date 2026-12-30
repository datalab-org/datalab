import importlib.metadata
import warnings
from types import SimpleNamespace

import numpy as np
import pytest

import pydatalab.apps
from pydatalab.blocks import extensions
from pydatalab.blocks.base import DataBlock
from pydatalab.blocks.extensions import BlockExtension, register_block_extension


class ExampleBlock(DataBlock):
    blocktype = "example"
    accepted_file_extensions = ()

    def get_extension_data(self):
        return {"values": [1, 2, 3]}


class Total(BlockExtension):
    name = "total"
    blocktype = "example"

    def compute(self, block, data):
        return {"sum": sum(data["values"])}


class Broken(BlockExtension):
    name = "broken"
    blocktype = "example"

    def compute(self, block, data):
        raise RuntimeError("Something went wrong")


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    registry: dict = {}
    monkeypatch.setattr(extensions, "BLOCK_EXTENSIONS", registry)
    monkeypatch.setattr("pydatalab.blocks.base.BLOCK_EXTENSIONS", registry)
    return registry


def test_extensions_are_isolated_from_each_other():
    register_block_extension(Broken)
    register_block_extension(Total)

    # `peak_data` is the block's own result; `broken` is left over from an earlier success
    block = ExampleBlock(
        item_id="test", init_data={"computed": {"peak_data": [1], "broken": {"old": 1}}}
    )
    web_data = block.to_web()

    assert web_data["computed"] == {"peak_data": [1], "total": {"sum": 6}}
    assert "errors" not in web_data
    assert len(web_data["warnings"]) == 1
    assert "'broken' failed: Something went wrong" in web_data["warnings"][0]


def test_unstorable_result_is_dropped():
    """A result that MongoDB cannot store must not prevent the block from being saved."""

    class Unstorable(Total):
        def compute(self, block, data):
            return {"sum": np.int64(6)}

    register_block_extension(Unstorable)
    web_data = ExampleBlock(item_id="test").to_web()
    assert "computed" not in web_data
    assert "'total' failed" in web_data["warnings"][0]


def test_extension_warnings_are_shown():
    class Warns(Total):
        def compute(self, block, data):
            warnings.warn("Only an estimate")
            return super().compute(block, data)

    register_block_extension(Warns)
    web_data = ExampleBlock(item_id="test").to_web()
    assert web_data["computed"] == {"total": {"sum": 6}}
    assert "Only an estimate" in web_data["warnings"][0]


def test_failure_to_load_extension_data():
    class BrokenBlock(ExampleBlock):
        def get_extension_data(self):
            raise OSError("File not found")

    register_block_extension(Total)
    web_data = BrokenBlock(item_id="test").to_web()
    assert "errors" not in web_data
    assert "File not found" in web_data["warnings"][0]


def test_other_block_types_are_unaffected():
    register_block_extension(Total)
    assert "computed" not in DataBlock(item_id="test").to_web()


def test_registration_is_validated():
    register_block_extension(Total)
    with pytest.raises(ValueError, match="already has an extension"):
        register_block_extension(Total)

    with pytest.raises(ValueError, match="must be a subclass"):
        register_block_extension(ExampleBlock)

    for bad_name in ("a.b", "$sum", "", None):
        with pytest.raises(ValueError, match="invalid name"):
            register_block_extension(type("Bad", (Total,), {"name": bad_name}))

    with pytest.raises(ValueError, match="must set the `blocktype`"):
        register_block_extension(type("Bad", (Total,), {"blocktype": ""}))


def test_load_from_entry_points(monkeypatch, registry):
    def entry_points(*, group):
        assert group == "pydatalab.block_extensions"
        return [SimpleNamespace(load=lambda: Total)]

    monkeypatch.setattr(importlib.metadata, "entry_points", entry_points)
    assert pydatalab.apps.load_block_extensions() == [Total]
    assert [type(extension) for extension in registry["example"]] == [Total]
