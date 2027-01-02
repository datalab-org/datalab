# This file was edited with the assistance of an AI model and requires human review from the contributor.
"""The XRD block plots one or more powder diffraction patterns, with simple
baseline corrections, conversion to Q and d, and comparison with patterns
simulated from crystal structures (CIF files).

## Supported formats

PANalytical `.xrdml`, Rigaku `.rasx`, Bruker `.raw` and `.brml`, plain-text
`.xy`/`.xye`/`.dat`/`.asc` patterns, and `.cif` structures (simulated on a
0.01° 2θ grid between 5 and 90°).

## Metadata

Measurement metadata is read from each file where available and shown alongside
the plot, keyed by filename (see
`XRDMetadata`). This includes the source
(anode, Kα1/Kα2/Kβ wavelengths and the Kα2/Kα1 ratio, tube voltage and current),
the scan (range, step size, number of points, time per step, speed, start/end
times and duration) and the instrument, detector, operator, sample name and
temperature. Plain-text files are searched for a small set of common header
entries (e.g., a calibrated wavelength in beamline headers).

## Wavelength

The single wavelength used to convert 2θ into Q and d is chosen per file:

1. a wavelength set on the block by the user, if it differs from the default (Cu Kα1, 1.5406 Å);
2. otherwise, the wavelength recorded in the file (Kα1 for laboratory sources with a doublet);
3. otherwise, the default.

Simulated patterns use the user's wavelength if set, otherwise that of the first
measured pattern in the block, so that they can be compared directly.

## Rebinning

Patterns sampled more finely than 0.01° in 2θ (e.g., synchrotron data) are
rebinned for display: `intensity` (and the baselines and normalisations derived
from it) holds the rebinned signal, while `counts` always holds the raw measurement.

## Peaks

Peaks are picked automatically in each measured pattern (from the baseline-subtracted,
normalized intensity) and stored with their positions, heights and widths in the block's
`computed.peak_data`, keyed by file ID. To edit them, toggle "Edit peaks" below the plot:
clicking adds a peak at the nearest maximum, and clicking an existing peak removes it.
"Save peaks" stores the edited peaks, which are then kept in place of automatic peak
picking (marked `manual`) until "Reset to automatic" is used.

## Caching

The parsed pattern and metadata of each uploaded file are cached alongside it
(as `<filename>_cached.xrd.parquet`) and reused until the file changes. Remotely
synced ("live") files are not cached.

## Mappings to NeXus and pdCIF

Each field of `XRDMetadata` declares the
corresponding NeXus term (as a path in NXDL class notation, using the base classes
and the contributed `NXxrd_pan` application definition) and pdCIF data name (DDLm,
with DDL1 aliases), so that metadata can be translated with
`export_mapped` and
`import_mapped`. CIF has no Kα1/Kα2
fields; a doublet is written as a two-row `_diffrn_radiation_wavelength` loop with
relative weights.

"""

from .blocks import XRDBlock

__all__ = ("XRDBlock",)
