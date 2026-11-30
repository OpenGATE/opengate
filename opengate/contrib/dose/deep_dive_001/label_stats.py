#!/usr/bin/env python3
"""
Deep dive 001 (regular navigation), step 3: statistics of the label image vs the HU tolerance, no
simulation.

For each CT grid and each density tolerance (HounsfieldUnit_to_material,
Schneider 2000 tables, as opengate_dose_rate):
- number of materials created and used in the image;
- p_a: fraction of the neighbour voxel pairs along axis a (both in the
  body) with different labels;
- predicted ratio of the number of geometry steps, regular / nested, for
  straight isotropic tracks in the body: nested makes one step per voxel
  boundary (sum_a |u_a| / s_a per mm), regular one per label change
  (sum_a p_a |u_a| / s_a), so R = sum_a p_a / s_a / sum_a 1 / s_a;
- mean run length (mm) between label changes for isotropic tracks (mean
  |u_a| = 1/2): 1 / sum_a (0.5 p_a / s_a).
Also a CT filtered by a 3x3x3 median (native grid).
Output: RESULTS/label_stats.json.
"""

import json
import numpy as np
import SimpleITK as sitk
import opengate as gate
from opengate.geometry.materials import HounsfieldUnit_to_material
from opengate.utility import get_data_folder
from dd001_config import DATA, RESULTS

TOLERANCES = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5]
GRIDS = ["native", "native_median", "s25", "s5"]


def hu_to_labels(ct_a, voxel_materials):
    """Same as ImageVolume.create_label_image for contiguous HU intervals:
    label 0 below the first interval and above the last one (the volume
    material), label i + 1 for the interval i."""
    vm = sorted(voxel_materials, key=lambda x: x[0])
    lows = np.array([v[0] for v in vm])
    assert np.allclose(lows[1:], [v[1] for v in vm][:-1]), "HU intervals not contiguous"
    bins = list(lows) + [vm[-1][1]]
    idx = np.digitize(ct_a, bins)  # 0 below, 1..n in, n+1 above
    idx[idx == len(bins)] = 0
    return idx.astype(np.uint16)


def change_fractions(lab, mask):
    p = []
    # numpy order z, y, x -> report x, y, z
    for axis in (2, 1, 0):
        sl0 = [slice(None)] * 3
        sl1 = [slice(None)] * 3
        sl0[axis] = slice(0, -1)
        sl1[axis] = slice(1, None)
        m = mask[tuple(sl0)] & mask[tuple(sl1)]
        d = lab[tuple(sl0)] != lab[tuple(sl1)]
        p.append(float(d[m].sum() / m.sum()))
    return p


def go():
    data = DATA
    out = RESULTS
    out.mkdir(parents=True, exist_ok=True)
    table_mat = str(get_data_folder() / "Schneider2000MaterialsTable.txt")
    table_den = str(get_data_folder() / "Schneider2000DensitiesTable.txt")
    gcm3 = gate.g4_units.g_cm3

    cts = {}
    for g in GRIDS:
        if g == "native_median":
            img = sitk.Median(sitk.ReadImage(str(data / "ct_native.mhd")), [1, 1, 1])
        else:
            img = sitk.ReadImage(str(data / f"ct_{g}.mhd"))
        cts[g] = (sitk.GetArrayFromImage(img), np.array(img.GetSpacing()))

    results = []
    for tol in TOLERANCES:
        sim = gate.Simulation()
        vm, mats = HounsfieldUnit_to_material(sim, tol * gcm3, table_mat, table_den)
        for g, (ct_a, sp) in cts.items():
            # body: outside was set to -1000 exactly (prepare_data.py)
            mask = ct_a != -1000
            lab = hu_to_labels(ct_a, vm)
            p = change_fractions(lab, mask)
            ratio = sum(pa / s for pa, s in zip(p, sp)) / sum(1 / s for s in sp)
            # isotropic directions: mean |u_a| = 1/2 per axis
            changes_per_mm = sum(0.5 * pa / s for pa, s in zip(p, sp))
            used = len(np.unique(lab[mask]))
            r = {
                "grid": g,
                "spacing": sp.tolist(),
                "tolerance_gcm3": tol,
                "materials_created": len(mats),
                "materials_used": int(used),
                "p_xyz": p,
                "step_ratio": ratio,
                "run_length_mm": 1 / changes_per_mm,
                "voxel_crossings_per_mm": float(sum(0.5 / s for s in sp)),
            }
            results.append(r)
            print(
                f"tol {tol:5.2f} {g:14s} materials {len(mats):4d} used {used:4d} "
                f"p {np.round(p, 3)} ratio {ratio:.3f} run {r['run_length_mm']:.1f} mm"
            )
    with open(out / "label_stats.json", "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    go()
