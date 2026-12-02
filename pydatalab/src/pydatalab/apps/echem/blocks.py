import hashlib
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import bokeh
import pandas as pd
from bson import ObjectId
from navani import echem as ec
from navani.bdf import build_bdf_df, save_bdf

from pydatalab import bokeh_plots
from pydatalab.blocks.base import DataBlock
from pydatalab.logger import LOGGER
from pydatalab.mongo import flask_mongo

from .utils import (
    compute_gpcl_differential,
    filter_df_by_cycle_index,
    reduce_echem_cycle_sampling,
)


class CycleBlock(DataBlock):
    """A data block for processing electrochemical cycling data.

    This class that contains functions for processing dataframes created by navani
    from raw cycler files and plotting them with Bokeh.

    Navani documentation: https://be-smith.github.io/navani/
    """

    blocktype = "cycle"
    name = "Electrochemical cycling"
    description = """This block can plot data from electrochemical cycling experiments from many different cycler's file formats.
    The file formats currently supported are:

    - Biologic (.mpr)
    - Arbin (.res, .xls and .xlsx)
    - Neware (.nda, .ndax)
    - Ivium and Maccor text exports (.txt)
    - Lanhe/Lande (.xls, .xlsx)
    - Preprocessed (.csv) (previously extracted by navani or other tools)
    - Battery Data Format (.bdf, .bdf.csv, .bdf.parquet, .bdf.gz) - a standardized format defined by the Battery Data Alliance project (https://battery-data-alliance.github.io/battery-data-format/)

    """

    accepted_file_extensions = (
        ".mpr",
        ".txt",
        ".xls",
        ".xlsx",
        ".res",
        ".nda",
        ".ndax",
        ".csv",
        ".bdf",
        ".bdf.csv",
        ".bdf.parquet",
        ".bdf.gz",
    )

    defaults: dict[str, Any] = {
        "p_spline": 5,
        "s_spline": 5,
        "win_size_2": 101,
        "win_size_1": 1001,
        "derivative_mode": None,
    }

    post_plot_hooks: ClassVar[
        list[Callable[["CycleBlock", pd.DataFrame, pd.DataFrame | None], None]]
    ] = []
    """Hooks called during plot_cycle, receiving (block, unfiltered_df, cycle_summary_df).

    This is experimental, and may change in any release.

    Despite the name, these hooks run *before* any plotting, as soon as the primary
    (non-comparison) file(s) have been loaded, so that a failure in filtering, derivative
    computation or plot generation cannot prevent them from running. (The name is kept for
    compatibility with existing plugins and may be changed later.)

    Plugins can append callables here to extract derived metrics into ``block.data["computed"]``
    without monkey-patching. Each hook is called once per plot update with the primary
    (non-comparison) DataFrames.

    ``unfiltered_df`` is the full navani DataFrame re-parsed directly from the source file,
    bypassing the BDF cache, so instrument-specific columns (e.g. ``unknown_colID_249``) that
    are not part of the BDF schema are available. Note this incurs an extra file parse when
    hooks are registered.

    Example::

        from pydatalab.apps.echem import CycleBlock

        def my_hook(block, unfiltered_df, cycle_summary_df):
            block.data["computed"] = {"my_metric": unfiltered_df["unknown_colID_249"].max()}

        CycleBlock.post_plot_hooks.append(my_hook)
    """

    def _get_characteristic_mass_g(self):
        doc = flask_mongo.db.items.find_one(
            {"item_id": self.data.get("item_id")}, {"characteristic_mass": 1}
        )
        if not doc:
            # e.g., a stale `item_id` copy from before the item's ID was changed
            return None
        characteristic_mass_mg = doc.get("characteristic_mass", None)
        if characteristic_mass_mg:
            return characteristic_mass_mg / 1000.0
        return None

    def _get_file_extension(self, filename: str) -> str:
        """Determine the file extension, handling multi-part extensions like .bdf.csv.

        Raises RuntimeError if the extension is not in accepted_file_extensions.
        """
        suffixes = [s.lower() for s in Path(filename).suffixes]
        if not suffixes:
            raise RuntimeError(
                f"File {filename!r} has no extension, unable to determine file type."
            )
        if len(suffixes) >= 2 and "".join(suffixes[-2:]) in self.accepted_file_extensions:
            ext = "".join(suffixes[-2:]).lower()
        else:
            ext = suffixes[-1].lower()
        if ext not in self.accepted_file_extensions:
            raise RuntimeError(
                f"Unrecognized filetype {ext!r}, must be one of {self.accepted_file_extensions}"
            )
        return ext

    def _parse_echem_files(self, location: Path, locations: list[Path] | None) -> pd.DataFrame:
        """Parse echem source file(s) via navani and return the raw DataFrame.

        Parameters:
            location: Path to the single source file.
            locations: For multi-file mode, all source paths to stitch together.
        """
        if locations is not None:
            try:
                LOGGER.debug("Loading multiple echem files with navani: %s", locations)
                with warnings.catch_warnings():
                    warnings.filterwarnings(
                        "ignore",
                        message=(
                            "Capacity columns are not equal, replacing with new capacity column"
                            " calculated from current and time columns and renaming the old"
                            " capacity column to Old Capacity"
                        ),
                        category=UserWarning,
                    )
                    return ec.multi_echem_file_loader([str(loc) for loc in locations])
            except Exception as exc:
                raise RuntimeError(
                    f"Navani raised an error when parsing multiple files: {exc}"
                ) from exc
        else:
            try:
                return ec.echem_file_loader(str(location))
            except Exception as exc:
                raise RuntimeError(f"Navani raised an error when parsing: {exc}") from exc

    def _load_echem_from_cache(self, parquet_path: Path) -> pd.DataFrame:
        """Load a previously cached echem DataFrame from a ``.bdf.parquet`` file."""
        return ec.echem_file_loader(str(parquet_path))

    def _save_bdf(
        self, raw_df: pd.DataFrame, parquet_path: Path, csv_path: Path | None
    ) -> Path | None:
        """Save a navani DataFrame as ``.bdf.parquet`` (cache) and optionally ``.bdf.csv`` (download).

        Parameters:
            raw_df: The navani-parsed DataFrame to export.
            parquet_path: Destination path for the parquet cache.
            csv_path: Destination path for the CSV download, or None to skip writing CSV.

        Returns the CSV path if written, or None otherwise.
        """
        try:
            bdf_df = build_bdf_df(raw_df)
        except Exception as exc:
            LOGGER.warning("Failed to build BDF DataFrame: %s", exc)
            LOGGER.debug("Exception details for failed BDF build", exc_info=True)
            return None

        try:
            save_bdf(bdf_df, parquet_path=parquet_path)
        except Exception as exc:
            LOGGER.warning("Failed to save parquet cache at %s: %s", parquet_path, exc)
            LOGGER.debug("Exception details for failed parquet save", exc_info=True)

        if csv_path is None:
            return None

        try:
            save_bdf(bdf_df, csv_path=csv_path)
        except Exception as exc:
            LOGGER.warning("Failed to save BDF CSV at %s: %s", csv_path, exc)
            LOGGER.debug("Exception details for failed CSV save", exc_info=True)
            return None

        return csv_path

    def _load_and_cache_echem(
        self,
        location: Path,
        parquet_path: Path | None,
        csv_path: Path | None,
        reload: bool,
        locations: list[Path] | None = None,
    ) -> tuple[pd.DataFrame, Path | None]:
        """Load echem data, using the ``.bdf.parquet`` cache when available.

        On a cache miss (or when ``reload=True``), parses the source file(s) via navani and
        writes a ``.bdf.parquet`` cache and (when ``csv_path`` is provided) a ``.bdf.csv``
        download file. Returns the ``.bdf.csv`` path for use as a download URL, or None if
        no CSV path was given, caching was not requested, or export failed.

        Parameters:
            location: Path to the source file (single) or the merged cache base path (multi).
            parquet_path: Path for the ``.bdf.parquet`` cache file, or None to skip caching.
            csv_path: Path for the ``.bdf.csv`` download file, or None to skip writing CSV.
            reload: If True, bypass the cache and re-parse from source.
            locations: For multi-file mode, the list of all source file paths to stitch.
        """
        if not reload and parquet_path is not None and parquet_path.exists():
            LOGGER.debug("Cache hit: loading parsed data from parquet %s", parquet_path)
            raw_df = self._load_echem_from_cache(parquet_path)
            # Regenerate CSV if it was deleted — read parquet directly, no raw DataFrame rebuild needed
            if csv_path is not None and not csv_path.exists():
                LOGGER.debug("CSV cache missing, regenerating at %s", csv_path)
                try:
                    bdf_df = pd.read_parquet(parquet_path)
                    save_bdf(bdf_df, csv_path=csv_path)
                except Exception as exc:
                    LOGGER.debug(
                        "CSV regeneration from parquet cache failed for %s",
                        parquet_path,
                        exc_info=True,
                    )
                    LOGGER.warning("Failed to regenerate CSV from parquet cache: %s", exc)
                    csv_path = None
            return raw_df, csv_path

        if reload and parquet_path is not None and parquet_path.exists():
            LOGGER.debug(
                "Cache bypass: reload=True, re-parsing despite cache existing at %s", parquet_path
            )
        elif parquet_path is None or not parquet_path.exists():
            LOGGER.debug(
                "Cache miss: no parquet cache found at %s, parsing from source", parquet_path
            )

        raw_df = self._parse_echem_files(location, locations)

        if parquet_path is not None:
            csv_path = self._save_bdf(raw_df, parquet_path, csv_path)
        return raw_df, csv_path

    def _load_single(self, file_id: ObjectId, reload: bool) -> tuple[pd.DataFrame, Path | None]:
        """Parse a single echem file using navani and cache to disk.

        Returns the raw DataFrame and the BDF export path (or None if the source is already BDF
        or export failed).
        """
        file_info = self.get_block_file(file_id, update_if_live=True)
        filename = file_info["name"]

        if file_info.get("is_live"):
            LOGGER.debug("File %s is live, forcing reload=True", filename)
            reload = True

        ext = self._get_file_extension(filename)
        location = Path(file_info["location"])
        bare_stem = Path(filename).stem.removesuffix(".bdf")
        parquet_path = location.with_name(f"{bare_stem}_cached.bdf.parquet")

        if (
            parquet_path.exists()
            and file_info["last_modified"] is not None
            and parquet_path.stat().st_mtime < file_info["last_modified"].timestamp()
        ):
            LOGGER.debug("Cache is older than source file for %s, forcing reload=True", filename)
            reload = True

        if ext == ".bdf.parquet":
            # Source is already parquet: generate a .bdf.csv for download alongside it.
            # The parquet cache uses a _cached suffix to avoid overwriting the source.
            csv_path = location.with_name(f"{bare_stem}.bdf.csv")
            return self._load_and_cache_echem(location, parquet_path, csv_path, reload)
        if ext.startswith(".bdf"):
            # Other BDF formats: cache to parquet but don't write a redundant .bdf.csv.
            # bdf_url will fall back to linking the source file directly.
            return self._load_and_cache_echem(location, parquet_path, None, reload)

        csv_path = location.with_name(f"{bare_stem}.bdf.csv")
        return self._load_and_cache_echem(location, parquet_path, csv_path, reload)

    def _load_multi(
        self, file_ids: list[ObjectId], reload: bool
    ) -> tuple[pd.DataFrame, Path | None]:
        """Parse and stitch multiple echem files using navani, with pickle caching.

        Cache paths are keyed by a hash of the file IDs so different combinations
        don't collide. Cache files are saved in the same directory as the first file.
        """
        file_infos = [self.get_block_file(fid, update_if_live=True) for fid in file_ids]
        for info in file_infos:
            self._get_file_extension(info["name"])
        locations = [Path(info["location"]) for info in file_infos]
        # md5 to create a unique cache filename. Not security sensitive
        cache_key = hashlib.md5(  # noqa: S324
            "|".join(sorted(str(fid) for fid in file_ids)).encode()
        ).hexdigest()[:8]
        # Cache files sit alongside the first file, named by the hash of the file ID combination
        cache_location = locations[0].parent / f"merged_{cache_key}"
        parquet_path = cache_location.with_name(cache_location.name + "_cached.bdf.parquet")
        csv_path = cache_location.with_name(cache_location.name + ".bdf.csv")

        # Check cache age and invalidate based on the most recent source file modification time
        if not reload and parquet_path.exists():
            cache_age = parquet_path.stat().st_mtime
            source_ages = [
                file_info["last_modified"].timestamp()
                for file_info in file_infos
                if file_info["last_modified"]
            ]
            if source_ages and cache_age < max(source_ages):
                reload = True

        return self._load_and_cache_echem(
            cache_location, parquet_path, csv_path, reload=reload, locations=locations
        )

    @staticmethod
    def process_raw_echem_df(
        raw_df: pd.DataFrame, cycle_summary_df: pd.DataFrame | None
    ) -> tuple[pd.DataFrame, pd.DataFrame | None]:
        """Filter and rename columns of a raw navani DataFrame to standardised unit-suffixed names.

        Parameters:
            raw_df: The raw DataFrame returned by navani.
            cycle_summary_df: The cycle summary DataFrame, or None if unavailable.

        Returns:
            A tuple of (raw_df, cycle_summary_df) with standardised column names.
        """
        required_keys = (
            "Time",
            "Voltage",
            "Capacity",
            "Current(mA)",
            "dqdv",
            "dvdq",
            "half cycle",
            "full cycle",
            "state",
        )
        if "Current(mA)" not in raw_df.columns:
            raw_df["Current(mA)"] = raw_df["Current"]

        keys_with_units = {
            "Time": "time (s)",
            "Voltage": "voltage (V)",
            "Capacity": "capacity (mAh)",
            "Current(mA)": "current (mA)",
            "Charge Capacity": "charge capacity (mAh)",
            "Discharge Capacity": "discharge capacity (mAh)",
            "dqdv": "dQ/dV (mA/V)",
            "dvdq": "dV/dQ (V/mA)",
        }
        if raw_df is None:
            raise ValueError("Invalid raw_df value. Expected non-empty DataFrame.")
        raw_df = raw_df.filter(required_keys)
        raw_df.rename(columns=keys_with_units, inplace=True)
        raw_df["time (h)"] = raw_df["time (s)"] / 3600.0
        if cycle_summary_df is not None:
            cycle_summary_df.rename(columns=keys_with_units, inplace=True)
            cycle_summary_df["cycle index"] = pd.to_numeric(
                cycle_summary_df.index, downcast="integer"
            )
        return raw_df, cycle_summary_df

    def _load(self, file_ids: list[ObjectId] | ObjectId, reload: bool = True):
        """Loads the echem data using navani, summarises it, then caches the results
        to disk with suffixed names.

        Parameters:
            file_ids: The IDs of the files to load.
            reload: Whether to reload the data from the file, or use the cached version, if available.

        Returns:
            A tuple of (raw_df, cycle_summary_df, bdf_path, first_file_id) where:
                raw_df: The processed raw DataFrame with standardised column names.
                cycle_summary_df: The cycle summary DataFrame, or None if unavailable.
                bdf_path: Path to the exported BDF file, or None if export was skipped or failed.
                first_file_id: ObjectId of the first file in the file_ids list, used for constructing
                    download URLs such as /files/<first_file_id>/<bdf_path.name>.

        """

        if isinstance(file_ids, ObjectId):
            file_ids = [file_ids]

        if not isinstance(file_ids, list) or len(file_ids) == 0:
            raise ValueError("file_ids must be a non-empty list of ObjectIds.")

        first_file_id = file_ids[0]

        if len(file_ids) == 1:
            raw_df, bdf_path = self._load_single(file_ids[0], reload)
        else:
            raw_df, bdf_path = self._load_multi(file_ids, reload)

        cycle_summary_df = None
        try:
            cycle_summary_df = ec.cycle_summary(raw_df)
        except Exception as exc:
            warnings.warn(f"Cycle summary generation failed with error: {exc}")

        raw_df, cycle_summary_df = self.process_raw_echem_df(raw_df, cycle_summary_df)

        return raw_df, cycle_summary_df, bdf_path, first_file_id

    def _run_post_plot_hooks(
        self, file_ids: list[ObjectId], cycle_summary_df: pd.DataFrame | None
    ) -> None:
        """Run any registered `post_plot_hooks` against the primary file(s) of this block.

        Re-parses from source to get the full unfiltered DataFrame, since the BDF cache
        only preserves BDF-schema columns and drops instrument-specific ones.
        A failing hook emits a warning and does not prevent plotting.

        """
        if not self.post_plot_hooks:
            return

        file_infos = [self.get_block_file(fid, update_if_live=False) for fid in file_ids]
        locations = [Path(info["location"]) for info in file_infos]
        try:
            unfiltered_df = self._parse_echem_files(
                locations[0], locations if len(locations) > 1 else None
            )
        except Exception as exc:
            warnings.warn(f"post_plot_hook source re-parse failed, hooks will not run: {exc}")
            return

        for hook in self.post_plot_hooks:
            try:
                hook(self, unfiltered_df, cycle_summary_df)
            except Exception as exc:
                warnings.warn(f"post_plot_hook {hook!r} failed: {exc}")

    def plot_cycle(self):
        """Plots the electrochemical cycling data from the file ID provided in the request."""
        # Legacy support for when file_id was used
        if self.data.get("file_id") is not None and not self.data.get("file_ids"):
            file_ids = [self.data["file_id"]]
            self.data["file_ids"] = file_ids

        else:
            if not self.data.get("file_ids", []):
                return

            file_ids = self.data["file_ids"]

        derivative_modes = (None, "dQ/dV", "dV/dQ", "final capacity")

        if self.data["derivative_mode"] not in derivative_modes:
            warnings.warn(
                f"Invalid derivative_mode provided: {self.data['derivative_mode']}. Expected one of {derivative_modes}. Falling back to `None`."
            )
            self.data["derivative_mode"] = None

        if self.data["derivative_mode"] is None:
            mode = "normal"
        else:
            mode = self.data["derivative_mode"]

        # User list input
        cycle_list = self.data.get("cyclenumber", None)
        if not isinstance(cycle_list, list):
            cycle_list = None

        raw_dfs = {}
        cycle_summary_dfs = {}

        if self.data.get("mode") is None:
            self.data["mode"] = "single"

        # Single/multi mode gets a single dataframe - returned as a dict for consistency
        if self.data.get("mode") in ("multi", "single"):
            file_info = self.get_block_file(file_ids[0], update_if_live=True)
            filename = file_info["name"]
            raw_df, cycle_summary_df, bdf_path, first_file_id = self._load(
                file_ids=file_ids, reload=False
            )
            self._run_post_plot_hooks(file_ids, cycle_summary_df)
            if bdf_path is not None and bdf_path.exists():
                self.data["bdf_url"] = f"/files/{first_file_id}/{bdf_path.name}"
            elif bdf_path is None and len(file_ids) == 1:
                # Source is already a BDF file - link directly to it
                self.data["bdf_url"] = f"/files/{first_file_id}/{filename}"
            else:
                self.data["bdf_url"] = None

            characteristic_mass_g = self._get_characteristic_mass_g()

            if characteristic_mass_g:
                raw_df["capacity (mAh/g)"] = raw_df["capacity (mAh)"] / characteristic_mass_g
                raw_df["current (mA/g)"] = raw_df["current (mA)"] / characteristic_mass_g
                if cycle_summary_df is not None:
                    cycle_summary_df["charge capacity (mAh/g)"] = (
                        cycle_summary_df["charge capacity (mAh)"] / characteristic_mass_g
                    )
                    cycle_summary_df["discharge capacity (mAh/g)"] = (
                        cycle_summary_df["discharge capacity (mAh)"] / characteristic_mass_g
                    )

            if self.data.get("mode") == "multi":
                p = Path(filename)
                filename = f"{p.stem}_merged{p.suffix}"
                raw_dfs[filename] = raw_df
                cycle_summary_dfs[filename] = cycle_summary_df
            elif self.data.get("mode") == "single":
                raw_dfs[filename] = raw_df
                cycle_summary_dfs[filename] = cycle_summary_df

        # Load comparison files if provided
        comparison_file_ids = self.data.get("comparison_file_ids", [])
        if comparison_file_ids and len(comparison_file_ids) > 0:
            # TODO (ben smith) Currently can't load in different masses for different files in comparison mode
            for file in comparison_file_ids:
                try:
                    file_info = self.get_block_file(file, update_if_live=True)
                    filename = file_info["name"]
                    comparison_raw_df, comparison_cycle_summary_df, _, _ = self._load(
                        file_ids=[file], reload=False
                    )
                    # Mark comparison files with a prefix to distinguish them
                    raw_dfs[f"[Comparison] {filename}"] = comparison_raw_df
                    cycle_summary_dfs[f"[Comparison] {filename}"] = comparison_cycle_summary_df
                except Exception as exc:
                    LOGGER.error("Failed to load comparison file %s: %s", file, exc)

        dfs = {}
        for filename, raw_df in raw_dfs.items():
            cycle_summary_df = cycle_summary_dfs.get(filename)
            df = filter_df_by_cycle_index(raw_df, cycle_list)
            if cycle_summary_df is not None:
                cycle_summary_df = filter_df_by_cycle_index(cycle_summary_df, cycle_list)

            if mode in ("dQ/dV", "dV/dQ"):
                df = compute_gpcl_differential(
                    df,
                    mode=mode,
                    polynomial_spline=int(self.data["p_spline"]),
                    s_spline=10 ** (-float(self.data["s_spline"])),
                    window_size_1=int(self.data["win_size_1"]),
                    window_size_2=int(self.data["win_size_2"]),
                    use_normalized_capacity=bool(characteristic_mass_g),
                )
            # Reduce df size to 100 points per cycle by default if there are more than a 100k points
            if len(df) > 1e5:
                df = reduce_echem_cycle_sampling(df, num_samples=100)
                LOGGER.debug("Reduced df size, df length: %d", len(df))
            df["filename"] = filename
            if cycle_summary_df is not None:
                cycle_summary_df["filename"] = filename
            dfs[filename] = df
            cycle_summary_dfs[filename] = cycle_summary_df

        # Determine plotting mode - if comparison files exist, use comparison mode
        plotting_mode = (
            "comparison"
            if comparison_file_ids and len(comparison_file_ids) > 0
            else self.data.get("mode")
        )

        layout = bokeh_plots.double_axes_echem_plot(
            dfs=list(dfs.values()),
            cycle_summary_dfs=list(cycle_summary_dfs.values()),
            mode=mode,
            normalized=bool(characteristic_mass_g),
            plotting_mode=plotting_mode,
        )

        if layout is not None:
            # Don't overwrite the previous plot data in cases where the plot is not generated
            # for a 'normal' reason
            self.data["bokeh_plot_data"] = bokeh.embed.json_item(
                layout, theme=bokeh_plots.DATALAB_BOKEH_THEME
            )
        return

    @property
    def plot_functions(self):
        return (self.plot_cycle,)
