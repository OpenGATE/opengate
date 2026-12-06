#!/usr/bin/env python3
"""
Deep dive 003: mean dose per decay of a VOI, split by CT number (HU < -500 = gas,
else tissue), for merged campaigns (dose.mhd). Also the mass-weighted mean
(dose weighted by the voxel density from HU, rough: rho = 1 + HU/1000).
Usage: voi_split.py <data folder> <voi name> <campaign> [<campaign> ...]
"""

import json
import pathlib
import sys

import numpy as np
import SimpleITK as sitk

data = pathlib.Path(sys.argv[1])
name = sys.argv[2]
info = json.loads((data / "data_info.json").read_text())
ct = sitk.ReadImage(str(data / "ct_native.mhd"))
v = sitk.ReadImage(str(data / "voi_2mm.mhd"))
hu = sitk.GetArrayFromImage(
    sitk.Resample(ct, v, sitk.Transform(), sitk.sitkLinear, -1000)
)
va = sitk.GetArrayFromImage(v)
k = [k for k, x in info["grids"]["2mm"]["voi"].items() if x["name"] == name][0]
m = va == int(k)
gas = m & (hu < -500)
tis = m & (hu >= -500)
rho = np.clip(1 + hu / 1000, 0.001, None)
print(f"{name}: {m.sum()} voxels, gas {gas.sum()}")
for c in sys.argv[3:]:
    d = sitk.GetArrayFromImage(sitk.ReadImage(str(pathlib.Path(c) / "dose.mhd")))
    print(
        f"{pathlib.Path(c).name:28s} all {d[m].mean():.4e} tissue {d[tis].mean():.4e} "
        f"gas {d[gas].mean():.4e} mass-weighted {np.sum(d[m] * rho[m]) / rho[m].sum():.4e}"
    )
