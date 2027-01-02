# This file was edited with the assistance of an AI model and requires human review from the contributor.
from pathlib import Path

import pytest

from pydatalab.apps.xrd.models import XRDMetadata
from pydatalab.apps.xrd.utils import parse_xrdml_metadata
from pydatalab.models.mappings import available_schemas, export_mapped, import_mapped

XRD_DIR = Path(__file__).parent.parent.parent / "example_data" / "XRD"


@pytest.fixture
def lab_metadata() -> XRDMetadata:
    return XRDMetadata(**parse_xrdml_metadata(XRD_DIR / "CG20396_jdb12-1.xrdml"))


def test_xrd_schemas():
    assert available_schemas(XRDMetadata) == {"nexus", "pdcif"}


def test_pdcif_export_doublet(lab_metadata):
    cif = export_mapped(lab_metadata, "pdcif")
    assert cif["_diffrn_radiation_wavelength.id"] == ["1", "2"]
    assert cif["_diffrn_radiation_wavelength.value"] == [1.540598, 1.544426]
    assert cif["_diffrn_radiation_wavelength.wt"] == [1.0, 0.5]
    assert cif["_diffrn_radiation_wavelength.type"] == ["Cu Kα~1~", "Cu Kα~2~"]
    assert cif["_diffrn_source.target"] == "Cu"
    assert cif["_diffrn_source.voltage"] == 40.0
    assert cif["_pd_meas.scan_method"] == "cont"
    assert cif["_pd_meas.2theta_range_min"] == pytest.approx(5.00835563)
    assert cif["_pd_meas.number_of_points"] == 7181
    assert cif["_pd_meas.datetime_initiated"] == "2020-10-08T14:14:22+01:00"


def test_pdcif_export_single_wavelength():
    # e.g., synchrotron data: a single wavelength, no Kα lines
    cif = export_mapped(XRDMetadata(wavelength=0.8, temperature_K=100), "pdcif")
    assert cif == {"_diffrn_radiation_wavelength.value": 0.8, "_diffrn.ambient_temperature": 100}

    # Kβ radiation from a tube that also reports its Kα lines is not written as a doublet
    cif = export_mapped(
        XRDMetadata(wavelength=1.39225, wavelength_kalpha1=1.5406, wavelength_kalpha2=1.5444),
        "pdcif",
    )
    assert cif["_diffrn_radiation_wavelength.value"] == 1.39225


def test_pdcif_round_trip(lab_metadata):
    restored = import_mapped(XRDMetadata, "pdcif", export_mapped(lab_metadata, "pdcif"))
    for field in (
        "wavelength",
        "wavelength_kalpha1",
        "wavelength_kalpha2",
        "kalpha2_ratio",
        "anode_material",
        "tube_voltage_kV",
        "start_angle",
        "n_steps",
        "scan_start_time",
    ):
        assert getattr(restored, field) == getattr(lab_metadata, field), field


def test_pdcif_import_legacy_names():
    restored = import_mapped(
        XRDMetadata,
        "pdcif",
        {"_diffrn_radiation_wavelength": 0.82, "_pd_meas_2theta_range_min": 2.0},
    )
    assert restored.wavelength == 0.82
    assert restored.start_angle == 2.0


def test_nexus_export_and_import(lab_metadata):
    nexus = export_mapped(lab_metadata, "nexus")
    source = "/NXentry/NXinstrument/NXsource"
    assert nexus[f"{source}/k_alpha_one"] == 1.540598
    assert nexus[f"{source}/ratio_k_alphatwo_k_alphaone"] == 0.5
    assert nexus[f"{source}/xray_tube_material"] == "Cu"
    assert nexus["/NXentry/start_time"] == "2020-10-08T14:14:22+01:00"
    assert nexus["/NXentry/duration"] == 3584.0

    restored = import_mapped(XRDMetadata, "nexus", nexus)
    assert restored.model_dump(exclude_none=True) == {
        k: v
        for k, v in lab_metadata.model_dump(exclude_none=True).items()
        # Fields with no NeXus term
        if k not in {"source_format", "n_steps", "radiation_type"}
    }

    # Synchrotron wavelengths are commonly found on the beam or monochromator
    restored = import_mapped(
        XRDMetadata, "nexus", {"/NXentry/NXinstrument/NXmonochromator/wavelength": 0.826}
    )
    assert restored.wavelength == 0.826
