# This file was edited with the assistance of an AI model and requires human review from the contributor.
import json
import os
import warnings
from pathlib import Path

import bokeh
import numpy as np
import pandas as pd
from bokeh.events import Tap
from bokeh.layouts import row
from bokeh.models import Button, CustomJS, Div, Select, Toggle
from pydantic import ValidationError
from scipy.signal import medfilt

from pydatalab.blocks.base import DataBlock, event, generate_js_callback_single_float_parameter
from pydatalab.bokeh_plots import DATALAB_BOKEH_THEME, selectable_axes_plot
from pydatalab.file_utils import get_file_info_by_id
from pydatalab.logger import LOGGER

from .models import PeakInformation, XRDMetadata, XRDModel
from .utils import (
    bruker_raw_metadata,
    compute_cif_pxrd,
    describe_peaks,
    parse_bruker_brml,
    parse_bruker_brml_metadata,
    parse_bruker_raw,
    parse_rasx_metadata,
    parse_rasx_zip,
    parse_text_header_metadata,
    parse_xrdml,
    parse_xrdml_metadata,
    pick_peaks,
)

CACHE_VERSION: int = 1
"""Bump this to invalidate all existing XRD caches, e.g., when a parser changes."""

CACHE_SUFFIX: str = "_cached.xrd.parquet"
"""Suffix of the parsed-pattern cache written alongside each source file."""

_CACHE_METADATA_KEY: bytes = b"datalab_xrd"

MAX_MANUAL_PEAKS: int = 500
"""The maximum number of manually-set peaks per pattern, to bound the size of `computed`."""

PEAK_SIGNAL_COLUMN: str = "intensity - median baseline"
"""The column of the pattern used for peak picking and for peak heights/widths."""


# Bokeh callback for adding/removing peaks by clicking on the plot while in edit mode.
# Clicking within 1% of the visible x-range of an existing peak removes it; otherwise,
# a peak is added at the local maximum of the intensity within that window.
_EDIT_PEAKS_TAP_CALLBACK = """
if (!toggle.active) { return; }
const i = pattern_select ? pattern_select.options.indexOf(pattern_select.value) : 0;
if (i < 0) { return; }
const src = pattern_sources[i];
const pk = peak_sources[i];
const xf = x_select ? x_select.value : default_x;
const x = cb_obj.x;
const xs = src.data[xf];
const ys = src.data[snap_field];
if (!xs || !ys) { return; }
const tol = Math.abs(fig.x_range.end - fig.x_range.start) * 0.01;

const new_data = {};
for (const col of Object.keys(pk.data)) { new_data[col] = Array.from(pk.data[col]); }

const peak_xs = new_data[xf] || [];
let best = -1;
let best_dist = Infinity;
for (let j = 0; j < peak_xs.length; j++) {
    const d = Math.abs(peak_xs[j] - x);
    if (d < best_dist) { best_dist = d; best = j; }
}

if (best >= 0 && best_dist < tol) {
    for (const col of Object.keys(new_data)) { new_data[col].splice(best, 1); }
} else {
    let k = -1;
    let k_dist = Infinity;
    for (let j = 0; j < xs.length; j++) {
        const d = Math.abs(xs[j] - x);
        if (d < k_dist) { k_dist = d; k = j; }
    }
    if (k < 0) { return; }
    let m = k;
    for (let j = k; j >= 0 && Math.abs(xs[j] - x) <= tol; j--) { if (ys[j] > ys[m]) { m = j; } }
    for (let j = k; j < xs.length && Math.abs(xs[j] - x) <= tol; j++) { if (ys[j] > ys[m]) { m = j; } }
    for (const col of Object.keys(new_data)) {
        new_data[col].push(src.data[col] !== undefined ? src.data[col][m] : null);
    }
}
pk.data = new_data;

const edited = new Set(toggle.tags);
edited.add(keys[i]);
toggle.tags = Array.from(edited);
save_button.disabled = false;
"""

_EDIT_PEAKS_TOGGLE_CALLBACK = """
toggle.label = toggle.active ? "Editing peaks" : "Edit peaks";
toggle.button_type = toggle.active ? "warning" : "default";
help.visible = toggle.active;
"""

_SAVE_PEAKS_CALLBACK = """
const peaks = {};
for (const key of toggle.tags) {
    const i = keys.indexOf(key);
    if (i < 0) { continue; }
    peaks[key] = Array.from(peak_sources[i].data[two_theta_field]);
}
if (Object.keys(peaks).length === 0) { return; }
document.dispatchEvent(new CustomEvent("block-event", {
    detail: { block_id: block_id, event_name: "set_manual_peaks", peaks: peaks },
    bubbles: true,
}));
"""

_RESET_PEAKS_CALLBACK = """
const i = pattern_select ? pattern_select.options.indexOf(pattern_select.value) : 0;
if (i < 0) { return; }
document.dispatchEvent(new CustomEvent("block-event", {
    detail: { block_id: block_id, event_name: "reset_peaks", file_id: keys[i] },
    bubbles: true,
}));
"""


class XRDBlock(DataBlock):
    block_db_model = XRDModel
    blocktype = "xrd"
    name = "Powder XRD"
    description = "Visualize XRD patterns and perform simple baseline corrections."
    accepted_file_extensions = (
        ".xrdml",
        ".xy",
        ".dat",
        ".xye",
        ".rasx",
        ".cif",
        ".raw",
        ".brml",
        ".asc",
    )
    multi_file = True

    defaults = {"wavelength": 1.54060}

    target_resolution: float | None = 0.01
    """Patterns sampled more finely than this (in 2θ, °) are rebinned for display."""

    peak_prominence: float = 0.05
    """The minimum prominence of automatically picked peaks, relative to the pattern maximum."""

    @property
    def plot_functions(self):
        return (self.generate_xrd_plot,)

    @event()
    def set_wavelength(self, wavelength: float | str | None):
        if isinstance(wavelength, str):
            try:
                wavelength = float(wavelength)
            except Exception:
                raise ValueError(f"Invalid value for wavelength: {wavelength}. Must be a float.")

        if wavelength is None:
            wavelength = self.defaults["wavelength"]
        elif wavelength <= 0:
            raise ValueError("Wavelength must be a positive number")

        self.data["wavelength"] = wavelength

    @event()
    def set_manual_peaks(self, peaks: dict[str, list[float]]):
        """Replace the peaks of the given files with manually chosen positions.

        Parameters:
            peaks: A mapping from file ID to a list of peak positions in 2θ (°).

        """
        if not isinstance(peaks, dict):
            raise ValueError("Manual peaks must be provided as a mapping from file ID to positions")

        allowed_keys = self._file_keys()
        computed = dict(self.data.get("computed") or {})
        peak_data = dict(computed.get("peak_data") or {})

        for key, positions in peaks.items():
            if key not in allowed_keys:
                raise ValueError(f"File {key!r} is not attached to this block")
            if not isinstance(positions, list) or len(positions) > MAX_MANUAL_PEAKS:
                raise ValueError(
                    f"Manual peaks must be a list of at most {MAX_MANUAL_PEAKS} positions"
                )
            try:
                cleaned = sorted({round(float(p), 6) for p in positions})
            except (TypeError, ValueError):
                raise ValueError(f"Invalid manual peak positions for file {key!r}")
            if not all(np.isfinite(cleaned)):
                raise ValueError(f"Invalid manual peak positions for file {key!r}")
            peak_data[key] = PeakInformation(positions=cleaned, manual=True).model_dump()

        computed["peak_data"] = peak_data
        self.data["computed"] = computed

    @event()
    def reset_peaks(self, file_id: str):
        """Discard any manual peaks for the given file, reverting to automatic peak picking."""
        computed = dict(self.data.get("computed") or {})
        peak_data = dict(computed.get("peak_data") or {})
        peak_data.pop(str(file_id), None)
        computed["peak_data"] = peak_data
        self.data["computed"] = computed

    def _file_keys(self) -> set[str]:
        file_ids = self.data.get("file_ids") or []
        if not file_ids and self.data.get("file_id"):
            file_ids = [self.data["file_id"]]
        return {str(f) for f in file_ids}

    def _user_wavelength(self) -> float | None:
        """Return the wavelength set on the block if it differs from the default,
        otherwise `None`, in which case each file's own wavelength is used where known."""
        try:
            wavelength = float(self.data.get("wavelength"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        if abs(wavelength - self.defaults["wavelength"]) < 1e-9:
            return None
        return wavelength

    @staticmethod
    def cache_path_for(location: str | Path) -> Path:
        """Return the path of the parsed-pattern cache for the given source file."""
        location = Path(location)
        return location.with_name(f"{location.stem}{CACHE_SUFFIX}")

    @classmethod
    def _read_text_pattern(cls, location: str) -> pd.DataFrame:
        columns = ["twotheta", "intensity", "error"]

        def _try_read_csv(sep: str, skiprows: int) -> pd.DataFrame | None:
            try:
                df = pd.read_csv(
                    location, sep=sep, skiprows=skiprows, dtype=np.float64, names=columns
                )
                if df.empty:
                    return None

                return df

            except (ValueError, RuntimeError):
                return None

        possible_separators = (r"\s+", ",")
        df: pd.DataFrame | None = pd.DataFrame()
        # Try to parse the file by incrementing skiprows until all lines can be cast to np.float64
        # Set arbitrary limit to avoid infinite loop; a header of >1,000 lines is unlikely to be useful
        max_skiprows: int = 1_000
        final_skiprows: int = 0
        for skiprows in range(max_skiprows):
            for sep in possible_separators:
                df = _try_read_csv(sep, skiprows)
                if df is not None and not df.empty:
                    final_skiprows = skiprows
                    break

            if df is not None and not df.empty:
                final_skiprows = skiprows
                break

        # If no valid separator/skiprows combo was found, raise an error
        else:
            raise RuntimeError(
                f"Unable to extract XRD data from file {location}; check file header for irregularities"
            )

        if df is None:
            raise RuntimeError(f"Unable to extract XRD data from file {location}")
        if final_skiprows > 0:
            with open(location) as f:
                header = "".join([next(f) for _ in range(final_skiprows)])
                df.attrs["header"] = header

        return df

    @classmethod
    def _parse_file(cls, location: str, wavelength: float) -> tuple[pd.DataFrame, dict, dict, bool]:
        """Parse a file into a raw pattern, with columns `twotheta`, `intensity` (and
        optionally `error`), alongside any metadata and peak data it contains.

        Parameters:
            location: The file location.
            wavelength: The wavelength to use when simulating patterns from structures.

        Returns:
            The pattern, a dictionary of `XRDMetadata` fields, a dictionary of
            `PeakInformation` fields and whether the pattern is theoretical.

        """
        ext = os.path.splitext(location.split("/")[-1])[-1].lower()
        LOGGER.debug("Loading XRD pattern from %s as %s", location, ext)

        theoretical = False
        peak_data: dict = {}
        metadata: dict = {}

        def _safe_metadata(func, *args) -> dict:
            # Metadata is a nice-to-have: never fail to plot a pattern because of it
            try:
                return func(*args)
            except Exception as exc:
                LOGGER.warning("Could not extract XRD metadata from %s: %s", location, exc)
                return {"source_format": ext.lstrip(".")}

        if ext == ".xrdml":
            df = parse_xrdml(location)
            metadata = _safe_metadata(parse_xrdml_metadata, location)
        elif ext == ".rasx":
            df = parse_rasx_zip(location)
            metadata = _safe_metadata(parse_rasx_metadata, location)
        elif ext == ".cif":
            df, peak_data = compute_cif_pxrd(location, wavelength=wavelength)
            metadata = {"source_format": "cif", "wavelength": wavelength}
            # Track whether this is a computed PXRD that does not need background subtraction
            theoretical = True
        elif ext == ".raw":
            df, raw_metadata = parse_bruker_raw(location)
            metadata = _safe_metadata(bruker_raw_metadata, raw_metadata)
        elif ext == ".brml":
            df = parse_bruker_brml(location)
            metadata = _safe_metadata(parse_bruker_brml_metadata, location)
        else:
            df = cls._read_text_pattern(location)
            metadata = _safe_metadata(
                parse_text_header_metadata, df.attrs.get("header"), ext.lstrip(".")
            )

        if len(df) == 0:
            raise RuntimeError(f"No compatible data found in {location}")

        metadata.setdefault("n_steps", len(df))

        return df, metadata, peak_data, theoretical

    @staticmethod
    def _validate_metadata(metadata: dict, location: str) -> dict:
        """Validate scraped metadata against `XRDMetadata`, returning a JSON-compatible dict."""
        try:
            return XRDMetadata(**metadata).model_dump(mode="json", exclude_none=True)
        except ValidationError as exc:
            LOGGER.warning("Discarding invalid XRD metadata from %s: %s", location, exc)
            return {}

    @staticmethod
    def _read_cache(
        cache_path: Path, location: str, params: dict
    ) -> tuple[pd.DataFrame, dict, dict, bool] | None:
        """Load a parsed pattern from the cache, if it exists, is newer than the source
        file and was created by this cache version with the same parameters."""
        try:
            if not cache_path.exists():
                return None
            if cache_path.stat().st_mtime < Path(location).stat().st_mtime:
                LOGGER.debug("XRD cache %s is older than its source file", cache_path)
                return None

            import pyarrow.parquet as pq

            table = pq.read_table(cache_path)
            info = json.loads((table.schema.metadata or {}).get(_CACHE_METADATA_KEY, b"{}"))
            if info.get("version") != CACHE_VERSION or info.get("params") != params:
                LOGGER.debug("XRD cache %s is stale", cache_path)
                return None

            df = table.to_pandas()
            df.attrs = {}
            if info.get("header"):
                df.attrs["header"] = info["header"]
            LOGGER.debug("Loaded XRD pattern from cache %s", cache_path)
            return df, info["metadata"], info["peak_data"], info["theoretical"]

        except Exception as exc:
            LOGGER.warning("Could not read XRD cache %s: %s", cache_path, exc)
            return None

    @staticmethod
    def _write_cache(
        cache_path: Path,
        df: pd.DataFrame,
        metadata: dict,
        peak_data: dict,
        theoretical: bool,
        params: dict,
    ) -> None:
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq

            info = {
                "version": CACHE_VERSION,
                "params": params,
                "metadata": metadata,
                "peak_data": peak_data,
                "theoretical": theoretical,
                "header": df.attrs.get("header"),
            }
            table = pa.Table.from_pandas(df, preserve_index=False)
            table = table.replace_schema_metadata(
                {**(table.schema.metadata or {}), _CACHE_METADATA_KEY: json.dumps(info).encode()}
            )
            # Write atomically so that concurrent readers never see a partial cache
            tmp_path = cache_path.with_name(cache_path.name + ".tmp")
            pq.write_table(table, tmp_path)
            os.replace(tmp_path, cache_path)
            LOGGER.debug("Wrote XRD cache %s", cache_path)
        except Exception as exc:
            LOGGER.warning("Could not write XRD cache %s: %s", cache_path, exc)

    @classmethod
    def load_pattern(
        cls,
        location: str | Path,
        wavelength: float | None = None,
        target_resolution: float | None = 0.01,
        fallback_wavelength: float | None = None,
        cache_path: str | Path | None = None,
    ) -> tuple[pd.DataFrame, list[str], dict]:
        """Load the XRD pattern at the given file location, returning
        a DataFrame with the pattern data, a list of y-axis options for plotting
        and a dictionary of peak metadata, if present.

        The measurement metadata read from the file (see `XRDMetadata`) is attached
        to the returned DataFrame as `df.attrs["metadata"]`, and the wavelength
        used for any conversion to Q and d as `df.attrs["wavelength_used"]`.

        Parameters:
            location: The file location of the XRD pattern.
            wavelength: The wavelength of the X-ray source, which overrides any
                wavelength recorded in the file.
            target_resolution: The target resolution for rebinning the data,
                set to `None` to disable rebinning, otherwise, the data will
                be rebinned to a uniform 2θ grid with this resolution if the
                average resolution is lower than this value.
            fallback_wavelength: The wavelength to use if none is passed and none is
                found in the file. If no wavelength is available at all, the pattern
                is not converted to Q and d.
            cache_path: If provided, the parsed pattern and its metadata are cached
                at this path, and reused while the cache is newer than the source file.

        """
        location = str(location)
        ext = os.path.splitext(location.split("/")[-1])[-1].lower()

        simulation_wavelength = wavelength or fallback_wavelength or cls.defaults["wavelength"]
        # Only simulated patterns depend on the wavelength at parse time
        cache_params: dict = {"wavelength": simulation_wavelength} if ext == ".cif" else {}

        cached = None
        if cache_path is not None:
            cache_path = Path(cache_path)
            cached = cls._read_cache(cache_path, location, cache_params)

        if cached is not None:
            df, metadata, peak_data, theoretical = cached
        else:
            df, metadata, peak_data, theoretical = cls._parse_file(location, simulation_wavelength)
            metadata = cls._validate_metadata(metadata, location)
            if cache_path is not None:
                cls._write_cache(cache_path, df, metadata, peak_data, theoretical, cache_params)

        header = df.attrs.get("header")

        df = df.rename(columns={"twotheta": "2θ (°)", "intensity": "counts"})

        # Always retain the raw measurement as "counts". "intensity" is the signal
        # used downstream: the rebinned data where the native sampling is finer than
        # the target resolution, otherwise the raw counts.
        df["intensity"] = df["counts"]
        if not theoretical and target_resolution is not None:
            if target_resolution <= 0:
                raise ValueError("Target resolution must be a positive number")

            average_two_theta_resolution = np.mean(np.diff(df["2θ (°)"]))
            if average_two_theta_resolution < target_resolution:
                # Logged rather than warned: block warnings are shown to users on every render
                LOGGER.info(
                    "Native 2θ sampling (%.4f°) of %s is finer than the target resolution; "
                    "rebinning onto a uniform %.4f° grid.",
                    average_two_theta_resolution,
                    location,
                    target_resolution,
                )
                two_theta = df["2θ (°)"].to_numpy()
                # Bin edges span the data range at the target resolution
                edges = np.arange(
                    two_theta.min(), two_theta.max() + target_resolution, target_resolution
                )

                # Weighted histogram rebinning: each bin holds the mean counts
                # of the input points falling within it
                bin_counts, _ = np.histogram(two_theta, bins=edges)
                weighted, _ = np.histogram(two_theta, bins=edges, weights=df["counts"].to_numpy())
                with np.errstate(invalid="ignore"):
                    binned_intensity = weighted / bin_counts

                # Map each bin's value back onto the original grid (a point's own
                # bin is never empty, so no NaNs are introduced here)
                bin_indices = np.clip(np.digitize(two_theta, edges) - 1, 0, len(bin_counts) - 1)
                df["intensity"] = binned_intensity[bin_indices]

        # An explicitly passed wavelength takes precedence over the file's own
        used_wavelength = wavelength or metadata.get("wavelength") or fallback_wavelength

        # if no wavelength (or invalid wavelength) is available, don't convert to Q and d
        if used_wavelength:
            try:
                df["Q (Å⁻¹)"] = 4 * np.pi / used_wavelength * np.sin(np.deg2rad(df["2θ (°)"]) / 2)
                df["d (Å)"] = 2 * np.pi / df["Q (Å⁻¹)"]
            except (ValueError, ZeroDivisionError):
                pass

        # Run baseline corrections but suppress numerical warnings around division by zero, sqrts and logs
        with warnings.catch_warnings():
            warnings_to_ignore = [
                (np.RankWarning, ".*Polyfit may be poorly conditioned*"),
                (RuntimeWarning, ".*invalid value encountered in sqrt*"),
                (UserWarning, ".*kernel_size exceeds volume extent*"),
                (RuntimeWarning, ".*divide by zero encountered in sqrt*"),
                (RuntimeWarning, ".*divide by zero encountered in log10*"),
                (RuntimeWarning, ".*invalid value encountered in log10*"),
                (RuntimeWarning, ".*divide by zero encountered in true_divide*"),
            ]
            for warning_type, message in warnings_to_ignore:
                warnings.filterwarnings("ignore", category=warning_type, message=message)

            # Baselines/normalisations are derived from "intensity", which is the
            # rebinned signal when rebinning occurred (smoother, on a uniform grid)
            y_option_df = cls._calc_baselines_and_normalize(
                df["2θ (°)"], df["intensity"], theoretical=theoretical
            )

        y_options = ["counts", "intensity"] + list(y_option_df.columns)

        df = pd.concat([df, y_option_df], axis=1)
        df.index.name = location.split("/")[-1] + (" (theoretical)" if theoretical else "")

        df.attrs = {}
        if header:
            df.attrs["header"] = header
        df.attrs["metadata"] = metadata
        df.attrs["theoretical"] = theoretical
        df.attrs["wavelength_used"] = float(used_wavelength) if used_wavelength else None

        return df, y_options, peak_data

    @classmethod
    def _calc_baselines_and_normalize(
        cls,
        two_thetas,
        intensity,
        polyfit_deg: int = 15,
        kernel_size: int = 101,
        theoretical: bool = False,
    ):
        df = pd.DataFrame()

        df["sqrt(intensity)"] = np.sqrt(intensity)
        df["log(intensity)"] = np.log10(intensity)
        df["normalized intensity"] = intensity / np.max(intensity)

        if not theoretical:
            polyfit_baseline = np.poly1d(
                np.polyfit(two_thetas, df["normalized intensity"], deg=polyfit_deg)
            )(two_thetas)
            df["intensity - polyfit baseline"] = df["normalized intensity"] - polyfit_baseline
            df["intensity - polyfit baseline"] /= np.max(df["intensity - polyfit baseline"])
            df[f"baseline (`numpy.polyfit`, deg={polyfit_deg})"] = polyfit_baseline / np.max(
                df["intensity - polyfit baseline"]
            )
            median_baseline = medfilt(df["normalized intensity"], kernel_size=kernel_size)
            df["intensity - median baseline"] = df["normalized intensity"] - median_baseline
            df["intensity - median baseline"] /= np.max(df["intensity - median baseline"])
            df[f"baseline (`scipy.signal.medfilt`, kernel_size={kernel_size})"] = (
                median_baseline / np.max(df["intensity - median baseline"])
            )
        else:
            df["intensity - polyfit baseline"] = df["normalized intensity"]
            df[f"baseline (`numpy.polyfit`, deg={polyfit_deg})"] = (
                0.0 * df["intensity - polyfit baseline"]
            )
            df["intensity - median baseline"] = df["normalized intensity"]
            df[f"baseline (`scipy.signal.medfilt`, kernel_size={kernel_size})"] = (
                0 * df["intensity - median baseline"]
            )

        df["normalized intensity (staggered)"] = df["normalized intensity"]

        return df

    def _collect_files(self, filenames: list[str | Path] | str | Path | None) -> list[dict]:
        """Gather the files to plot, as dicts with `location`, `key` (the file ID,
        or the path for directly passed files), `name` and `cache_path`."""
        files: list[dict] = []

        if not filenames:
            file_ids = self.data.get("file_ids") or []
            if not file_ids and self.data.get("file_id"):
                file_ids = [self.data.get("file_id")]

            for f in file_ids:
                try:
                    file_info = get_file_info_by_id(f, update_if_live=False)
                except OSError:
                    LOGGER.warning("Missing file found in database but no on disk: %s", f)
                    continue

                if any(
                    file_info["name"].lower().endswith(ext) for ext in self.accepted_file_extensions
                ):
                    files.append(
                        {
                            "location": file_info["location"],
                            "key": str(file_info["immutable_id"]),
                            "name": file_info["name"],
                            # Live (remotely synced) files may change at any time, so don't cache them
                            "cache_path": None
                            if file_info.get("is_live")
                            else self.cache_path_for(file_info["location"]),
                        }
                    )

        else:
            if isinstance(filenames, (str, Path)):
                filenames = [filenames]

            # Directly passed files (e.g., in tests) are not cached, to avoid writing
            # alongside arbitrary files on disk
            files = [
                {
                    "location": filename,
                    "key": str(filename),
                    "name": Path(filename).name,
                    "cache_path": None,
                }
                for filename in filenames
            ]

        return files

    def generate_xrd_plot(self, filenames: list[str | Path] | None = None) -> None:
        """Generate a Bokeh plot potentially containing multiple XRD patterns.

        If no `filenames` are passed directly, the files to plot are taken from
        the `file_ids` set in the block data, falling back to the legacy
        single `file_id` if present.

        Each experimental pattern is plotted with its peaks, either picked
        automatically or as previously edited by a user (see `set_manual_peaks`),
        and the measurement metadata of each file is stored under `metadata`.

        """
        files = self._collect_files(filenames)

        user_wavelength = self._user_wavelength()
        fallback_wavelength = self.defaults["wavelength"]
        stored_peaks: dict = (self.data.get("computed") or {}).get("peak_data") or {}

        loaded: dict[int, tuple[pd.DataFrame, list[str], dict]] = {}

        def _load(ind: int, f: dict, wavelength: float | None) -> None:
            try:
                loaded[ind] = self.load_pattern(
                    f["location"],
                    wavelength=wavelength,
                    target_resolution=self.target_resolution,
                    fallback_wavelength=fallback_wavelength,
                    cache_path=f["cache_path"],
                )
            except Exception as exc:
                warnings.warn(f"Could not parse file {f['location']} as XRD data. Error: {exc}")

        # Load measured patterns first, so that any simulated patterns can be computed
        # at the same wavelength as the measurements, unless the user has set one
        is_cif = [str(f["location"]).lower().endswith(".cif") for f in files]
        for ind, f in enumerate(files):
            if not is_cif[ind]:
                _load(ind, f, user_wavelength)

        reference_wavelength = user_wavelength or next(
            (
                df.attrs["wavelength_used"]
                for _, (df, _, _) in sorted(loaded.items())
                if df.attrs.get("wavelength_used")
            ),
            fallback_wavelength,
        )
        for ind, f in enumerate(files):
            if is_cif[ind]:
                _load(ind, f, reference_wavelength)

        pattern_dfs: list[pd.DataFrame] = []
        marker_dfs: list[pd.DataFrame | None] = []
        editable_keys: list[str | None] = []
        peak_information: dict[str, dict] = {}
        metadata: dict[str, dict] = {}
        y_options: list[str] = []

        for ind, f in enumerate(files):
            if ind not in loaded:
                continue
            pattern_df, y_options, peak_data = loaded[ind]
            key = f["key"]
            file_metadata = pattern_df.attrs.get("metadata") or {}
            theoretical = pattern_df.attrs.get("theoretical", False)
            used_wavelength = pattern_df.attrs.get("wavelength_used")

            pattern_df.attrs["item_id"] = self.data.get("item_id", "unknown")
            pattern_df.attrs["original_filename"] = f.get("name", "unknown")
            pattern_df.attrs["wavelength"] = (
                f"{used_wavelength} Å" if used_wavelength else "unknown"
            )

            if len(files) > 1:
                pattern_df["normalized intensity (staggered)"] += len(pattern_dfs)

            marker_df: pd.DataFrame | None = None
            if theoretical:
                peak_information[key] = PeakInformation(**peak_data).model_dump()
            else:
                peaks, indices = self._get_peaks(pattern_df, stored_peaks.get(key))
                peak_information[key] = peaks.model_dump()
                marker_df = pattern_df.iloc[indices]

            metadata_key = f.get("name") or key
            if metadata_key in metadata:
                metadata_key = f"{metadata_key} ({key})"
            metadata[metadata_key] = file_metadata

            pattern_dfs.append(pattern_df)
            marker_dfs.append(marker_df)
            editable_keys.append(None if theoretical else key)

        self.data["computed"] = {"peak_data": peak_information}
        if metadata:
            self.data["metadata"] = metadata
        else:
            self.data.pop("metadata", None)

        if pattern_dfs:
            p = self._make_plots(pattern_dfs, y_options, marker_dfs, editable_keys)
            self.data["bokeh_plot_data"] = bokeh.embed.json_item(p, theme=DATALAB_BOKEH_THEME)

    def _get_peaks(
        self, pattern_df: pd.DataFrame, stored: dict | None
    ) -> tuple[PeakInformation, list[int]]:
        """Return the peaks of a measured pattern and their indices in the pattern,
        using any manually set positions in place of automatic peak picking."""
        two_theta = pattern_df["2θ (°)"].to_numpy()
        signal = pattern_df[PEAK_SIGNAL_COLUMN].to_numpy()

        if stored and stored.get("manual"):
            positions = [float(p) for p in stored.get("positions") or []]
            indices = [int(np.argmin(np.abs(two_theta - p))) for p in positions]
            described = describe_peaks(two_theta, signal, indices)
            # Keep the user's positions verbatim, rather than snapping them to this data grid
            described["positions"] = positions
            return PeakInformation(**described, manual=True), indices

        indices = pick_peaks(two_theta, signal, prominence=self.peak_prominence).tolist()
        return PeakInformation(**describe_peaks(two_theta, signal, indices)), indices

    def _make_plots(
        self,
        pattern_dfs: list[pd.DataFrame],
        y_options: list[str],
        marker_dfs: list[pd.DataFrame | None] | None = None,
        editable_keys: list[str | None] | None = None,
    ):
        layout = selectable_axes_plot(
            pattern_dfs,
            x_options=["2θ (°)", "Q (Å⁻¹)", "d (Å)"],
            y_default="normalized intensity (staggered)"
            if len(pattern_dfs) > 1
            else "normalized intensity",
            y_options=y_options,
            plot_line=True,
            plot_points=True,
            point_size=3,
            parameters={
                "wavelength": {
                    "label": "Wavelength (Å)",
                    "value": self.data["wavelength"],
                    "event": generate_js_callback_single_float_parameter(
                        "set_wavelength", "wavelength", self.block_id, throttled=False
                    ),
                }
            },
            marker_dfs=marker_dfs,
        )

        if layout is not None and editable_keys and any(editable_keys):
            self._add_peak_editing(layout, pattern_dfs, editable_keys)

        return layout

    def _add_peak_editing(
        self, layout, pattern_dfs: list[pd.DataFrame], editable_keys: list[str | None]
    ) -> None:
        """Add controls to the layout for adding and removing peaks by clicking on the plot,
        and for saving or resetting the edited peaks."""
        from bokeh.models import Plot

        fig = layout.select_one({"type": Plot})
        if fig is None:
            return

        keys: list[str] = []
        labels: list[str] = []
        pattern_sources = []
        peak_sources = []
        for ind, key in enumerate(editable_keys):
            if key is None:
                continue
            series = fig.select_one({"name": f"series_{ind}"})
            markers = fig.select_one({"name": f"markers_{ind}"})
            if series is None or markers is None:
                continue
            label = pattern_dfs[ind].attrs.get("original_filename") or key
            if label in labels:
                # The pattern selector is matched by label, so they must be unique
                label = f"{label} ({len(labels) + 1})"
            keys.append(key)
            labels.append(label)
            pattern_sources.append(series.data_source)
            peak_sources.append(markers.data_source)

        if not keys:
            return

        toggle = Toggle(label="Edit peaks", active=False, button_type="default", width_policy="min")
        save_button = Button(
            label="Save peaks", button_type="primary", disabled=True, width_policy="min"
        )
        reset_button = Button(label="Reset to automatic", width_policy="min")
        pattern_select = (
            Select(title="Pattern:", value=labels[0], options=labels) if len(labels) > 1 else None
        )
        help_div = Div(
            text=(
                "Click the plot to add a peak at the nearest maximum, or click an existing "
                "peak to remove it. Save to keep your changes."
            ),
            visible=False,
        )

        x_select = layout.select_one({"name": "x_axis_select"})

        fig.js_on_event(
            Tap,
            CustomJS(
                args=dict(
                    toggle=toggle,
                    pattern_select=pattern_select,
                    pattern_sources=pattern_sources,
                    peak_sources=peak_sources,
                    keys=keys,
                    x_select=x_select,
                    default_x="2θ (°)",
                    snap_field="intensity",
                    fig=fig,
                    save_button=save_button,
                ),
                code=_EDIT_PEAKS_TAP_CALLBACK,
            ),
        )
        toggle.js_on_change(
            "active",
            CustomJS(args=dict(toggle=toggle, help=help_div), code=_EDIT_PEAKS_TOGGLE_CALLBACK),
        )
        save_button.js_on_click(
            CustomJS(
                args=dict(
                    toggle=toggle,
                    keys=keys,
                    peak_sources=peak_sources,
                    two_theta_field="2θ (°)",
                    block_id=self.block_id,
                ),
                code=_SAVE_PEAKS_CALLBACK,
            )
        )
        reset_button.js_on_click(
            CustomJS(
                args=dict(pattern_select=pattern_select, keys=keys, block_id=self.block_id),
                code=_RESET_PEAKS_CALLBACK,
            )
        )

        controls = [toggle, save_button, reset_button]
        if pattern_select is not None:
            controls.append(pattern_select)

        # Place the peak controls directly below the figure
        children = list(layout.children)
        position = next((i + 1 for i, child in enumerate(children) if child is fig), len(children))
        children[position:position] = [row(*controls), help_div]
        layout.children = children
