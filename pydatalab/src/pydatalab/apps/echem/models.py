from pydantic import Field

from pydatalab.models.blocks import DataBlockResponse


class CycleModel(DataBlockResponse):
    bdf_url: str | None = Field(default=None, json_schema_extra={"datalab_exclude_from_load": True})
    """The API path of the exported BDF file. Only ever set by the block itself."""
