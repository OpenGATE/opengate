"""
Deep dive 001 (regular navigation): the folders of the study.

DD001_WORK (default: ./dd001_work) holds data/, results/ and figures/.
Each one can be set apart with DD001_DATA, DD001_RESULTS, DD001_FIGURES.
"""

import os
import pathlib

WORK = pathlib.Path(os.environ.get("DD001_WORK", "dd001_work"))
DATA = pathlib.Path(os.environ.get("DD001_DATA", WORK / "data"))
RESULTS = pathlib.Path(os.environ.get("DD001_RESULTS", WORK / "results"))
FIGURES = pathlib.Path(os.environ.get("DD001_FIGURES", WORK / "figures"))
