# This file was edited with the assistance of an AI model and requires human review from the contributor.
import os
import shutil
from pathlib import Path

import numpy as np
import pytest

from pydatalab.apps.xrd.blocks import CACHE_SUFFIX, XRDBlock
from pydatalab.apps.xrd.models import XRDMetadata, XRDModel
from pydatalab.apps.xrd.utils import (
    bruker_raw_metadata,
    parse_bruker_brml_metadata,
    parse_bruker_raw,
    parse_rasx_metadata,
    parse_text_header_metadata,
    parse_xrdml_metadata,
)

XRD_DATA_FILES = list((Path(__file__).parent.parent.parent / "example_data" / "XRD").glob("*"))


@pytest.mark.parametrize("f", XRD_DATA_FILES)
def test_load(f):
    if f.suffix in XRDBlock.accepted_file_extensions:
        df, y_options, metadata = XRDBlock.load_pattern(f)
        assert all(y in df.columns for y in y_options)


def test_event():
    block = XRDBlock(item_id="test-id")
    assert block.data["wavelength"] == 1.54060
    block.process_events({"event_name": "set_wavelength", "wavelength": 1.0})
    assert block.data["wavelength"] == 1.0
    block.process_events({"event_name": "set_wavelength", "wavelength": None})
    assert block.data["wavelength"] == 1.54060
    block.process_events({"event_name": "set_wavelength", "wavelength": -1.0})
    assert len(block.data["errors"]) == 1
    assert block.data["wavelength"] == 1.54060


@pytest.mark.parametrize("f", XRD_DATA_FILES)
def test_single_plots(f):
    if f.suffix in XRDBlock.accepted_file_extensions:
        block = XRDBlock(item_id="test")
        block.generate_xrd_plot(f)
        assert block.data["bokeh_plot_data"]


@pytest.mark.parametrize("missing_steps", [1, 25, 250, 1000])
def test_truncated_bruker_raw(tmp_path, missing_steps):
    """An incomplete .raw file (e.g., mid-measurement) should still parse,
    padding the missing intensities with NaN and warning about the partial read."""
    raw_file = next(f for f in XRD_DATA_FILES if f.suffix == ".raw")
    full_df, full_metadata = parse_bruker_raw(raw_file)
    nsteps = int(full_metadata["Nsteps"])

    truncated_file = tmp_path / raw_file.name
    truncated_file.write_bytes(raw_file.read_bytes()[: -4 * missing_steps])

    read_steps = nsteps - missing_steps
    with pytest.warns(
        UserWarning, match=f"could only read {read_steps} of {nsteps} expected steps"
    ):
        df, metadata = parse_bruker_raw(truncated_file)

    assert int(metadata["Nsteps"]) == nsteps
    assert len(df) == nsteps
    assert df["twotheta"].equals(full_df["twotheta"])
    assert df["intensity"].iloc[:read_steps].equals(full_df["intensity"].iloc[:read_steps])
    assert df["intensity"].iloc[read_steps:].isna().all()


XRD_DIR = Path(__file__).parent.parent.parent / "example_data" / "XRD"


@pytest.mark.parametrize(
    "filename, parser, expected",
    [
        (
            "CG20396_jdb12-1.xrdml",
            parse_xrdml_metadata,
            {
                "wavelength_kalpha1": 1.540598,
                "wavelength_kalpha2": 1.544426,
                "kalpha2_ratio": 0.5,
                "anode_material": "Cu",
                "instrument": "EMPYREAN",
                "time_per_step_s": 62.23,
                "scan_duration_s": 3584.0,
            },
        ),
        (
            "JO_KL_16_ZF_3_60deg_0.02step_12degpermin_001.rasx",
            parse_rasx_metadata,
            {
                "wavelength_kalpha1": 1.540593,
                "wavelength_kalpha2": 1.544414,
                "anode_material": "Cu",
                "step_size": 0.02,
                "scan_speed_deg_per_min": 12.0,
                "n_steps": 2851,
            },
        ),
        (
            "TiOF.brml",
            parse_bruker_brml_metadata,
            {
                "wavelength_kalpha1": 1.5406,
                "wavelength_kalpha2": 1.54439,
                "kalpha2_ratio": 0.5,
                "anode_material": "Cu",
                "goniometer_radius_mm": 141.0,
                "n_steps": 2469,
            },
        ),
    ],
)
def test_file_metadata(filename, parser, expected):
    metadata = XRDMetadata(**parser(XRD_DIR / filename))
    for key, value in expected.items():
        assert getattr(metadata, key) == pytest.approx(value), key
    # The single wavelength defaults to Kα1 when the file reports a doublet
    assert metadata.wavelength == metadata.wavelength_kalpha1


def test_bruker_raw_metadata():
    _, raw_metadata = parse_bruker_raw(XRD_DIR / "TiO2.raw")
    metadata = XRDMetadata(**bruker_raw_metadata(raw_metadata))
    assert metadata.wavelength == pytest.approx(1.5406)
    assert metadata.wavelength_kalpha2 == pytest.approx(1.54439)
    assert metadata.kalpha2_ratio == pytest.approx(0.5)
    assert metadata.anode_material == "Cu"
    assert metadata.n_steps == 1647
    assert metadata.time_per_step_s == pytest.approx(0.0779)


def test_text_header_metadata():
    header = (XRD_DIR / "example_bmb.xye").read_text().split("*/")[0]
    metadata = XRDMetadata(**parse_text_header_metadata(header, "xye"))
    assert metadata.wavelength == pytest.approx(0.414581)
    assert metadata.temperature_K == pytest.approx(300.03)
    assert metadata.time_per_step_s == pytest.approx(0.1)

    eva = (XRD_DIR / "example_evadiffract.xy").read_text().splitlines()[0]
    metadata = XRDMetadata(**parse_text_header_metadata(eva, "xy"))
    assert metadata.anode_material == "Cu"
    assert metadata.wavelength is None


def test_metadata_wavelength_validator():
    assert XRDMetadata(wavelength_kalpha1=1.54).wavelength == 1.54
    # An explicit wavelength (e.g., synchrotron, or Kβ radiation) is not overwritten
    assert XRDMetadata(wavelength=0.8, wavelength_kalpha1=1.54).wavelength == 0.8
    assert XRDMetadata().wavelength is None


def test_legacy_block_data_still_valid():
    """Blocks stored before metadata/peak editing existed should load and serialize unchanged."""
    legacy = {
        "blocktype": "xrd",
        "block_id": "abcdefghij12345",
        "item_id": "test",
        "file_id": "6123456789abcdef01234567",
        "wavelength": 1.5406,
        "computed": {"peak_data": {"some_file": {"positions": [10.0], "theoretical": True}}},
    }
    model = XRDModel(**legacy)
    assert model.wavelength == 1.5406
    assert model.metadata is None
    block = XRDBlock(item_id="test", init_data=legacy)
    assert block.to_db()["wavelength"] == 1.5406


def test_wavelength_precedence():
    xrdml = XRD_DIR / "CG20396_jdb12-1.xrdml"
    xy = XRD_DIR / "example_ocx.xy"

    # The file's own wavelength is used when none is passed...
    df, _, _ = XRDBlock.load_pattern(xrdml)
    assert df.attrs["wavelength_used"] == pytest.approx(1.540598)
    assert df.attrs["metadata"]["anode_material"] == "Cu"

    # ...but an explicit wavelength takes precedence
    df, _, _ = XRDBlock.load_pattern(xrdml, wavelength=0.5)
    assert df.attrs["wavelength_used"] == 0.5
    q = 4 * np.pi / 0.5 * np.sin(np.deg2rad(df["2θ (°)"].iloc[100]) / 2)
    assert df["Q (Å⁻¹)"].iloc[100] == pytest.approx(q)

    # Files without a wavelength use the fallback, or skip Q/d without one (as before)
    df, _, _ = XRDBlock.load_pattern(xy, fallback_wavelength=1.0)
    assert df.attrs["wavelength_used"] == 1.0
    df, _, _ = XRDBlock.load_pattern(xy)
    assert "Q (Å⁻¹)" not in df.columns


def test_block_wavelength_overrides_file():
    raw = XRD_DIR / "TiO2.raw"
    block = XRDBlock(item_id="test")
    block.generate_xrd_plot(raw)
    assert block.data["metadata"]["TiO2.raw"]["wavelength"] == pytest.approx(1.5406)

    # A user-set wavelength now applies to files that record their own
    block.process_events({"event_name": "set_wavelength", "wavelength": 0.7})
    block.generate_xrd_plot(raw)
    assert block.data["bokeh_plot_data"]
    df, _, _ = XRDBlock.load_pattern(raw, wavelength=block._user_wavelength())
    assert df.attrs["wavelength_used"] == 0.7


def test_counts_retained_and_rebinned():
    df, y_options, _ = XRDBlock.load_pattern(XRD_DIR / "example_bmb.xye")
    assert "counts" in y_options and "intensity" in y_options
    # 0.001° sampling is rebinned onto a 0.01° grid, mapped back onto the original points
    assert len(df) == len(df["counts"])
    assert not df["counts"].equals(df["intensity"])
    assert df["intensity"].nunique() < df["counts"].nunique()

    df, _, _ = XRDBlock.load_pattern(XRD_DIR / "example_bmb.xye", target_resolution=None)
    assert df["counts"].equals(df["intensity"])


def test_cache(tmp_path):
    source = tmp_path / "pattern.xrdml"
    shutil.copy(XRD_DIR / "CG20396_jdb12-1.xrdml", source)
    cache_path = XRDBlock.cache_path_for(source)
    assert cache_path.name == f"pattern{CACHE_SUFFIX}"

    df, _, _ = XRDBlock.load_pattern(source, cache_path=cache_path)
    assert cache_path.exists()

    # Second load is served from the cache, even if the source becomes unreadable
    source_bytes = source.read_bytes()
    source.write_text("not an xrdml file")
    os.utime(source, (0, 0))
    cached_df, _, _ = XRDBlock.load_pattern(source, cache_path=cache_path)
    assert cached_df["counts"].equals(df["counts"])
    assert cached_df.attrs["metadata"] == df.attrs["metadata"]

    # A newer source file invalidates the cache
    source.write_bytes(source_bytes[:-100] + b"")
    os.utime(cache_path, (0, 0))
    with pytest.raises(Exception):
        XRDBlock.load_pattern(source, cache_path=cache_path)


def test_cif_cache_keyed_on_wavelength(tmp_path):
    source = tmp_path / "structure.cif"
    shutil.copy(XRD_DIR / "cod_9004112.cif", source)
    cache_path = XRDBlock.cache_path_for(source)

    df_cu, _, peaks_cu = XRDBlock.load_pattern(source, wavelength=1.5406, cache_path=cache_path)
    df_mo, _, peaks_mo = XRDBlock.load_pattern(source, wavelength=0.7107, cache_path=cache_path)
    assert peaks_cu["theoretical"] and peaks_mo["theoretical"]
    assert peaks_cu["positions"][0] != pytest.approx(peaks_mo["positions"][0])
    # 0.01° simulation grid over 5-90°
    assert np.median(np.diff(df_cu["2θ (°)"])) == pytest.approx(0.01)
    assert df_cu["2θ (°)"].max() == pytest.approx(90, abs=0.1)


def test_automatic_peaks_and_metadata():
    f = XRD_DIR / "HL1-2_5-90_60min.xrdml"
    block = XRDBlock(item_id="test")
    block.generate_xrd_plot(f)

    peaks = block.data["computed"]["peak_data"][str(f)]
    assert not peaks["manual"] and not peaks["theoretical"]
    assert len(peaks["positions"]) > 0
    assert len(peaks["positions"]) == len(peaks["intensities"]) == len(peaks["widths"])
    assert all(w is None or w > 0 for w in peaks["widths"])

    metadata = block.data["metadata"][f.name]
    assert metadata["anode_material"] == "Cu"
    assert metadata["scan_start_time"].startswith("2024-03-08T11:13:20")

    # The stored block validates against the model, and the plot includes the peak editor
    XRDModel(**block.to_db())
    plot = str(block.data["bokeh_plot_data"])
    assert "markers_0" in plot
    assert "set_manual_peaks" in plot


def test_manual_peak_events():
    f = XRD_DIR / "HL1-2_5-90_60min.xrdml"
    key = str(f)
    block = XRDBlock(item_id="test", init_data={"file_ids": [key]})
    block.generate_xrd_plot(f)
    automatic = block.data["computed"]["peak_data"][key]["positions"]

    block.process_events(
        {"event_name": "set_manual_peaks", "peaks": {key: [30.0, 20.0, 20.0, 45.123]}}
    )
    block.generate_xrd_plot(f)
    peaks = block.data["computed"]["peak_data"][key]
    assert peaks["manual"]
    assert peaks["positions"] == [20.0, 30.0, 45.123]
    assert len(peaks["intensities"]) == 3

    # Manual peaks survive re-rendering, e.g., after a wavelength change
    block.process_events({"event_name": "set_wavelength", "wavelength": 1.0})
    block.generate_xrd_plot(f)
    assert block.data["computed"]["peak_data"][key]["positions"] == [20.0, 30.0, 45.123]

    block.process_events({"event_name": "reset_peaks", "file_id": key})
    block.generate_xrd_plot(f)
    peaks = block.data["computed"]["peak_data"][key]
    assert not peaks["manual"]
    assert peaks["positions"] == automatic


def test_manual_peaks_rejects_unknown_files():
    block = XRDBlock(item_id="test", init_data={"file_ids": ["abc"]})
    block.process_events({"event_name": "set_manual_peaks", "peaks": {"not-a-file": [10.0]}})
    assert len(block.data["errors"]) == 1
    assert not (block.data.get("computed") or {}).get("peak_data")

    block = XRDBlock(item_id="test", init_data={"file_ids": ["abc"]})
    block.process_events({"event_name": "set_manual_peaks", "peaks": {"abc": ["nan"]}})
    assert len(block.data["errors"]) == 1
