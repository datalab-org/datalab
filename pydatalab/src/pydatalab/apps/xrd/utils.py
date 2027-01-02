# This file was edited with the assistance of an AI model and requires human review from the contributor.
import os
import re
import struct
import tempfile
import warnings
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

STARTEND_REGEX = (
    r"<startPosition>(\d+\.\d+)</startPosition>\s+<endPosition>(\d+\.\d+)</endPosition>"
)
DATA_REGEX = r'<(intensities|counts) unit="counts">((-?\d+ )+-?\d+)</(intensities|counts)>'


class XrdmlParseError(Exception):
    pass


def parse_xrdml(filename: str) -> pd.DataFrame:
    """Parses an XRDML file and returns a pandas DataFrame with columns
    twotheta and intensity.

    Parameters:
        filename: The file to parse.

    """
    with open(filename) as f:
        s = f.read()

    start, end = getStartEnd(s)  # extract first and last angle
    intensities = getIntensities(s)  # extract intensities

    angles = np.linspace(start, end, num=len(intensities))

    return pd.DataFrame(
        {
            "twotheta": angles,
            "intensity": intensities,
        }
    )


def convertSinglePattern(
    filename: str,
    directory: str = ".",
    adjust_baseline: bool = False,
    overwrite: bool = False,
) -> str:
    """Converts an XRDML file to a simple xy and writes it to the passed directory, without
    overwriting any existing files.

    Parameters:
        filename: The file to convert.
        directory: The output directory.
        adjust_baseline: If True, the baseline will be adjusted so that no points are negative.
        overwrite: If True, existing files with the same filenames will be overwritten.

    Returns:
        The output filename.

    """
    filename = os.path.join(directory, filename)
    outfn = filename + ".xy"
    if os.path.exists(outfn):
        if overwrite:
            print(f"{outfn} already exists in the directory {directory}. Overwriting.")
        else:
            warnings.warn(
                f"{outfn} already exists in the directory {directory}, will not overwrite"
            )
            return outfn

    with open(filename) as f:
        s = f.read()

    print(f"Processing file {filename}")
    start, end = getStartEnd(s)
    print(f"\tstart angle: {start}\tend angle: {end}")
    intensities = getIntensities(s)

    if adjust_baseline:
        _intensities = np.array(intensities)  # type: ignore
        minI: float = np.min(_intensities)
        if minI < 0:
            print(
                f"\tadjusting baseline so that no points are negative (adding {-1 * minI} counts)"
            )
            _intensities -= minI
        else:
            print("\tno intensitites are less than zero, so no baseline adjustment performed")

        intensities = _intensities.tolist()  # type: ignore

    print(f"\tnumber of datapoints: {len(intensities)}")
    xystring = toXY(intensities, start, end)
    with open(outfn, "w") as of:
        of.write(xystring)
    print("\tSuccess!")
    return outfn


def getStartEnd(s: str) -> tuple[float, float]:
    """Parse a given string representation of an xrdml file to find the start and end 2Theta points of the scan.
    Note: this could match either Omega or 2Theta depending on their order in the XRDML file.

    Raises:
        XrdmlParseError: if the start and end positions could not be found.

    Returns:
        (start, end) positions in the XRDML file.

    """
    match = re.search(STARTEND_REGEX, s)
    if not match:
        raise XrdmlParseError("the start and end 2theta positions were not found in the XRDML file")

    start = float(match.group(1))
    end = float(match.group(2))

    return start, end


def getIntensities(s: str) -> list[float]:
    """Parse a given string representation of an xrdml file to find the peak intensities.

    Raises:
        XrdmlParseError: if intensities could not be found in the file

    Returns:
        The array of intensitites.

    """
    match = re.search(DATA_REGEX, s)
    if not match:
        raise XrdmlParseError("the intensitites were not found in the XML file")

    out = [float(x) for x in match.group(2).split()]  # the intensitites as a list of integers
    return out


def toXY(intensities: list[float], start: float, end: float) -> str:
    """Converts a given list of intensities, along with a start and end angle,
    to a string in XY format.

    """
    angles = np.linspace(start, end, num=len(intensities))
    xylines = [f"{a:.5f} {i:.3f}\r\n" for a, i in zip(angles, intensities)]
    return "".join(xylines)


def parse_rasx_zip(filename: str) -> pd.DataFrame:
    """Parses an RASX zip file and returns a pandas DataFrame with columns
    twotheta and intensity.

    Parameters:
        filename: The file to parse.

    """
    # Unzip the file to a tmp dir
    zip_path = Path(filename)

    # Create a temporary directory
    with tempfile.TemporaryDirectory() as tmpdirname:
        # Create a Path object for the temporary directory
        tmpdir_path = Path(tmpdirname)

        # Unzip the file to the temporary directory
        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            zip_ref.extractall(tmpdir_path)

        # Find the .txt data file inside the unzipped .rasx archive
        # Seems to normally unzip to a folder called "Data0" with one .txt file inside
        data_file = None
        for file in tmpdir_path.glob("Data*/*.txt"):
            if data_file is not None:
                warnings.warn(f"Found other data files in .rasx archive, only using {data_file}")
                break
            data_file = file

        if data_file is None:
            raise FileNotFoundError("No .txt file found in the .rasx archive.")

        # Extract the data
        xrd_data = pd.read_csv(data_file, sep="\t", header=None)
        xrd_data.columns = ["twotheta", "intensity", "imnotsure"]

    return pd.DataFrame(
        {
            "twotheta": xrd_data["twotheta"],
            "intensity": xrd_data["intensity"],
        }
    )


def compute_cif_pxrd(
    filename: str,
    wavelength: float,
    two_theta_resolution: float = 0.01,
    two_theta_bounds: tuple[float, float] = (5, 90),
) -> tuple[pd.DataFrame, dict]:
    """Parses a CIF file and returns a pandas DataFrame with columns
    twotheta and intensity.

    Parameters:
        filename: The file to parse.
        wavelength: The wavelength (Å) to simulate the pattern at.
        two_theta_resolution: The 2θ step (°) of the simulated pattern.
        two_theta_bounds: The 2θ range (°) to simulate.

    """
    from matador.fingerprints.pxrd import PXRD
    from matador.scrapers.cif_scraper import cif2dict

    structure, success = cif2dict(filename)
    if not success:
        raise RuntimeError(
            f"Failed to parse required information from CIF file {filename}: {structure}"
        )

    pxrd = PXRD(
        structure,
        wavelength=wavelength,
        two_theta_resolution=two_theta_resolution,
        two_theta_bounds=two_theta_bounds,
    )

    df = pd.DataFrame({"intensity": pxrd.pattern, "twotheta": pxrd.two_thetas})
    peak_data = {
        "positions": pxrd.peak_positions.tolist(),
        "intensities": pxrd.peak_intensities.tolist(),
        "widths": None,
        "hkls": pxrd.hkls.tolist(),
        "theoretical": True,
    }
    return df, peak_data


def parse_bruker_raw(filename: str) -> tuple[pd.DataFrame, dict]:
    """Reads a Bruker RAW file and returns a pandas DataFrame with columns
    twotheta and intensity, vendored and adapted from GSAS-II.

    Parameters:
        filename: The file to read.

    Returns:
        A DataFrame with columns "twotheta" and "intensity", among others, and a
        dictionary of metadata extracted from the file.

    """
    import struct as st

    class raw_ReaderClass:
        """This class is essentially vendored from GSAS-II, with only interface
        and cosmetic changes.

        06/08/2026 - Method was also updated to allow for incremental reading of partial v4 files,
        by essentially wrapping all byte block reads into a try/except that will return whatever
        could be read and emit a warning if the read was partial.

        - Permalink: https://github.com/AdvancedPhotonSource/GSAS-II/blob/b87f554c5ca767601cf6f24187645c36947f9a35/GSASII/imports/G2pwd_BrukerRAW.py
        - Copyright: 2010, UChicago Argonne, LLC, Operator of Argonne National Laboratory. All rights reserved.
        - License URL: https://github.com/AdvancedPhotonSource/GSAS-II/blob/main/LICENSE

        """

        Sample: dict = {}
        dnames: list = []
        fmtVer: str = ""

        def Read(self, fp, nbytes):
            data = fp.read(nbytes)
            if "bytes" in str(type(data)):
                data = data.decode("latin-1")
            return data

        def ContentsValidator(self, filename):
            "Look through the file for expected types of lines in a valid Bruker RAW file"
            with open(filename, "rb") as fp:
                head = self.Read(fp, 7)
                if "bytes" in str(type(head)):
                    head = head.decode("latin-1")
                if head[:4] == "RAW ":
                    self.fmtVer = "Bruker RAW ver. 1"
                elif head[:4] == "RAW2":
                    self.fmtVer = "Bruker RAW ver. 2"
                elif head == "RAW1.01":
                    self.fmtVer = "Bruker RAW ver. 3"
                elif head == "RAW4.00":
                    self.fmtVer = "Bruker RAW ver. 4"
                    pwdrscan = fp.read()
                    nBanks = pwdrscan.count(b"2Theta")
                    if not len(self.selections):
                        self.selections = list(range(nBanks))
                        self.numbanks = nBanks
                    for i in range(nBanks):
                        self.dnames.append(os.path.basename(filename) + " scan " + (str(i)))
                else:
                    self.errors = "Unexpected information in header: "
                    if all([ord(c) < 128 and ord(c) != 0 for c in str(head)]):  # show only if ASCII
                        self.errors += "  " + str(head)
                    else:
                        self.errors += "  (binary)"
                    return False
                return True

        def Reader(self, filename, ParentFrame=None, **kwarg):
            "Read a Bruker RAW file"
            self.comments = []
            self.meta = {}
            with open(filename, "rb") as fp:
                if "ver. 1" in self.fmtVer:
                    raise Exception(
                        'Read of Bruker "RAW " (pre-version #) file not supported'
                    )  # for now
                elif "ver. 2" in self.fmtVer:
                    fp.seek(4)
                    nBlock = int(st.unpack("<i", fp.read(4))[0])
                    fp.seek(168)
                    self.comments.append("Date/Time=" + self.Read(fp, 20))
                    self.comments.append("Anode=" + self.Read(fp, 2))
                    self.comments.append("Ka1=%.5f" % (st.unpack("<f", fp.read(4))[0]))
                    self.comments.append("Ka2=%.5f" % (st.unpack("<f", fp.read(4))[0]))
                    self.comments.append("Ka2/Ka1=%.5f" % (st.unpack("<f", fp.read(4))[0]))
                    fp.seek(206)
                    self.comments.append("Kb=%.5f" % (st.unpack("<f", fp.read(4))[0]))
                    pos = 256
                    fp.seek(pos)
                    blockNum = kwarg.get("blocknum", 0)
                    self.idstring = os.path.basename(filename) + " Scan " + str(blockNum)
                    if blockNum <= nBlock:
                        for iBlock in range(blockNum):
                            headLen = int(st.unpack("<H", fp.read(2))[0])
                            nSteps = int(st.unpack("<H", fp.read(2))[0])
                            if iBlock + 1 == blockNum:
                                fp.seek(pos + 12)
                                step = st.unpack("<f", fp.read(4))[0]
                                start2Th = st.unpack("<f", fp.read(4))[0]
                                pos += headLen  # position at start of data block
                                fp.seek(pos)
                                x = np.array([start2Th + i * step for i in range(nSteps)])
                                y = np.array(
                                    [
                                        max(1.0, st.unpack("<f", fp.read(4))[0])
                                        for i in range(nSteps)
                                    ]
                                )
                                y = np.where(y < 0.0, 1.0, y)
                                w = 1.0 / y
                                self.powderdata = [
                                    x,
                                    y,
                                    w,
                                    np.zeros(nSteps),
                                    np.zeros(nSteps),
                                    np.zeros(nSteps),
                                ]
                                break
                            pos += headLen + 4 * nSteps
                            fp.seek(pos)
                        if blockNum == nBlock:
                            self.repeat = False
                        else:
                            self.repeat = True
                elif "ver. 3" in self.fmtVer:
                    fp.seek(12)
                    nBlock = int(st.unpack("<i", fp.read(4))[0])
                    self.comments.append("Date=" + self.Read(fp, 10))
                    self.comments.append("Time=" + self.Read(fp, 10))
                    fp.seek(326)
                    self.comments.append("Sample=" + self.Read(fp, 60))
                    fp.seek(564)
                    radius = st.unpack("<f", fp.read(4))[0]
                    self.comments.append("Gonio. radius=%.2f" % (radius))
                    self.Sample["Gonio. radius"] = radius
                    fp.seek(608)
                    self.comments.append("Anode=" + self.Read(fp, 4))
                    fp.seek(616)
                    self.comments.append("Ka mean=%.5f" % (st.unpack("<d", fp.read(8))[0]))
                    self.comments.append("Ka1=%.5f" % (st.unpack("<d", fp.read(8))[0]))
                    self.comments.append("Ka2=%.5f" % (st.unpack("<d", fp.read(8))[0]))
                    self.comments.append("Kb=%.5f" % (st.unpack("<d", fp.read(8))[0]))
                    self.comments.append("Ka2/Ka1=%.5f" % (st.unpack("<d", fp.read(8))[0]))
                    pos = 712
                    fp.seek(pos)  # position at 1st block header
                    blockNum = kwarg.get("blocknum", 0)
                    self.idstring = os.path.basename(filename) + " Scan " + str(blockNum)
                    if blockNum <= nBlock:
                        for iBlock in range(blockNum):
                            headLen = int(st.unpack("<i", fp.read(4))[0])
                            nSteps = int(st.unpack("<i", fp.read(4))[0])
                            if not nSteps:
                                break
                            if nBlock > 1:
                                fp.seek(pos + 256)
                                headLen += st.unpack("<i", fp.read(4))[0]
                            else:
                                headLen += 40
                            if iBlock + 1 == blockNum:
                                fp.seek(pos + 8)
                                st.unpack("<d", fp.read(8))[0]
                                start2Th = st.unpack("<d", fp.read(8))[0]
                                fp.seek(pos + 212)
                                temp = st.unpack("<f", fp.read(4))[0]
                                if temp > 0.0:
                                    self.Sample["Temperature"] = temp
                                fp.seek(pos + 176)
                                step = st.unpack("<d", fp.read(8))[0]
                                pos += headLen  # position at start of data block
                                fp.seek(pos)
                                x = np.array([start2Th + i * step for i in range(nSteps)])
                                try:
                                    y = np.array(
                                        [
                                            max(1.0, st.unpack("<f", fp.read(4))[0])
                                            for i in range(nSteps)
                                        ]
                                    )
                                except:  # noqa
                                    fp.seek(pos - 40)
                                    y = np.array(
                                        [
                                            max(1.0, st.unpack("<f", fp.read(4))[0])
                                            for i in range(nSteps)
                                        ]
                                    )
                                w = 1.0 / y
                                self.powderdata = [
                                    x,
                                    y,
                                    w,
                                    np.zeros(nSteps),
                                    np.zeros(nSteps),
                                    np.zeros(nSteps),
                                ]
                                break
                            pos += headLen + 4 * nSteps
                            fp.seek(pos)
                        if blockNum == nBlock:
                            self.repeat = False
                        else:
                            self.repeat = True

                elif "ver. 4" in self.fmtVer:
                    driveNo = 0
                    fp.seek(12)  # ok
                    self.comments.append("Date=" + self.Read(fp, 12).strip("\x00"))
                    self.comments.append("Time=" + self.Read(fp, 10).strip("\x00"))
                    fp.seek(61)  # start of header segments
                    nBank = 0
                    blockNum = kwarg.get("blocknum", 0)
                    while nBank < self.numbanks:
                        while True:  # read block header
                            segtype = st.unpack("<I", fp.read(4))[0]
                            if not segtype or segtype == 160:
                                break  # done with header
                            seglen = max(st.unpack("<I", fp.read(4))[0], 8)
                            if segtype == 10:
                                fp.read(4)  # skip these
                                self.comments.append(
                                    "%s=%s"
                                    % (
                                        self.Read(fp, 24).strip("\x00"),
                                        self.Read(fp, seglen - 36).strip("\x00"),
                                    )
                                )
                            elif segtype == 30:  # x-ray source info
                                fp.read(64)
                                self.comments.append(
                                    "Ka mean=%.5f" % (st.unpack("<d", fp.read(8))[0])
                                )
                                self.comments.append("Ka1=%.5f" % (st.unpack("<d", fp.read(8))[0]))
                                self.comments.append("Ka2=%.5f" % (st.unpack("<d", fp.read(8))[0]))
                                self.comments.append("Kb=%.5f" % (st.unpack("<d", fp.read(8))[0]))
                                self.comments.append(
                                    "Ka2/Ka1=%.5f" % (st.unpack("<d", fp.read(8))[0])
                                )
                                fp.read(4)
                                self.comments.append("Anode=" + self.Read(fp, 4).strip("\x00"))
                                fp.read(seglen - 120)
                            elif segtype == 60:
                                alignFlag = st.unpack("<I", fp.read(4))[0]
                                driveName = self.Read(fp, 24).strip("\x00")
                                fp.read(32)
                                Delt = st.unpack("<d", fp.read(8))[0]
                                fp.read(seglen - 76)
                                self.comments.append(
                                    "Drive %s: align flag %d" % (driveName, alignFlag)
                                )
                                self.comments.append(f"Drive {driveName}: delta {Delt:f}")
                                driveNo += 1
                            else:
                                fp.read(seglen - 8)
                        if segtype == 0 or segtype == 160:  # read data block
                            self.idstring = self.dnames[nBank]
                            fp.read(28)
                            self.meta["ScanType"] = self.Read(fp, 24).strip("\x00")
                            if self.meta["ScanType"] not in [
                                "Locked Coupled",
                                "Unlocked Coupled",
                                "Detector Scan",
                            ]:
                                return False
                            fp.read(16)
                            startAngle = st.unpack("<d", fp.read(8))[0]
                            self.meta["startAngle"] = "%.4f" % startAngle
                            stepSize = st.unpack("<d", fp.read(8))[0]
                            self.meta["stepSize"] = "%.4f" % stepSize
                            Nsteps = st.unpack("<I", fp.read(4))[0]
                            self.meta["Nsteps"] = "%d" % Nsteps
                            self.meta["stepTime(ms)"] = st.unpack("<f", fp.read(4))[0]
                            fp.read(4)
                            self.meta["generatorVoltage(kV)"] = st.unpack("<f", fp.read(4))[0]
                            self.meta["generatorCurrent(mA)"] = st.unpack("<f", fp.read(4))[0]
                            fp.read(4)
                            self.meta["usedWave"] = st.unpack("<d", fp.read(8))[0]
                            fp.read(16)
                            datumSize = st.unpack("<I", fp.read(4))[0]
                            hdrSize = st.unpack("<I", fp.read(4))[0]
                            fp.read(16)
                            if self.meta["ScanType"] in [
                                "Locked Coupled",
                                "Unlocked Coupled",
                                "Detector Scan",
                            ]:
                                while hdrSize > 0:
                                    segtype = st.unpack("<I", fp.read(4))[0]
                                    seglen = max(st.unpack("<I", fp.read(4))[0], 8)
                                    if segtype == 50:
                                        fp.read(4)
                                        segName = self.Read(fp, 24).strip("\x00")
                                        if segName in [
                                            "Theta",
                                            "2Theta",
                                            "Chi",
                                            "Phi",
                                            "BeamTranslation",
                                            "Z-Drive",
                                            "Divergence Slit",
                                        ]:
                                            fp.read(20)
                                            self.meta["start %s" % segName] = (
                                                "%.4f" % (st.unpack("<d", fp.read(8))[0])
                                            )
                                            fp.read(seglen - 64)
                                        else:
                                            fp.read(seglen - 36)
                                    else:
                                        fp.read(seglen - 8)
                                    hdrSize -= seglen
                                # end of reading scan header
                                pos = fp.tell()
                                fp.seek(pos - 16)
                                self.meta["Temperature"] = st.unpack("<f", fp.read(4))[0]
                                if (
                                    self.meta["Temperature"] > 7.0
                                ):  # one raw4 file had int4='9999' in this place & <7K unlikely for lab data
                                    self.Sample["Temperature"] = self.meta["Temperature"]
                                try:
                                    self.Sample["Omega"] = float(self.meta["start Theta"])
                                except:  # noqa
                                    pass
                                fp.read(12)
                                x = np.array([startAngle + i * stepSize for i in range(Nsteps)])
                                y = np.zeros_like(x)
                                y *= np.nan
                                # datalab-specific edit: accumulate y's until we run out and leave the rest padded with NaN
                                for i in range(Nsteps):
                                    try:
                                        y[i] = max(1.0, st.unpack("<f", fp.read(4))[0])
                                    except struct.error:
                                        warnings.warn(
                                            f"Bruker RAW file {filename} appears to be truncated or incomplete, could only read {i} of {Nsteps} expected steps."
                                        )
                                        break

                                w = 1.0 / y
                                if nBank == blockNum - 1:
                                    self.powderdata = [
                                        x,
                                        y,
                                        w,
                                        np.zeros(Nsteps),
                                        np.zeros(Nsteps),
                                        np.zeros(Nsteps),
                                    ]
                                    for item in self.meta:
                                        self.comments.append(f"{item} = {str(self.meta[item])}")
                                    self.repeat = True
                                    if nBank == self.numbanks - 1:
                                        self.repeat = False
                                    return True
                            else:
                                self.meta["Unknown range/scan type"] = True
                                fp.read(hdrSize)
                                fp.read(datumSize * Nsteps)
                        nBank += 1
                else:
                    return False
                self.repeat = False
                return True

    reader = raw_ReaderClass()
    reader.selections = []
    reader.numbanks = 0
    if not reader.ContentsValidator(filename):
        raise RuntimeError(
            f"Failed to validate Bruker RAW file {filename}: {getattr(reader, 'errors', 'unknown error')}"
        )
    read = reader.Reader(filename, blocknum=1)
    if not read:
        raise RuntimeError(f"Failed to read Bruker RAW file {filename}.")

    metadata = reader.meta

    # Source information (wavelengths, anode, date) is recorded by the vendored reader
    # as "key=value" comment strings; add these to the metadata without
    # overwriting the keys extracted directly from the scan header.
    comment_keys = {"Ka1", "Ka2", "Ka2/Ka1", "Kb", "Ka mean", "Anode", "Date", "Time", "Date/Time"}
    for comment in reader.comments:
        key, sep, value = comment.partition("=")
        if sep and key in comment_keys and key not in metadata:
            metadata[key] = value.strip().strip("\x00").strip()
    for key, value in reader.Sample.items():
        metadata.setdefault(f"Sample {key}", value)

    if reader.meta.get("usedWave") is not None:
        try:
            metadata["wavelength"] = float(reader.meta["usedWave"])
        except ValueError:
            pass

    return pd.DataFrame(
        {"twotheta": reader.powderdata[0], "intensity": reader.powderdata[1]}
    ), metadata


def parse_bruker_brml(filename: str) -> pd.DataFrame:
    """Reads a Bruker BRML file (zipped XML) and returns a pandas DataFrame with columns
    twotheta and intensity.

    Parameters:
        filename: The file to read.

    Returns:
        A DataFrame with columns "twotheta" and "intensity", among others.

    """

    from xml.etree import ElementTree as ET

    with zipfile.ZipFile(filename, "r") as zip_ref:
        # Find the first RawData XML file in the archive
        raw_data_files = sorted(
            f for f in zip_ref.namelist() if re.match(r"Experiment\d+/RawData\d+\.xml", f)
        )
        if not raw_data_files:
            raise FileNotFoundError("No RawData XML file found in the .brml archive.")

        with zip_ref.open(raw_data_files[0]) as f:
            tree = ET.fromstring(f.read().decode("utf-8"))  # noqa: S314

    # Find the DataRoute with measured data
    data_route = tree.find(".//DataRoute[@RouteFlag='Measured']")
    if data_route is None:
        data_route = tree.find(".//DataRoute")
    if data_route is None:
        raise ValueError("No DataRoute element found in the BRML raw data file.")

    # Datum CSV layout: time_per_step, unknown_flag, <axis1>, <axis2>, ..., intensity
    # Column positions are determined from the ScanAxisInfo elements.
    scan_axes = data_route.findall(".//ScanAxisInfo")
    axis_names = [ax.get("AxisId") for ax in scan_axes]

    twotheta_col = None
    for i, name in enumerate(axis_names):
        if name == "TwoTheta":
            twotheta_col = i + 2  # offset past time_per_step and flag columns
            break

    if twotheta_col is None:
        raise ValueError(f"No TwoTheta axis found in BRML scan axes (found: {axis_names}).")

    intensity_col = 2 + len(axis_names)

    eff_time = float(data_route.findtext(".//TimePerStepEffective", default="0"))

    datums = data_route.findall("Datum")
    if not datums:
        raise ValueError("No Datum elements found in the BRML raw data file.")

    twotheta = np.empty(len(datums))
    intensity = np.empty(len(datums))
    for i, datum in enumerate(datums):
        parts = datum.text.split(",")  # type: ignore[union-attr]
        twotheta[i] = float(parts[twotheta_col])
        # Normalize intensity by actual/effective time ratio (as in GSAS-II)
        time_per_step = float(parts[0])
        intensity[i] = (
            float(parts[intensity_col]) * time_per_step / eff_time
            if eff_time
            else float(parts[intensity_col])
        )

    return pd.DataFrame({"twotheta": twotheta, "intensity": intensity})


# Metadata extraction
#
# Each function below returns a dictionary of fields compatible with
# `pydatalab.apps.xrd.models.XRDMetadata`, containing only the fields
# that could be found in the file. They are kept separate from the
# pattern parsers above so that the existing parser signatures are unchanged.


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value) -> int | None:
    value = _to_float(value)
    return int(value) if value is not None else None


def _to_str(value) -> str | None:
    if value is None:
        return None
    value = str(value).strip().strip("\x00").strip()
    return value or None


def _to_datetime(value) -> datetime | None:
    value = _to_str(value)
    if value is None:
        return None
    # Some formats record sub-microsecond precision (e.g., 7 decimal places in .brml)
    # or a trailing 'Z', which `fromisoformat` does not accept on all supported Python versions
    value = re.sub(r"(\.\d{6})\d+", r"\1", value).replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    # Ignore placeholder timestamps, e.g., `0001-01-01T00:00:00`
    if dt.year < 1900:
        return None
    return dt


def _finalize_metadata(metadata: dict) -> dict:
    """Derive the scan duration from the timestamps where possible, and drop empty values."""
    start, end = metadata.get("scan_start_time"), metadata.get("scan_end_time")
    if metadata.get("scan_duration_s") is None and start is not None and end is not None:
        try:
            metadata["scan_duration_s"] = (end - start).total_seconds()
        except TypeError:
            # e.g., mixing timezone-aware and naive datetimes
            pass
    return {k: v for k, v in metadata.items() if v is not None}


def parse_xrdml_metadata(filename: str | Path) -> dict:
    """Extract measurement metadata from a PANalytical XRDML file.

    Parameters:
        filename: The file to parse.

    Returns:
        A dictionary of fields compatible with `XRDMetadata`.

    """
    from xml.etree import ElementTree as ET

    root = ET.parse(filename).getroot()  # noqa: S314

    def text(path: str, node) -> str | None:
        # XRDML elements are namespaced by schema version, so match any namespace
        element = node.find("/".join(f"{{*}}{p}" for p in path.split("/")))
        return element.text if element is not None else None

    metadata: dict = {"source_format": "xrdml"}

    measurement = root.find(".//{*}xrdMeasurement")
    if measurement is None:
        return metadata

    used_wavelength = measurement.find("{*}usedWavelength")
    if used_wavelength is not None:
        intended = _to_str(used_wavelength.get("intended"))
        metadata["radiation_type"] = intended
        metadata["wavelength_kalpha1"] = _to_float(text("kAlpha1", used_wavelength))
        metadata["wavelength_kalpha2"] = _to_float(text("kAlpha2", used_wavelength))
        metadata["wavelength_kbeta"] = _to_float(text("kBeta", used_wavelength))
        metadata["kalpha2_ratio"] = _to_float(text("ratioKAlpha2KAlpha1", used_wavelength))
        if intended and "beta" in intended.lower():
            metadata["wavelength"] = metadata["wavelength_kbeta"]

    tube = measurement.find(".//{*}xRayTube")
    if tube is not None:
        metadata["anode_material"] = _to_str(text("anodeMaterial", tube))
        metadata["tube_voltage_kV"] = _to_float(text("tension", tube))
        metadata["tube_current_mA"] = _to_float(text("current", tube))

    metadata["goniometer_radius_mm"] = _to_float(text("incidentBeamPath/radius", measurement))

    detector = measurement.find(".//{*}detector")
    if detector is not None:
        metadata["detector"] = _to_str(detector.get("name"))

    for entry in root.findall("{*}comment/{*}entry"):
        if entry.text and entry.text.startswith("Diffractometer system="):
            metadata["instrument"] = _to_str(entry.text.split("=", 1)[1])

    metadata["sample_name"] = _to_str(text("sample/name", root))

    scan = measurement.find("{*}scan")
    if scan is not None:
        metadata["scan_mode"] = _to_str(scan.get("mode"))
        metadata["scan_type"] = _to_str(scan.get("scanAxis"))
        metadata["scan_start_time"] = _to_datetime(text("header/startTimeStamp", scan))
        metadata["scan_end_time"] = _to_datetime(text("header/endTimeStamp", scan))
        metadata["operator"] = _to_str(text("header/author/name", scan))
        for positions in scan.findall(".//{*}positions"):
            if positions.get("axis") == "2Theta":
                metadata["start_angle"] = _to_float(text("startPosition", positions))
                metadata["end_angle"] = _to_float(text("endPosition", positions))
        metadata["time_per_step_s"] = _to_float(text("dataPoints/commonCountingTime", scan))
        intensities = scan.find(".//{*}intensities")
        if intensities is None:
            intensities = scan.find(".//{*}counts")
        if intensities is not None and intensities.text:
            n_steps = len(intensities.text.split())
            metadata["n_steps"] = n_steps
            start, end = metadata.get("start_angle"), metadata.get("end_angle")
            if start is not None and end is not None and n_steps > 1:
                metadata["step_size"] = (end - start) / (n_steps - 1)

    return _finalize_metadata(metadata)


def parse_rasx_metadata(filename: str | Path) -> dict:
    """Extract measurement metadata from a Rigaku RASX archive.

    Parameters:
        filename: The file to parse.

    Returns:
        A dictionary of fields compatible with `XRDMetadata`.

    """
    from xml.etree import ElementTree as ET

    metadata: dict = {"source_format": "rasx"}

    with zipfile.ZipFile(filename, "r") as zip_ref:
        # NB: Rigaku spell this file "MesurementConditions"; accept either spelling
        conditions_files = sorted(
            f for f in zip_ref.namelist() if re.match(r"Data\d+/Mea?surementConditions\d+\.xml", f)
        )
        if not conditions_files:
            return metadata
        with zip_ref.open(conditions_files[0]) as f:
            root = ET.fromstring(f.read().decode("utf-8-sig"))  # noqa: S314

    metadata["instrument"] = _to_str(root.findtext("GeneralInformation/SystemName"))
    metadata["operator"] = _to_str(root.findtext("GeneralInformation/Operator"))
    metadata["sample_name"] = _to_str(root.findtext("GeneralInformation/SampleName"))

    generator = root.find(".//XrayGenerator")
    if generator is not None:
        wave_type = _to_str(generator.findtext("WaveType"))
        metadata["radiation_type"] = wave_type
        metadata["anode_material"] = _to_str(generator.findtext("TargetName"))
        metadata["tube_voltage_kV"] = _to_float(generator.findtext("Voltage"))
        metadata["tube_current_mA"] = _to_float(generator.findtext("Current"))
        metadata["wavelength_kalpha1"] = _to_float(generator.findtext("WavelengthKalpha1"))
        metadata["wavelength_kalpha2"] = _to_float(generator.findtext("WavelengthKalpha2"))
        metadata["wavelength_kbeta"] = _to_float(generator.findtext("WavelengthKbeta"))
        if wave_type and wave_type.lower().startswith("kb"):
            metadata["wavelength"] = metadata["wavelength_kbeta"]

    for category in root.iter("Category"):
        if category.get("Name") == "Detector":
            metadata["detector"] = _to_str(category.get("SelectedUnit"))

    scan = root.find("ScanInformation")
    if scan is not None:
        metadata["scan_type"] = _to_str(scan.findtext("AxisName"))
        metadata["scan_mode"] = _to_str(scan.findtext("Mode"))
        metadata["start_angle"] = _to_float(scan.findtext("Start"))
        metadata["end_angle"] = _to_float(scan.findtext("Stop"))
        metadata["step_size"] = _to_float(scan.findtext("Step"))
        metadata["n_steps"] = _to_int(scan.findtext("DataCount"))
        speed = _to_float(scan.findtext("Speed"))
        if speed is not None and _to_str(scan.findtext("SpeedUnit")) == "deg/min":
            metadata["scan_speed_deg_per_min"] = speed
            if speed > 0 and metadata.get("step_size"):
                metadata["time_per_step_s"] = 60 * metadata["step_size"] / speed
        metadata["scan_start_time"] = _to_datetime(scan.findtext("StartTime"))
        metadata["scan_end_time"] = _to_datetime(scan.findtext("EndTime"))

    return _finalize_metadata(metadata)


def parse_bruker_brml_metadata(filename: str | Path) -> dict:
    """Extract measurement metadata from a Bruker BRML archive.

    Parameters:
        filename: The file to parse.

    Returns:
        A dictionary of fields compatible with `XRDMetadata`.

    """
    from xml.etree import ElementTree as ET

    metadata: dict = {"source_format": "brml"}

    with zipfile.ZipFile(filename, "r") as zip_ref:
        names = zip_ref.namelist()
        raw_data_files = sorted(f for f in names if re.match(r"Experiment\d+/RawData\d+\.xml", f))
        if not raw_data_files:
            return metadata
        with zip_ref.open(raw_data_files[0]) as f:
            root = ET.fromstring(f.read().decode("utf-8"))  # noqa: S314

        container = None
        container_files = sorted(
            f for f in names if re.match(r"Experiment\d+/DataContainer\.xml", f)
        )
        if container_files:
            with zip_ref.open(container_files[0]) as f:
                container = ET.fromstring(f.read().decode("utf-8"))  # noqa: S314

    def value(node, path: str) -> str | None:
        element = node.find(path)
        return element.get("Value") if element is not None else None

    tube = root.find(".//Tube")
    if tube is not None:
        metadata["wavelength_kalpha1"] = _to_float(value(tube, "WaveLengthAlpha1"))
        metadata["wavelength_kalpha2"] = _to_float(value(tube, "WaveLengthAlpha2"))
        metadata["wavelength_kbeta"] = _to_float(value(tube, "WaveLengthBeta"))
        metadata["kalpha2_ratio"] = _to_float(value(tube, "WaveLengthRatio"))
        metadata["anode_material"] = _to_str(tube.findtext("TubeMaterial"))
        metadata["tube_voltage_kV"] = _to_float(value(tube, "Generator/Voltage"))
        metadata["tube_current_mA"] = _to_float(value(tube, "Generator/Current"))

    metadata["goniometer_radius_mm"] = _to_float(value(root, ".//Radius"))
    metadata["scan_start_time"] = _to_datetime(root.findtext("TimeStampStarted"))
    metadata["scan_end_time"] = _to_datetime(root.findtext("TimeStampFinished"))

    data_route = root.find(".//DataRoute[@RouteFlag='Measured']")
    if data_route is None:
        data_route = root.find(".//DataRoute")
    scan_info = data_route.find("ScanInformation") if data_route is not None else None
    if scan_info is not None:
        metadata["scan_type"] = _to_str(scan_info.get("VisibleName"))
        metadata["scan_mode"] = _to_str(scan_info.findtext("ScanModeVisibleName"))
        metadata["n_steps"] = _to_int(scan_info.findtext("MeasurementPoints"))
        # Prefer the effective time per step, which accounts for all channels of a PSD
        metadata["time_per_step_s"] = _to_float(
            scan_info.findtext("TimePerStepEffective")
        ) or _to_float(scan_info.findtext("TimePerStep"))
        for axis in scan_info.findall(".//ScanAxisInfo"):
            if axis.get("AxisId") == "TwoTheta":
                metadata["start_angle"] = _to_float(axis.findtext("Start"))
                metadata["end_angle"] = _to_float(axis.findtext("Stop"))
                metadata["step_size"] = _to_float(axis.findtext("Increment"))

    detector = root.find(".//Detectors/InfoData")
    if detector is not None:
        metadata["detector"] = _to_str(detector.get("VisibleName"))

    for item in root.iter("InfoItem"):
        if item.get("Name") == "SampleName":
            metadata["sample_name"] = _to_str(item.get("Value"))
        elif item.get("Name") == "User":
            metadata["operator"] = _to_str(item.get("Value"))

    if container is not None:
        metadata["instrument"] = _to_str(
            container.findtext(".//InstrumentDescription/DeviceTypeDesc")
        ) or _to_str(container.findtext(".//InstrumentDescription/InstrumentName"))

    return _finalize_metadata(metadata)


def bruker_raw_metadata(raw_metadata: dict) -> dict:
    """Convert the metadata dictionary returned by `parse_bruker_raw` into
    fields compatible with `XRDMetadata`.

    Parameters:
        raw_metadata: The metadata returned by `parse_bruker_raw`.

    Returns:
        A dictionary of fields compatible with `XRDMetadata`.

    """
    metadata: dict = {"source_format": "raw"}
    metadata["wavelength"] = _to_float(raw_metadata.get("usedWave"))
    metadata["wavelength_kalpha1"] = _to_float(raw_metadata.get("Ka1"))
    metadata["wavelength_kalpha2"] = _to_float(raw_metadata.get("Ka2"))
    metadata["wavelength_kbeta"] = _to_float(raw_metadata.get("Kb"))
    metadata["kalpha2_ratio"] = _to_float(raw_metadata.get("Ka2/Ka1"))
    metadata["anode_material"] = _to_str(raw_metadata.get("Anode"))
    metadata["tube_voltage_kV"] = _to_float(raw_metadata.get("generatorVoltage(kV)"))
    metadata["tube_current_mA"] = _to_float(raw_metadata.get("generatorCurrent(mA)"))
    metadata["scan_type"] = _to_str(raw_metadata.get("ScanType"))
    metadata["start_angle"] = _to_float(raw_metadata.get("startAngle"))
    metadata["step_size"] = _to_float(raw_metadata.get("stepSize"))
    metadata["n_steps"] = _to_int(raw_metadata.get("Nsteps"))
    step_time_ms = _to_float(raw_metadata.get("stepTime(ms)"))
    metadata["time_per_step_s"] = step_time_ms / 1000 if step_time_ms is not None else None
    if metadata["start_angle"] is not None and metadata["step_size"] and metadata["n_steps"]:
        metadata["end_angle"] = (
            metadata["start_angle"] + (metadata["n_steps"] - 1) * metadata["step_size"]
        )
    metadata["temperature_K"] = _to_float(raw_metadata.get("Sample Temperature"))
    metadata["goniometer_radius_mm"] = _to_float(raw_metadata.get("Sample Gonio. radius"))

    date, time = _to_str(raw_metadata.get("Date")), _to_str(raw_metadata.get("Time"))
    if date and time:
        # Bruker RAW v3/v4 dates are written as MM/DD/YYYY in the instrument's local time,
        # with no timezone recorded, so the result is deliberately left naive
        try:
            metadata["scan_start_time"] = datetime.strptime(  # noqa: DTZ007
                f"{date} {time}", "%m/%d/%Y %H:%M:%S"
            )
        except ValueError:
            pass

    return _finalize_metadata(metadata)


# Patterns for scraping metadata from the free-text headers of .xy/.xye/.dat files.
# Each regex is applied to each header line (case-insensitively), and its first
# capture group is taken as the value of the given `XRDMetadata` field.
_NUMBER = r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)"
TEXT_HEADER_PATTERNS: tuple[tuple[str, str], ...] = (
    (rf"wavelength[^=:\d]*[=:]?\s*{_NUMBER}", "wavelength"),
    (rf"lambda[^=:\d]*[=:]\s*{_NUMBER}", "wavelength"),
    (rf"temp(?:erature)?\s*\(K\)\s*[=:]\s*{_NUMBER}", "temperature_K"),
    (rf"time per step\s*\(s(?:ec)?\)\s*[=:]\s*{_NUMBER}", "time_per_step_s"),
    (rf"start 2theta[^=:]*[=:]\s*{_NUMBER}", "start_angle"),
    (rf"end 2theta[^=:]*[=:]\s*{_NUMBER}", "end_angle"),
    (rf"actual 2theta step[^=:]*[=:]\s*{_NUMBER}", "step_size"),
    (r'anode:\s*"([^"]+)"', "anode_material"),
    (r'scantype:\s*"([^"]+)"', "scan_type"),
    (r"user sample name\s*=\s*(.+)$", "sample_name"),
)
_NUMERIC_HEADER_FIELDS = {
    "wavelength",
    "temperature_K",
    "time_per_step_s",
    "start_angle",
    "end_angle",
    "step_size",
}


def parse_text_header_metadata(header: str | None, source_format: str | None = None) -> dict:
    """Scrape metadata from the free-text header of a plain-text pattern file
    (.xy, .xye, .dat), as written by, e.g., beamline software or DIFFRAC.EVA exports.

    Only a small set of commonly-seen key-value patterns are recognised
    (see `TEXT_HEADER_PATTERNS`).

    Parameters:
        header: The header text preceding the data.
        source_format: The file extension to record as the source format.

    Returns:
        A dictionary of fields compatible with `XRDMetadata`.

    """
    metadata: dict = {"source_format": source_format}
    if not header:
        return _finalize_metadata(metadata)

    for line in header.splitlines():
        for pattern, field in TEXT_HEADER_PATTERNS:
            if metadata.get(field) is not None:
                continue
            match = re.search(pattern, line, flags=re.IGNORECASE)
            if not match:
                continue
            value: str | float | None = match.group(1)
            if field in _NUMERIC_HEADER_FIELDS:
                value = _to_float(value)
                # Ignore implausible wavelengths, e.g., an unrelated number on the same line
                if field == "wavelength" and value is not None and not 0.01 < value < 5:
                    continue
            else:
                value = _to_str(value)
            metadata[field] = value

    return _finalize_metadata(metadata)


# Peak picking


def pick_peaks(
    two_theta: np.ndarray,
    signal: np.ndarray,
    prominence: float = 0.05,
    min_separation: float = 0.1,
    max_peaks: int = 100,
) -> np.ndarray:
    """Find peaks in a (baseline-subtracted, normalized) diffraction pattern.

    Parameters:
        two_theta: The 2θ values (°) of the pattern.
        signal: The signal to search for peaks in, normalized to a maximum of 1.
        prominence: The minimum prominence of a peak, relative to the maximum of the signal.
        min_separation: The minimum separation between peaks in 2θ (°).
        max_peaks: The maximum number of peaks to return, keeping the most prominent.

    Returns:
        The indices of the peaks in the pattern, in ascending order.

    """
    from scipy.signal import find_peaks

    two_theta = np.asarray(two_theta, dtype=float)
    signal = np.nan_to_num(np.asarray(signal, dtype=float), nan=0.0)
    if len(signal) < 3:
        return np.array([], dtype=int)

    step = float(np.median(np.abs(np.diff(two_theta))))
    distance = max(1, int(round(min_separation / step))) if step > 0 else 1
    indices, properties = find_peaks(signal, prominence=prominence, distance=distance)

    if len(indices) > max_peaks:
        keep = np.argsort(properties["prominences"])[::-1][:max_peaks]
        indices = indices[keep]

    return np.sort(indices)


def describe_peaks(
    two_theta: np.ndarray, signal: np.ndarray, indices: np.ndarray | list[int]
) -> dict:
    """Describe the peaks at the given indices of a pattern, as fields
    compatible with `PeakInformation`.

    Parameters:
        two_theta: The 2θ values (°) of the pattern.
        signal: The signal used to measure peak heights and widths.
        indices: The indices of the peaks in the pattern.

    Returns:
        A dictionary of peak positions, intensities and full-widths at half maximum (°),
        with widths of `None` where they could not be determined.

    """
    from scipy.signal import peak_widths

    two_theta = np.asarray(two_theta, dtype=float)
    signal = np.nan_to_num(np.asarray(signal, dtype=float), nan=0.0)
    indices = np.asarray(indices, dtype=int)

    widths: list[float | None] = [None] * len(indices)
    if len(indices):
        with warnings.catch_warnings():
            # Manually placed peaks may not be local maxima, which scipy warns about
            warnings.simplefilter("ignore")
            width_samples, _, left, right = peak_widths(signal, indices, rel_height=0.5)
        sample_positions = np.arange(len(two_theta))
        left_tt = np.interp(left, sample_positions, two_theta)
        right_tt = np.interp(right, sample_positions, two_theta)
        widths = [
            float(abs(right - left)) if width > 0 and np.isfinite(width) else None
            for width, left, right in zip(width_samples, left_tt, right_tt)
        ]

    return {
        "positions": [float(two_theta[i]) for i in indices],
        "intensities": [float(signal[i]) for i in indices],
        "widths": widths,
    }
