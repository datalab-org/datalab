from enum import Enum
from typing import Literal

from pydantic import (
    Field,
    field_validator,
    model_validator,
)

from pydatalab.models.items import Item
from pydatalab.models.utils import CellStatus, Constituent

# Conversion factor from nominal_capacity_unit to the base unit (mAh). Single source of
# truth: used by `set_nominal_capacity`, so any downstream consumer normalizes
# consistently regardless of which unit is currently selected on a given item.
NOMINAL_CAPACITY_TO_MAH = {"mAh": 1, "Ah": 1e3}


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

    theoretical_capacity: float | None = None
    """The theoretical specific capacity of the active material, in mAh/g."""

    nominal_capacity_unit: Literal["mAh", "Ah"] = "mAh"
    """The unit that `nominal_capacity` is given in."""

    nominal_capacity: float | None = None
    """The nominal capacity of the cell. Computed as `theoretical_capacity *
    characteristic_mass` unless `nominal_capacity_manual` is set, in which case the
    user-supplied value is kept as-is. See `set_nominal_capacity`."""

    nominal_capacity_manual: bool = False
    """Whether `nominal_capacity` was entered directly by a user rather than computed
    from `theoretical_capacity` and `characteristic_mass`. When set, `set_nominal_capacity`
    will not overwrite `nominal_capacity`/`nominal_capacity_mah` on save."""

    nominal_capacity_mah: float | None = None
    """`nominal_capacity` normalized to mAh, regardless of the unit currently selected
    on this item (`nominal_capacity_unit`). Prefer this field over `nominal_capacity`
    whenever comparing or aggregating across cells, since `nominal_capacity_unit` can
    differ from item to item."""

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

    @model_validator(mode="after")
    def set_nominal_capacity(self):
        if self.nominal_capacity_manual:
            # Trust the user-supplied value; just normalize it to mAh for comparison
            # across items with different `nominal_capacity_unit`.
            if self.nominal_capacity is None:
                self.nominal_capacity_mah = None
            else:
                self.nominal_capacity_mah = (
                    self.nominal_capacity * NOMINAL_CAPACITY_TO_MAH[self.nominal_capacity_unit]
                )
            return self

        if self.theoretical_capacity is None or self.characteristic_mass is None:
            self.nominal_capacity_mah = None
            return self

        # theoretical_capacity is in mAh/g; characteristic_mass is in mg (divide by
        # 1000 to get grams).
        nominal_capacity_mah = self.theoretical_capacity * self.characteristic_mass / 1000

        self.nominal_capacity_mah = nominal_capacity_mah
        self.nominal_capacity = (
            nominal_capacity_mah / NOMINAL_CAPACITY_TO_MAH[self.nominal_capacity_unit]
        )
        return self
