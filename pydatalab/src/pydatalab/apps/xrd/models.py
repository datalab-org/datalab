# This file was edited with the assistance of an AI model and requires human review from the contributor.
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator

from pydatalab.models.blocks import DataBlockResponse
from pydatalab.models.mappings import SchemaMapping, mappings

__all__ = ("PeakInformation", "XRDMetadata", "XRDModel")


class PeakInformation(BaseModel):
    positions: list[float] | None = None
    """Peak positions in 2θ (°)."""

    intensities: list[float] | None = None
    """Peak intensities. For experimental data, these are heights above the median-filter
    baseline, normalized to the maximum of the pattern."""

    widths: list[float | None] | None = None
    """Peak full-widths at half maximum, in 2θ (°), with `None` for any that could not be determined."""

    hkls: list[tuple[int, int, int]] | None = None
    """Miller indices of the reflections, for theoretical patterns."""

    theoretical: bool = False
    """Whether these peaks were computed from a structure, rather than found in measured data."""

    manual: bool = False
    """Whether these peak positions were set manually by a user, rather than picked automatically.
    Manual peaks are preserved when the block is re-rendered."""


# NeXus terms are given as paths in NXDL class notation, so that they can be resolved
# against any file by walking groups by their `NX_class`. Fields of `NXsource`,
# `NXdetector` and `experiment_config` that are not in the base classes come from the
# (contributed) `NXxrd_pan` application definition.
_NXSOURCE = "/NXentry/NXinstrument/NXsource"
_NXDETECTOR = "/NXentry/NXinstrument/NXdetector"
_NXXRD_PAN_NOTE = "Defined in the contributed NXxrd_pan application definition."


class XRDMetadata(BaseModel):
    """Metadata describing a single powder diffraction measurement.

    All fields are optional, as different file formats record different subsets.
    Angles are given in degrees 2θ and wavelengths in Å throughout.

    Fields declare their correspondence to terms in NeXus (`nexus`) and the CIF core
    and powder dictionaries (`pdcif`, using DDLm data names with DDL1 aliases); see
    `pydatalab.models.mappings`.

    """

    model_config = ConfigDict(extra="forbid")

    source_format: str | None = None
    """The file format the metadata was read from, e.g., `xrdml`, `rasx`, `brml`, `raw`, `xye`."""

    # Radiation
    wavelength: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXSOURCE}/source_peak_wavelength",
                units="angstrom",
                aliases=(
                    "/NXentry/NXinstrument/NXbeam/incident_wavelength",
                    "/NXentry/NXinstrument/NXmonochromator/wavelength",
                    "/NXentry/NXinstrument/NXcrystal/wavelength",
                ),
                note=_NXXRD_PAN_NOTE,
            ),
            pdcif=SchemaMapping(
                term="_diffrn_radiation_wavelength.value",
                units="angstroms",
                aliases=("_diffrn_radiation_wavelength",),
                note="Exported as a loop with the Kα2 wavelength and weights where known.",
            ),
        ),
    )
    """The single wavelength (Å) used to convert 2θ to Q and d. For laboratory sources
    with a Kα doublet, this is the Kα1 wavelength."""

    wavelength_kalpha1: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXSOURCE}/k_alpha_one", units="angstrom", note=_NXXRD_PAN_NOTE
            )
        ),
    )
    """The Kα1 wavelength (Å) of the source, for characteristic tube radiation."""

    wavelength_kalpha2: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXSOURCE}/k_alpha_two", units="angstrom", note=_NXXRD_PAN_NOTE
            )
        ),
    )
    """The Kα2 wavelength (Å) of the source, for characteristic tube radiation."""

    kalpha2_ratio: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXSOURCE}/ratio_k_alphatwo_k_alphaone", note=_NXXRD_PAN_NOTE
            )
        ),
    )
    """The Kα2/Kα1 intensity ratio, as reported by the instrument."""

    wavelength_kbeta: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(term=f"{_NXSOURCE}/kbeta", units="angstrom", note=_NXXRD_PAN_NOTE)
        ),
    )
    """The Kβ wavelength (Å) of the source, for characteristic tube radiation."""

    radiation_type: str | None = Field(
        None,
        json_schema_extra=mappings(
            pdcif=SchemaMapping(
                term="_diffrn_radiation.type",
                match="close",
                aliases=("_diffrn_radiation_type",),
                note=(
                    "Deprecated in DDLm in favour of the per-wavelength "
                    "_diffrn_radiation_wavelength.type; values are as reported by the instrument."
                ),
            )
        ),
    )
    """The radiation used, as reported by the instrument, e.g., `K-Alpha` (doublet)
    or `K-Alpha 1` (monochromated)."""

    anode_material: str | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXSOURCE}/xray_tube_material",
                aliases=(f"{_NXSOURCE}/target_material",),
                note=_NXXRD_PAN_NOTE,
            ),
            pdcif=SchemaMapping(term="_diffrn_source.target", aliases=("_diffrn_source_target",)),
        ),
    )
    """The X-ray tube anode material, e.g., `Cu`, `Co`, `Mo`."""

    tube_voltage_kV: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXSOURCE}/voltage",
                units="kV",
                aliases=(f"{_NXSOURCE}/xray_tube_voltage",),
            ),
            pdcif=SchemaMapping(
                term="_diffrn_source.voltage",
                units="kilovolts",
                aliases=("_diffrn_source_voltage",),
            ),
        ),
    )
    """The generator voltage (kV)."""

    tube_current_mA: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXSOURCE}/current",
                units="mA",
                aliases=(f"{_NXSOURCE}/xray_tube_current",),
            ),
            pdcif=SchemaMapping(
                term="_diffrn_source.current",
                units="milliamperes",
                aliases=("_diffrn_source_current",),
            ),
        ),
    )
    """The generator current (mA)."""

    # Scan
    scan_type: str | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXDETECTOR}/scan_axis", match="close", note=_NXXRD_PAN_NOTE
            )
        ),
    )
    """The scan geometry, e.g., `Coupled TwoTheta/Theta`."""

    scan_mode: str | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXDETECTOR}/scan_mode", match="close", note=_NXXRD_PAN_NOTE
            ),
            pdcif=SchemaMapping(
                term="_pd_meas.scan_method",
                match="close",
                aliases=("_pd_meas_scan_method",),
                value_map={"continuous": "cont", "cont": "cont", "step": "step"},
                note="Only continuous and step scans are mapped onto the pdCIF enumeration.",
            ),
        ),
    )
    """The scan mode, e.g., `Continuous` or `Step`."""

    start_angle: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term="/NXentry/experiment_config/two_theta/start",
                units="degrees",
                note=_NXXRD_PAN_NOTE,
            ),
            pdcif=SchemaMapping(
                term="_pd_meas.2theta_range_min",
                units="degrees",
                aliases=("_pd_meas_2theta_range_min",),
            ),
        ),
    )
    """The start of the scan in 2θ (°)."""

    end_angle: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term="/NXentry/experiment_config/two_theta/end",
                units="degrees",
                note=_NXXRD_PAN_NOTE,
            ),
            pdcif=SchemaMapping(
                term="_pd_meas.2theta_range_max",
                units="degrees",
                aliases=("_pd_meas_2theta_range_max",),
            ),
        ),
    )
    """The end of the scan in 2θ (°)."""

    step_size: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term="/NXentry/experiment_config/two_theta/step",
                units="degrees",
                note=_NXXRD_PAN_NOTE,
            ),
            pdcif=SchemaMapping(
                term="_pd_meas.2theta_range_inc",
                units="degrees",
                aliases=("_pd_meas_2theta_range_inc",),
            ),
        ),
    )
    """The step size of the scan in 2θ (°)."""

    n_steps: int | None = Field(
        None,
        json_schema_extra=mappings(
            pdcif=SchemaMapping(
                term="_pd_meas.number_of_points", aliases=("_pd_meas_number_of_points",)
            )
        ),
    )
    """The number of measured points."""

    time_per_step_s: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXDETECTOR}/count_time",
                match="close",
                units="s",
                aliases=(f"{_NXDETECTOR}/integration_time",),
                note="NXdetector/count_time is the elapsed counting time per frame.",
            ),
            pdcif=SchemaMapping(
                term="_pd_meas_overall.step_count_time",
                match="close",
                units="seconds",
                aliases=("_pd_meas_step_count_time",),
                note=(
                    "Instruments report this inconsistently for position-sensitive detectors "
                    "(nominal vs. effective counting time)."
                ),
            ),
        ),
    )
    """The counting time per step (s), as reported by the instrument. For position-sensitive
    detectors this is often the effective counting time across the detector."""

    scan_speed_deg_per_min: float | None = None
    """The scan speed (° 2θ/min), for continuous scans."""

    scan_start_time: datetime | None = Field(
        None,
        json_schema_extra=mappings(
            nexus="/NXentry/start_time",
            pdcif=SchemaMapping(
                term="_pd_meas.datetime_initiated", aliases=("_pd_meas_datetime_initiated",)
            ),
        ),
    )
    """When the scan started."""

    scan_end_time: datetime | None = Field(
        None, json_schema_extra=mappings(nexus="/NXentry/end_time")
    )
    """When the scan finished."""

    scan_duration_s: float | None = Field(
        None,
        json_schema_extra=mappings(nexus=SchemaMapping(term="/NXentry/duration", units="s")),
    )
    """The total duration of the scan (s)."""

    # Instrument, sample and environment
    instrument: str | None = Field(
        None,
        json_schema_extra=mappings(
            nexus="/NXentry/NXinstrument/name",
            pdcif=SchemaMapping(
                term="_diffrn_measurement.device_make",
                match="close",
                aliases=("_diffrn_measurement_device_type",),
                note="pdCIF expects the make and model of the diffractometer.",
            ),
        ),
    )
    """The diffractometer or beamline name."""

    detector: str | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=f"{_NXDETECTOR}/description",
            pdcif=SchemaMapping(
                term="_diffrn_detector.make",
                match="close",
                aliases=("_diffrn_detector_type",),
            ),
        ),
    )
    """The detector name."""

    goniometer_radius_mm: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term=f"{_NXDETECTOR}/distance",
                match="close",
                units="mm",
                note="Equal to the goniometer radius for Bragg-Brentano geometry.",
            ),
            pdcif=SchemaMapping(
                term="_pd_instr.dist_spec_detc",
                match="close",
                units="millimetres",
                aliases=("_pd_instr_dist_spec/detc",),
                note="Equal to the goniometer radius for Bragg-Brentano geometry.",
            ),
        ),
    )
    """The goniometer radius (mm)."""

    temperature_K: float | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(term="/NXentry/NXsample/temperature", units="K"),
            pdcif=SchemaMapping(
                term="_diffrn.ambient_temperature",
                units="kelvins",
                aliases=("_diffrn_ambient_temperature", "_diffrn_ambient_temp"),
            ),
        ),
    )
    """The sample temperature (K), where recorded."""

    operator: str | None = Field(
        None,
        json_schema_extra=mappings(
            nexus="/NXentry/NXuser/name",
            pdcif=SchemaMapping(
                term="_pd_meas_info_author.name", aliases=("_pd_meas_info_author_name",)
            ),
        ),
    )
    """The operator or user recorded in the file."""

    sample_name: str | None = Field(
        None,
        json_schema_extra=mappings(
            nexus=SchemaMapping(
                term="/NXentry/NXsample/name", aliases=("/NXentry/NXsample/sample_name",)
            ),
            pdcif=SchemaMapping(
                term="_pd_spec.id",
                match="close",
                note="pdCIF specimen identifiers must be unique within a data set.",
            ),
        ),
    )
    """The sample name recorded in the file."""

    @model_validator(mode="after")
    def _default_wavelength_to_kalpha1(self) -> "XRDMetadata":
        """Parsers only need to record the lines reported in the file; the single
        wavelength used for conversions falls back to Kα1 when not given explicitly."""
        if self.wavelength is None and self.wavelength_kalpha1 is not None:
            self.wavelength = self.wavelength_kalpha1
        return self

    @field_serializer("scan_start_time", "scan_end_time")
    def _serialize_datetime(self, value: datetime | None) -> str | None:
        return value.isoformat() if value is not None else None

    def mapping_export_hook(self, schema: str, exported: dict[str, Any]) -> dict[str, Any]:
        """Write the CIF wavelength loop: CIF has no Kα1/Kα2 fields, but lists each
        wavelength of the source with a relative weight and a description."""
        if schema != "pdcif":
            return exported

        is_doublet = (
            self.wavelength_kalpha1 is not None
            and self.wavelength_kalpha2 is not None
            and (self.wavelength is None or abs(self.wavelength - self.wavelength_kalpha1) < 1e-9)
        )
        if is_doublet:
            prefix = f"{self.anode_material} " if self.anode_material else ""
            exported["_diffrn_radiation_wavelength.id"] = ["1", "2"]
            exported["_diffrn_radiation_wavelength.value"] = [
                self.wavelength_kalpha1,
                self.wavelength_kalpha2,
            ]
            exported["_diffrn_radiation_wavelength.type"] = [f"{prefix}Kα~1~", f"{prefix}Kα~2~"]
            if self.kalpha2_ratio is not None:
                exported["_diffrn_radiation_wavelength.wt"] = [1.0, self.kalpha2_ratio]

        return exported

    @classmethod
    def mapping_import_hook(
        cls, schema: str, data: Mapping[str, Any], fields: dict[str, Any]
    ) -> dict[str, Any]:
        """Read a CIF wavelength loop of two wavelengths as a Kα1/Kα2 doublet."""
        if schema != "pdcif":
            return fields

        values = fields.get("wavelength")
        if isinstance(values, (list, tuple)):
            fields["wavelength"] = values[0] if values else None
            if len(values) == 2:
                fields["wavelength_kalpha1"], fields["wavelength_kalpha2"] = values
                weights = data.get("_diffrn_radiation_wavelength.wt") or data.get(
                    "_diffrn_radiation_wavelength_wt"
                )
                if isinstance(weights, (list, tuple)) and len(weights) == 2 and weights[0]:
                    fields["kalpha2_ratio"] = float(weights[1]) / float(weights[0])

        return fields


class XRDModel(DataBlockResponse):
    """The stored state of an XRD block."""

    wavelength: float | None = None
    """The wavelength (Å) set on the block. If left at the default (Cu Kα1), the wavelength
    read from each file is used where available."""

    metadata: dict[str, XRDMetadata] | None = Field(  # type: ignore[assignment]
        default=None, json_schema_extra={"datalab_exclude_from_load": True}
    )
    """Measurement metadata read from each file, keyed by filename."""
