"""
Deep dive 003 (dose rate validation): the folders of the study.

DD003_WORK (default: ./dd003_work) holds data/, results/ and figures/.
Each one can be set apart with DD003_DATA, DD003_RESULTS, DD003_FIGURES.
- data/: the patient (as the data folder of the advanced test test158);
- results/: one folder per campaign (<rad>_<mode>_<grid>..., with merged.json,
  and dose.mhd for the profiles), emission.json (test158a);
- figures/: the figures and tables.rst.
"""

import os
import pathlib

WORK = pathlib.Path(os.environ.get("DD003_WORK", "dd003_work"))
DATA = pathlib.Path(os.environ.get("DD003_DATA", WORK / "data"))
RESULTS = pathlib.Path(os.environ.get("DD003_RESULTS", WORK / "results"))
FIGURES = pathlib.Path(os.environ.get("DD003_FIGURES", WORK / "figures"))
