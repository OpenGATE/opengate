#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Dose rate validation, part c: the analog reference of test158b. Long: run it on
a cluster, once per Geant4 version (Lu177, 2 mm: 100 jobs of 3e6 decays, about
1 CPU h each, 0.02 % on the liver).

The reference is ONE decay of the parent: the ion source, production cut
0.1 mm in the CT, nested navigation, DoseActor. A daughter that decays in the
same event is subtracted (I131: 1.077 % of the decays pass through Xe131m; its
reference is computed first, as a radionuclide of its own).

Steps (the jobs are the batches, the uncertainty is the SEM over the jobs):
  test158c_dose_rate_analog_reference.py Lu177 --job 0 --n 3e6   # one job, e.g. a slurm array task
  ...
  test158c_dose_rate_analog_reference.py Lu177 --merge            # reference_Lu177_2mm.json
--merge also runs the emission check of test158a (1e6 decays, a few min): the
reference stores what Geant4 emitted in the same build. The jobs are in
<output>/analog_<rad>_<grid>/job_NNN; --output can be a shared folder.
"""

import json
import pathlib

import click
import numpy as np

from opengate.tests import utility
from test158_dose_rate_helpers import (
    DATA,
    DAUGHTERS,
    g4_emission,
    geant4_version,
    merge_batches,
    reference_file,
    run_batch,
)


@click.command()
@click.argument("rad")
@click.option("--grid", default="2mm", type=click.Choice(["2mm", "4mm"]))
@click.option("--job", default=None, type=int, help="run this job (seed 1000 + job)")
@click.option("--n", default=3e6, help="decays per job")
@click.option("-t", "--threads", default=1)
@click.option("--merge", is_flag=True, help="merge the jobs into the reference")
@click.option("--emission-decays", default=1e6)
@click.option(
    "--output", default=None, help="folder of the jobs (default: tests output)"
)
@click.option(
    "--data", default=str(DATA), help="data folder (the reference is written there)"
)
def go(rad, grid, job, n, threads, merge, emission_decays, output, data):
    paths = utility.get_default_test_paths(__file__, output_folder="test158_dose_rate")
    out = pathlib.Path(output or paths.output) / f"analog_{rad}_{grid}"
    if job is not None:
        r = run_batch(
            rad, "analog", grid, n, threads, 1000 + job, out / f"job_{job:03d}", data
        )
        print(f"{rad} analog {grid} job {job}: {n:.3g} decays, {r['duration_s']:.0f} s")
    if not merge:
        return
    jobs = [json.loads(f.read_text()) for f in sorted(out.glob("job_*/batch.json"))]
    if len(jobs) < 2:
        raise SystemExit(f"{len(jobs)} job(s) in {out}: at least 2 are needed")
    if len({j["n"] for j in jobs}) != 1:
        raise SystemExit("the jobs have different numbers of decays")
    voi = merge_batches(jobs)
    ref = {
        "rad": rad,
        "grid": grid,
        "geant4": geant4_version(),
        "jobs": len(jobs),
        "decays": float(sum(j["n"] for j in jobs)),
        "duration_s": float(sum(j["duration_s"] for j in jobs)),
        "cut_mm": 0.1,
    }
    if rad in DAUGHTERS:
        d, f = DAUGHTERS[rad]
        dref = json.loads(reference_file(d, grid, data).read_text())
        for name, x in voi.items():
            y = dref["voi"][name]
            a, b = x["dose_gy_per_decay"], f * y["dose_gy_per_decay"]
            u = np.hypot(a * x["rel_unc"], b * y["rel_unc"]) / (a - b)
            voi[name] = {"dose_gy_per_decay": a - b, "rel_unc": float(u)}
        ref["daughter"] = {"name": d, "fraction": f, "decays": dref["decays"]}
    ref["voi"] = voi
    ref["emission"] = g4_emission(rad, emission_decays, threads, out)
    f = reference_file(rad, grid, data)
    f.write_text(json.dumps(ref, indent=1))
    print(f"{rad} {grid}: {len(jobs)} jobs, {ref['decays']:.3g} decays -> {f}")
    for name, x in voi.items():
        print(
            f"  {name:13s} {x['dose_gy_per_decay']:.4e} Gy/decay +- {100 * x['rel_unc']:.3f} %"
        )


if __name__ == "__main__":
    go()
