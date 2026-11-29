#!/usr/bin/env python3
"""
Deep dive 001 (regular navigation): analysis of the dose runs
(RESULTS/dose/*/summary.json), navigation and step split.

Per run: tracking time, steps per event, VOI mean doses, median relative
uncertainty in the voxels above 10 % of the max dose (in the body),
efficiency 1 / (sigma^2 T).
Per pair (regular vs nested, same mode, grid, tol, n, seed): speed-up,
VOI dose ratio, voxel z = (D_r - D_n) / sqrt(s_r^2 + s_n^2) in the
voxels above 10 % of the max (mean, std: expected 0, 1 when the dose is
the same; the two runs have different random sequences).
Output: RESULTS/dose_summary.json and a printed table.
"""

import json
import click
import numpy as np
import SimpleITK as sitk
from dd001_config import DATA, RESULTS


def read(f):
    return sitk.GetArrayFromImage(sitk.ReadImage(str(f))).astype(np.float64)


def load(run_dir, voi, vois):
    s = json.load(open(run_dir / "summary.json"))
    d = read(run_dir / "output_dose.mhd")
    u = read(run_dir / "output_dose_uncertainty.mhd")
    s["dose"] = d
    s["sigma"] = u * d
    m = d > 0.1 * d.max()
    s["mask10"] = m
    s["u_median10"] = float(np.median(u[m]))
    s["eff"] = 1 / (s["u_median10"] ** 2 * s["duration_s"])
    s["steps_per_event"] = s["steps"] / max(s["events"], 1)
    s["voi_dose"] = {}
    for k, v in vois.items():
        mk = voi == int(k)
        if mk.sum() == 0:
            continue
        # uncertainty of the VOI mean, voxels assumed independent (lower bound)
        s["voi_dose"][v["name"]] = (
            float(d[mk].mean()),
            float(np.sqrt((s["sigma"][mk] ** 2).sum()) / mk.sum()),
        )
    return s


@click.command()
@click.option("--pattern", default="*", help="glob on the run folders")
def go(pattern):
    data = DATA
    voi = read(data / "voi_4mm.mhd").astype(int)
    vois = json.load(open(data / "data_info.json"))["voi"]
    runs = {}
    for f in sorted((RESULTS / "dose").glob(pattern)):
        if (f / "summary.json").exists() and (f / "output_dose.mhd").exists():
            runs[f.name] = load(f, voi, vois)

    def variant(s):
        return s["nav"] + ("+split" if s.get("split") else "")

    print(
        f"{'mode':9s} {'grid':6s} {'tol':>5s} {'mat':>4s} {'variant':14s} {'T (s)':>8s} "
        f"{'steps/ev':>9s} {'u10 %':>6s} {'eff':>9s}"
    )
    for n, s in sorted(
        runs.items(),
        key=lambda x: (
            x[1]["mode"],
            x[1]["grid"],
            x[1]["tol"],
            variant(x[1]),
            x[1]["seed"],
        ),
    ):
        print(
            f"{s['mode']:9s} {s['grid']:6s} {s['tol']:5g} {s['materials']:4d} {variant(s):14s} "
            f"{s['duration_s']:8.1f} {s['steps_per_event']:9.1f} {100 * s['u_median10']:6.2f} "
            f"{s['eff']:9.3g}  s{s['seed']}"
        )

    def compare(a_name, b_name, kind):
        r, q = runs[a_name], runs[b_name]
        m = q["mask10"] | r["mask10"]
        z = (r["dose"][m] - q["dose"][m]) / np.sqrt(
            r["sigma"][m] ** 2 + q["sigma"][m] ** 2 + 1e-300
        )
        ratios = {}
        for k in r["voi_dose"]:
            a, sa = r["voi_dose"][k]
            b, sb = q["voi_dose"][k]
            if b > 0 and a > 0:
                ratios[k] = (a / b, a / b * np.hypot(sa / a, sb / b))
        return {
            "kind": kind,
            "a": variant(r),
            "b": variant(q),
            "mode": r["mode"],
            "grid": r["grid"],
            "tol": r["tol"],
            "n": r["n"],
            "seed": r["seed"],
            "speedup": q["duration_s"] / r["duration_s"],
            "step_ratio": r["steps"] / q["steps"],
            "eff_ratio": r["eff"] / q["eff"],
            "z_mean": float(z.mean()),
            "z_std": float(z.std()),
            "voi_ratio": ratios,
            "T_a": r["duration_s"],
            "T_b": q["duration_s"],
            "u10_a": r["u_median10"],
            "u10_b": q["u_median10"],
        }

    pairs = []
    for n, r in runs.items():
        # regular vs nested, same split setting
        if r["nav"] == "regular":
            nn = n.replace("_regular", "_nested", 1)
            if nn in runs:
                pairs.append(compare(n, nn, "nav"))
        # split vs no split, same navigation
        if r.get("split"):
            nn = n.replace("_split", "", 1)
            if nn in runs:
                pairs.append(compare(n, nn, "split"))
    print()
    print(
        f"{'a / b':32s} {'grid':6s} {'tol':>5s} {'speed-up':>8s} {'steps':>6s} {'eff':>6s} "
        f"{'z mean':>7s} {'z std':>6s}  VOI ratio a/b"
    )
    for p in sorted(
        pairs,
        key=lambda p: (p["kind"], p["mode"], p["grid"], p["tol"], p["a"], p["seed"]),
    ):
        vr = " ".join(
            f"{k[:6]} {v[0]:.3f}" for k, v in list(p["voi_ratio"].items())[:5]
        )
        print(
            f"{p['a'] + ' / ' + p['b']:32s} {p['grid']:6s} {p['tol']:5g} {p['speedup']:8.2f} "
            f"{p['step_ratio']:6.2f} {p['eff_ratio']:6.2f} {p['z_mean']:+7.3f} {p['z_std']:6.3f}  {vr}  s{p['seed']}"
        )
    out = {
        "runs": {
            n: {k: v for k, v in s.items() if k not in ("dose", "sigma", "mask10")}
            for n, s in runs.items()
        },
        "pairs": pairs,
    }
    with open(RESULTS / "dose_summary.json", "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    go()
