#!/usr/bin/env python3
"""
Deep dive 001 (regular navigation): statistical uncertainty of the mean
organ dose, and the time to reach 1 %.

The dose runs of run_all.sh have two seeds (11, 12) per variant. For one
variant, the difference d of the organ mean dose between the seeds has a
variance 2 sigma^2. sigma is pooled over the variants of the native CT (their
doses differ by less than the noise). Then, with sigma ~ 1 / sqrt(N):
time for 1 % = T (sigma / 1 %)^2, T the tracking time of one run (1 thread).
For comparison: the uncertainty from the dose uncertainty image, with the
voxels taken as independent (too low with the TLE: one photon scores in
many voxels).
Output: RESULTS/organ_uncertainty.json.
"""

import json
import numpy as np
import SimpleITK as sitk
from dd001_config import DATA, RESULTS

# (mode, grid, navigation, tolerance): the variants pooled, all native CT
VARIANTS = {
    "gamma_tle": [
        ("native", "regular", 0.01),
        ("native", "regular", 0.05),
        ("native", "regular", 0.2),
        ("native", "regular", 0.5),
    ],
    "e-": [
        ("native", "nested", 0.05),
        ("native", "regular", 0.01),
        ("native", "regular", 0.05),
        ("native", "regular", 0.2),
    ],
}
SEEDS = (11, 12)
TARGET = 0.01


def read(f):
    return sitk.GetArrayFromImage(sitk.ReadImage(str(f))).astype(np.float64)


def run_dir(mode, grid, nav, tol, seed):
    return RESULTS / "dose" / f"{mode}_{grid}_{nav}_split_tol{tol:g}_n5e07_s{seed}"


def go():
    voi = read(DATA / "voi_4mm.mhd").astype(int)
    vois = json.load(open(DATA / "data_info.json"))["voi"]
    masks = {v["name"]: voi == int(k) for k, v in vois.items() if (voi == int(k)).any()}
    out = {}
    for mode, variants in VARIANTS.items():
        d2 = {n: [] for n in masks}
        indep = {n: [] for n in masks}
        times = []
        for v in variants:
            means = []
            for s in SEEDS:
                rd = run_dir(mode, *v, s)
                dose = read(rd / "output_dose.mhd")
                sig = read(rd / "output_dose_uncertainty.mhd") * dose
                times.append(json.load(open(rd / "summary.json"))["duration_s"])
                means.append({n: dose[m].mean() for n, m in masks.items()})
                for n, m in masks.items():
                    indep[n].append(
                        np.sqrt((sig[m] ** 2).sum()) / m.sum() / dose[m].mean()
                    )
            for n in masks:
                a, b = means[0][n], means[1][n]
                d2[n].append(((a - b) / (0.5 * (a + b))) ** 2)
        t = float(np.mean(times))
        res = {"T_s": t, "decays": 5e7, "organs": {}}
        print(
            f"\n{mode}: 5e7 decays, T = {t:.0f} s per run (1 thread), {len(variants)} pairs"
        )
        print(f"{'organ':14s} {'sigma %':>8s} {'indep %':>8s} {'T for 1 % (s)':>14s}")
        for n in masks:
            sigma = float(np.sqrt(np.mean(d2[n]) / 2))
            ind = float(np.mean(indep[n]))
            t1 = t * (sigma / TARGET) ** 2
            res["organs"][n] = {"sigma": sigma, "sigma_independent": ind, "T_1pc_s": t1}
            print(f"{n:14s} {100 * sigma:8.3f} {100 * ind:8.3f} {t1:14.0f}")
        out[mode] = res
    with open(RESULTS / "organ_uncertainty.json", "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    go()
