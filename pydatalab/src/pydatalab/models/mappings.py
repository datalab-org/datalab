# This file was edited with the assistance of an AI model and requires human review from the contributor.
"""Declarative mappings between datalab model fields and terms in external schemas
(e.g., NeXus, pdCIF).

datalab models keep their own, deliberately small set of fields, but each field can
declare the term(s) it corresponds to in other schemas, alongside the field itself:

```python
class MyMetadata(BaseModel):
    temperature_K: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(term="/NXentry/NXsample/temperature", units="K"),
            pdcif="_diffrn.ambient_temperature",
        ),
    )
```

The mappings are included in the model's JSON schema (under `x-datalab-mappings`),
so they are visible to external tools, and they can be used to translate data
to and from flat `{term: value}` dictionaries with `export_mapped` and `import_mapped`.

Only one-to-one correspondences are expressed per field. Where a schema needs a
structural transformation (e.g., several fields forming a CIF loop), a model can
implement `mapping_export_hook` and/or `mapping_import_hook` to adjust the result.

"""

from collections.abc import Mapping
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, ConfigDict

__all__ = (
    "MAPPINGS_KEY",
    "SchemaMapping",
    "mappings",
    "get_field_mappings",
    "available_schemas",
    "export_mapped",
    "import_mapped",
)

MAPPINGS_KEY: str = "x-datalab-mappings"
"""The key under which mappings are stored in each field's JSON schema."""

ModelT = TypeVar("ModelT", bound=BaseModel)


class SchemaMapping(BaseModel):
    """A correspondence between a datalab model field and a term in an external schema."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    term: str
    """The term in the external schema, e.g., a CIF data name or a NeXus path in
    NXDL class notation (`/NXentry/NXinstrument/NXsource/voltage`)."""

    match: Literal["exact", "close"] = "exact"
    """How closely the term matches the field, following SKOS/SSSOM mapping predicates:
    `exact` terms are interchangeable; `close` terms are similar enough to translate
    between, but differ in scope or definition (see `note`)."""

    units: str | None = None
    """The units of the term in the external schema, in that schema's notation. Values
    are not converted: a mapping should only be declared where the units agree."""

    aliases: tuple[str, ...] = ()
    """Alternative terms that are accepted when importing, e.g., legacy CIF (DDL1)
    data names, or other locations of the same quantity in a NeXus file."""

    value_map: dict[str, str] | None = None
    """For enumerated terms, a mapping from (lowercase) datalab values to the external
    vocabulary. A value is mapped if it starts with one of the keys; values that
    cannot be mapped are not exported."""

    note: str | None = None
    """Any caveats about the correspondence."""


def mappings(**schemas: SchemaMapping | str) -> dict[str, Any]:
    """Build the `json_schema_extra` for a field from mappings keyed by schema name.

    Parameters:
        schemas: Mappings for each schema, either as a `SchemaMapping` or, for an
            exact match with no further details, just the term.

    Returns:
        A dictionary suitable for passing as a field's `json_schema_extra`.

    """
    return {
        MAPPINGS_KEY: {
            schema: (
                mapping if isinstance(mapping, SchemaMapping) else SchemaMapping(term=mapping)
            ).model_dump(exclude_defaults=True)
            for schema, mapping in schemas.items()
        }
    }


def _field_mapping_dicts(model: type[BaseModel]) -> dict[str, dict[str, dict]]:
    result: dict[str, dict[str, dict]] = {}
    for name, field in model.model_fields.items():
        extra = field.json_schema_extra
        if isinstance(extra, dict) and isinstance(extra.get(MAPPINGS_KEY), dict):
            result[name] = extra[MAPPINGS_KEY]  # type: ignore[assignment]
    return result


def get_field_mappings(model: type[BaseModel], schema: str) -> dict[str, SchemaMapping]:
    """Return the mappings declared by a model's fields for the given schema.

    Parameters:
        model: The model class.
        schema: The name of the external schema, e.g., `nexus` or `pdcif`.

    Returns:
        A dictionary from field name to its mapping, for fields that declare one.

    """
    return {
        name: SchemaMapping(**by_schema[schema])
        for name, by_schema in _field_mapping_dicts(model).items()
        if schema in by_schema
    }


def available_schemas(model: type[BaseModel]) -> set[str]:
    """Return the names of all schemas that any field of the model maps to."""
    return {schema for by_schema in _field_mapping_dicts(model).values() for schema in by_schema}


def _map_value(value: Any, value_map: dict[str, str] | None) -> Any:
    if value_map is None:
        return value
    lowered = str(value).strip().lower()
    for key, target in value_map.items():
        if lowered.startswith(key):
            return target
    return None


def export_mapped(instance: BaseModel, schema: str, include_close: bool = True) -> dict[str, Any]:
    """Translate a model instance into a flat `{term: value}` dictionary for an external schema.

    Values are taken from the instance's JSON-compatible dump (e.g., datetimes become
    ISO 8601 strings) and fields without a value are omitted. If the model defines a
    `mapping_export_hook(schema, exported)` method, it is called on the result.

    Parameters:
        instance: The model instance to translate.
        schema: The name of the external schema.
        include_close: Whether to include terms that are only a `close` match.

    Returns:
        A dictionary from external term to value.

    """
    values = instance.model_dump(mode="json")
    exported: dict[str, Any] = {}
    for name, mapping in get_field_mappings(type(instance), schema).items():
        if mapping.match != "exact" and not include_close:
            continue
        value = values.get(name)
        if value is None:
            continue
        value = _map_value(value, mapping.value_map)
        if value is None:
            continue
        exported.setdefault(mapping.term, value)

    hook = getattr(instance, "mapping_export_hook", None)
    if callable(hook):
        exported = hook(schema, exported)

    return exported


def import_mapped(
    model: type[ModelT], schema: str, data: Mapping[str, Any], include_close: bool = True
) -> ModelT:
    """Build a model instance from a flat `{term: value}` dictionary of an external schema.

    Both the primary term and any aliases of each mapping are accepted, and terms
    without a corresponding field are ignored. Enumerated values (`value_map`) are not
    translated back. If the model defines a `mapping_import_hook(schema, data, fields)`
    classmethod, it is called to adjust the fields before validation.

    Parameters:
        model: The model class to create.
        schema: The name of the external schema.
        data: A dictionary from external term to value.
        include_close: Whether to use terms that are only a `close` match.

    Returns:
        A validated instance of the model.

    """
    fields: dict[str, Any] = {}
    for name, mapping in get_field_mappings(model, schema).items():
        if mapping.match != "exact" and not include_close:
            continue
        for term in (mapping.term, *mapping.aliases):
            if data.get(term) is not None:
                fields[name] = data[term]
                break

    hook = getattr(model, "mapping_import_hook", None)
    if callable(hook):
        fields = hook(schema, data, fields)

    return model(**fields)
