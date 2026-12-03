#!/usr/bin/env python3
"""
Deep dive 003: merge the jobs of a campaign (run_dose.py --light, one folder per
job, same number of decays each). The jobs are the batches:
- dose per decay (Gy): mean of the jobs / decays per job;
- uncertainty: standard error of the mean over the jobs (relative), per
  voxel and per VOI (so the correlations between voxels are included).
Output, in <campaign>/: dose.mhd, dose_rel_unc.mhd, merged.json (VOI
doses per decay and their relative uncertainty, times, counts).
Usage: merge_jobs.py <campaign folder> [--clean] (--clean removes the job
dose images after the merge, the summaries are kept).
"""

import json
import pathlib

import click
import numpy as np
import SimpleITK as sitk


@click.command()
@click.argument("campaign")
@click.option("--clean", is_flag=True)
def go(campaign, clean):
    c = pathlib.Path(campaign)
    jobs = sorted(p for p in (c / "jobs").iterdir() if (p / "summary.json").exists())
    if not jobs:
        raise SystemExit(f"no finished job in {c}/jobs")
    sums = [json.loads((j / "summary.json").read_text()) for j in jobs]
    n = {s["n"] for s in sums}
    if len(n) != 1:
        raise SystemExit(f"different number of decays per job: {n}")
    n = n.pop()
    k = len(jobs)
    s1 = s2 = img0 = None
    for j in jobs:
        f = j / "output_dose.mhd"
        if not f.exists():
            continue
        img = sitk.ReadImage(str(f))
        a = sitk.GetArrayFromImage(img).astype(np.float64)
        if s1 is None:
            s1, s2, img0 = np.zeros_like(a), np.zeros_like(a), img
        s1 += a
        s2 += a * a
    out = {"jobs": k, "decays_per_job": n, "decays": n * k}
    if s1 is not None:
        mean = s1 / k
        var = np.maximum(s2 / k - mean**2, 0) * k / (k - 1)
        sem = np.sqrt(var / k)
        rel = np.divide(sem, mean, out=np.zeros_like(mean), where=mean > 0)
        for name, arr in (("dose", mean / n), ("dose_rel_unc", rel)):
            im = sitk.GetImageFromArray(arr.astype(np.float32))
            im.CopyInformation(img0)
            sitk.WriteImage(im, str(c / f"{name}.mhd"))
    # VOIs
    names = sums[0]["roi_dose_gy"].keys()
    roi = {}
    for name in names:
        v = np.array(
            [s["roi_dose_gy"][name] for s in sums if s["roi_dose_gy"][name] is not None]
        )
        if len(v) == 0:
            continue
        m = v.mean()
        roi[name] = {
            "dose_gy_per_decay": m / n,
            "rel_unc": (
                float(v.std(ddof=1) / np.sqrt(len(v)) / m)
                if m > 0 and len(v) > 1
                else None
            ),
        }
    out["roi"] = roi
    for key in ("duration_s", "init_s", "wall_s", "events", "steps", "tracks"):
        out[key] = float(np.sum([s[key] for s in sums]))
    first = sums[0]
    for key in ("rad", "mode", "grid", "cut_mm", "database", "ct"):
        out[key] = first[key]
    (c / "merged.json").write_text(json.dumps(out, indent=1))
    print(
        f"{c.name}: {k} jobs, {n * k:.3g} decays, tracking {out['duration_s'] / 3600:.2f} CPU h"
    )
    for name, r in roi.items():
        u = f"{100 * r['rel_unc']:.3f} %" if r["rel_unc"] is not None else "-"
        print(f"  {name:13s} {r['dose_gy_per_decay']:.4e} Gy/decay  +- {u}")
    if clean:
        for j in jobs:
            for f in j.glob("output_dose.*"):
                f.unlink()


if __name__ == "__main__":
    go()
