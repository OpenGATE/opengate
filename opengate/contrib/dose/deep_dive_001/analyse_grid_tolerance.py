#!/usr/bin/env python3
"""
Deep dive 001 (regular navigation): does the CT grid or the tolerance
change the dose?

Regular + split (and nested for e-), 5e7 decays, seeds 11 and 12. Reference:
native CT, tolerance 0.01. Per variant: VOI mean dose ratio to the
reference (mean of the 2 seeds; uncertainty from the seed spread of both),
and the voxel ratio in the voxels above 10 % of the max (median, 5-95 %
percentiles), with its noise level (seed 11 vs 12 of the reference).
Output: RESULTS/grid_tolerance_<mode>.json.
"""

import json
import click
import numpy as np
import SimpleITK as sitk
from dd001_config import DATA, RESULTS

# (grid, navigation, tolerance); the first one is the reference
VARIANTS = {
    "gamma_tle": [
        ("native", "regular", 0.01),
        ("native", "regular", 0.05),
        ("native", "regular", 0.2),
        ("native", "regular", 0.5),
        ("s25", "regular", 0.05),
        ("s25", "regular", 0.2),
        ("s5", "regular", 0.05),
        ("s5", "regular", 0.2),
        # other resampling: block mean, nearest neighbour
        ("s25mean", "regular", 0.05),
        ("s25nn", "regular", 0.05),
        ("s5mean", "regular", 0.05),
        ("s5nn", "regular", 0.05),
    ],
    "e-": [
        ("native", "regular", 0.01),
        ("native", "nested", 0.05),
        ("native", "regular", 0.05),
        ("native", "regular", 0.2),
        ("s25mean", "regular", 0.05),
        ("s5mean", "regular", 0.05),
        ("s5nn", "regular", 0.05),
    ],
}
SEEDS = (11, 12)


def read(f):
    return sitk.GetArrayFromImage(sitk.ReadImage(str(f))).astype(np.float64)


def run_dir(mode, grid, nav, tol, seed):
    return RESULTS / "dose" / f"{mode}_{grid}_{nav}_split_tol{tol:g}_n5e07_s{seed}"


@click.command()
@click.option("--mode", default="gamma_tle", type=click.Choice(list(VARIANTS)))
def go(mode):
    voi = read(DATA / "voi_4mm.mhd").astype(int)
    vois = json.load(open(DATA / "data_info.json"))["voi"]
    doses = {}
    variants = [v for v in VARIANTS[mode] if run_dir(mode, *v, SEEDS[1]).exists()]
    for v in variants:
        doses[v] = [read(run_dir(mode, *v, s) / "output_dose.mhd") for s in SEEDS]
    ref = doses[variants[0]]
    ref_mean = 0.5 * (ref[0] + ref[1])
    mask = ref_mean > 0.1 * ref_mean.max()
    # voxel noise: seed 11 vs 12 of the reference
    noise = ref[0][mask] / ref[1][mask]
    print(
        f"reference seed 11 / 12, voxels > 10 % max ({mask.sum()}): "
        f"5-95 % [{np.percentile(noise, 5):.3f}, {np.percentile(noise, 95):.3f}]"
    )
    res = {
        "voxel_noise_p5_p95": [
            float(np.percentile(noise, 5)),
            float(np.percentile(noise, 95)),
        ]
    }

    def voi_means(d):
        return {
            v["name"]: d[voi == int(k)].mean()
            for k, v in vois.items()
            if (voi == int(k)).any()
        }

    ref_v = [voi_means(d) for d in ref]
    names = list(ref_v[0])
    print(f"{'variant':18s} " + " ".join(f"{n[:8]:>14s}" for n in names))
    for v in variants:
        g, nav, t = v
        d = doses[v]
        dv = [voi_means(x) for x in d]
        row = {}
        for n in names:
            a = 0.5 * (dv[0][n] + dv[1][n])
            b = 0.5 * (ref_v[0][n] + ref_v[1][n])
            # 1 sigma of a 2-seed mean ~ |x1 - x2| / 2
            sa = abs(dv[0][n] - dv[1][n]) / 2
            sb = abs(ref_v[0][n] - ref_v[1][n]) / 2
            r = a / b
            row[n] = (float(r), float(r * np.hypot(sa / a, sb / b)))
        mean = 0.5 * (d[0] + d[1])
        vr = mean[mask] / ref_mean[mask]
        res[f"{g}_{nav}_{t}"] = {
            "voi": row,
            "voxel_ratio_median": float(np.median(vr)),
            "voxel_ratio_p5_p95": [
                float(np.percentile(vr, 5)),
                float(np.percentile(vr, 95)),
            ],
        }
        print(
            f"{g + ' ' + nav[:3] + ' ' + str(t):18s} "
            + " ".join(f"{row[n][0]:7.4f}+-{row[n][1]:.3f}" for n in names)
            + f"  voxels median {np.median(vr):.4f} [{np.percentile(vr, 5):.3f}, {np.percentile(vr, 95):.3f}]"
        )
    with open(RESULTS / f"grid_tolerance_{mode}.json", "w") as f:
        json.dump(res, f, indent=1)


if __name__ == "__main__":
    go()
