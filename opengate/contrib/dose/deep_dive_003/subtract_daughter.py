#!/usr/bin/env python3
"""
Deep dive 003: the dose of the parent only, from an analog campaign that includes
a long-lived daughter (Geant4 follows the chain): parent - f x daughter
(dose per decay, VOIs), f = daughter decays per parent decay in Geant4
(I131 -> Xe131m: 0.010768, Geant4 11.4). Writes
<out>/merged.json (same format as merge_jobs.py; uncertainties in
quadrature).
Usage: subtract_daughter.py <parent campaign> <daughter campaign> <f> <out>
"""

import json
import pathlib
import sys

import numpy as np

p, d, f, out = sys.argv[1], sys.argv[2], float(sys.argv[3]), pathlib.Path(sys.argv[4])
P = json.loads((pathlib.Path(p) / "merged.json").read_text())
D = json.loads((pathlib.Path(d) / "merged.json").read_text())
roi = {}
for k, r in P["roi"].items():
    a, ua = r["dose_gy_per_decay"], (r["rel_unc"] or 0) * r["dose_gy_per_decay"]
    b, ub = (
        D["roi"][k]["dose_gy_per_decay"],
        (D["roi"][k]["rel_unc"] or 0) * D["roi"][k]["dose_gy_per_decay"],
    )
    v = a - f * b
    roi[k] = {
        "dose_gy_per_decay": v,
        "rel_unc": float(np.hypot(ua, f * ub) / v),
        "daughter_fraction": f * b / a,
    }
    print(f"{k:13s} daughter part {100 * f * b / a:5.2f} %")
P["roi"] = roi
P["daughter_subtracted"] = {"campaign": d, "fraction": f}
out.mkdir(parents=True, exist_ok=True)
(out / "merged.json").write_text(json.dumps(P, indent=1))
