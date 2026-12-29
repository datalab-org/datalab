from enum import Enum
from typing import Literal

from pydantic import (
    Field,
    field_validator,
)

from pydatalab.models.items import Item
from pydatalab.models.utils import CellStatus, Constituent


class CellComponent(Constituent): ...


class CellFormat(str, Enum):
    coin = "coin"
    pouch = "pouch"
    in_situ_xrd = "in situ (XRD)"
    in_situ_nmr = "in situ (NMR)"
    in_situ_squid = "in situ (SQUID)"
    in_situ_optical = "in situ (optical)"
    swagelok = "swagelok"
    cylindrical = "cylindrical"
    other = "other"


class Cell(Item):
    """A model for representing electrochemical cells.

    A cell is an electrochemical device assembled from other items, recording its
    components and the format it was built in.
    """

    type: Literal["cells"] = "cells"

    cell_format: CellFormat | None = None
    """The form factor of the cell, e.g., coin, pouch, in situ or otherwise."""

    cell_format_description: str | None = None
    """Additional human-readable description of the cell form factor, e.g., 18650, AMPIX, CAMPIX"""

    cell_preparation_description: str | None = None
    """Description of how the cell was prepared."""

    characteristic_mass: float | None = None
    """The characteristic mass of the cell in milligrams. Can be used to normalize capacities."""

    characteristic_chemical_formula: str | None = Field(
        None, json_schema_extra={"datalab_include_field_in_summary": True}
    )
    """The chemical formula of the active material. Can be used to calculated molar mass in g/mol for normalizing capacities."""

    characteristic_molar_mass: float | None = None
    """The molar mass of the active material, in g/mol. Will be inferred from the chemical formula, or can be supplied if it cannot be supplied"""

    positive_electrode: list[CellComponent] = Field(
        default_factory=list,
        json_schema_extra={
            "datalab_relationship": {"relation": "is_part_of", "description": "Is a constituent of"}
        },
    )
    """The components of the positive electrode (cathode) of the cell."""

    negative_electrode: list[CellComponent] = Field(
        default_factory=list,
        json_schema_extra={
            "datalab_relationship": {"relation": "is_part_of", "description": "Is a constituent of"}
        },
    )
    """The components of the negative electrode (anode) of the cell."""

    electrolyte: list[CellComponent] = Field(
        default_factory=list,
        json_schema_extra={
            "datalab_relationship": {"relation": "is_part_of", "description": "Is a constituent of"}
        },
    )
    """The components of the electrolyte of the cell."""

    active_ion: str | None = None
    """The active ion species."""

    active_ion_charge: float = 1
    """The charge of the active ion species."""

    status: CellStatus = Field(
        default=CellStatus.ACTIVE,
        json_schema_extra={"datalab_include_field_in_summary": True},
    )
    """The status of the cells, indicating its current state."""

    theoretical_capacity: float | None = Field(
        None,
        json_schema_extra={
            "datalab_quantity": {
                "canonical_unit": "mAh/g",
                "display_units": {"mAh/g": {"scale": 1.0}},
            },
        },
    )
    """The theoretical specific capacity of the active material, in mAh/g. This is an upper
    limit for the material, rather than the practical capacity used to rate a cell."""

    nominal_capacity: float | None = Field(
        None,
        json_schema_extra={
            "datalab_quantity": {
                "canonical_unit": "mAh",
                "display_units": {"mAh": {"scale": 1.0}, "Ah": {"scale": 1000.0}},
            },
        },
    )
    """The rated or design capacity of the cell, in mAh, which defines its 1C rate. Never inferred
    from the theoretical capacity, which can be much higher than the capacity in practice."""

    @field_validator("characteristic_molar_mass", mode="before")
    @classmethod
    def set_molar_mass(cls, v, info):
        from periodictable import formula

        if not v and hasattr(info, "data") and info.data:
            chemical_formula = info.data.get("characteristic_chemical_formula")
            if chemical_formula:
                try:
                    return formula(chemical_formula).mass
                except Exception:
                    return None
        return v
