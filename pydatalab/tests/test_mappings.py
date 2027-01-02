# This file was edited with the assistance of an AI model and requires human review from the contributor.
from typing import Any

import pytest
from pydantic import BaseModel, Field, ValidationError

from pydatalab.models.mappings import (
    MAPPINGS_KEY,
    SchemaMapping,
    available_schemas,
    export_mapped,
    get_field_mappings,
    import_mapped,
    mappings,
)


class _Example(BaseModel):
    temperature_K: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(term="/NXentry/NXsample/temperature", units="K"),
            pdcif=SchemaMapping(
                term="_diffrn.ambient_temperature", aliases=("_diffrn_ambient_temp",)
            ),
        ),
    )
    mode: str | None = Field(
        None,
        json_schema_extra=mappings(
            pdcif=SchemaMapping(
                term="_pd_meas.scan_method",
                match="close",
                value_map={"continuous": "cont", "step": "step"},
            )
        ),
    )
    name: str | None = Field(None, json_schema_extra=mappings(nexus="/NXentry/NXsample/name"))
    unmapped: str | None = None


def test_mappings_in_json_schema():
    schema = _Example.model_json_schema()
    assert schema["properties"]["temperature_K"][MAPPINGS_KEY]["nexus"] == {
        "term": "/NXentry/NXsample/temperature",
        "units": "K",
    }
    # Plain string mappings are exact matches with no further details
    assert schema["properties"]["name"][MAPPINGS_KEY]["nexus"] == {"term": "/NXentry/NXsample/name"}
    assert MAPPINGS_KEY not in schema["properties"]["unmapped"]


def test_get_field_mappings():
    assert available_schemas(_Example) == {"nexus", "pdcif"}
    nexus = get_field_mappings(_Example, "nexus")
    assert set(nexus) == {"temperature_K", "name"}
    assert nexus["temperature_K"].units == "K"
    assert get_field_mappings(_Example, "pdcif")["mode"].match == "close"
    assert get_field_mappings(_Example, "unknown") == {}


def test_export_mapped():
    instance = _Example(
        temperature_K=300.0, mode="Continuous PSD fast", name="sample", unmapped="x"
    )
    assert export_mapped(instance, "nexus") == {
        "/NXentry/NXsample/temperature": 300.0,
        "/NXentry/NXsample/name": "sample",
    }
    assert export_mapped(instance, "pdcif") == {
        "_diffrn.ambient_temperature": 300.0,
        "_pd_meas.scan_method": "cont",
    }
    assert export_mapped(instance, "pdcif", include_close=False) == {
        "_diffrn.ambient_temperature": 300.0
    }
    # Values outside an enumerated vocabulary are not exported
    assert "_pd_meas.scan_method" not in export_mapped(_Example(mode="oscillating"), "pdcif")


def test_import_mapped():
    instance = import_mapped(
        _Example,
        "pdcif",
        {"_diffrn_ambient_temp": "295", "_pd_meas.scan_method": "step", "_unrelated": 1},
    )
    assert instance.temperature_K == 295.0
    assert instance.mode == "step"

    assert (
        import_mapped(_Example, "pdcif", {"_pd_meas.scan_method": "step"}, include_close=False).mode
        is None
    )

    with pytest.raises(ValidationError):
        import_mapped(_Example, "nexus", {"/NXentry/NXsample/temperature": "hot"})


def test_hooks():
    class _Hooked(_Example):
        def mapping_export_hook(self, schema: str, exported: dict[str, Any]) -> dict[str, Any]:
            exported["hooked"] = schema
            return exported

        @classmethod
        def mapping_import_hook(cls, schema, data, fields):
            fields["name"] = data.get("custom_name")
            return fields

    assert export_mapped(_Hooked(), "nexus") == {"hooked": "nexus"}
    assert import_mapped(_Hooked, "nexus", {"custom_name": "abc"}).name == "abc"


def test_schema_mapping_is_strict():
    with pytest.raises(ValidationError):
        SchemaMapping(term="_x", match="related")
    with pytest.raises(ValidationError):
        SchemaMapping(term="_x", unknown_field=1)
