#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Dose rate validation, part b: the VRT modes of opengate_dose_rate (e- and
gamma_tle, the tool as used) against the analog reference (ion source, cut
0.1 mm), in the patient of the data folder, dose per decay in each VOI.

The reference is computed once on a cluster (test158c) and stored in the data
folder (reference_<rad>_<grid>.json), with what Geant4 emitted per decay in the
same build. The VRT modes read the ENSDF tables (lines above 1 keV); the Geant4
decay starts from ENSDF too, but computes the beta spectrum shape and the
atomic relaxation itself: they do not emit the same electron energy (Lu177:
-1.1 %, In111: -5.6 %). The
test corrects the VRT electron and photon parts by these emission ratios
(test158a), then compares with the reference: in each VOI (bowel excluded, gas
voxels), |VRT corrected / analog - 1| must be below 1.5 % + k sigma, k the
Student t quantile at 99.9 % (4.8 for 10 batches: few false failures over
the 19 VOI). The rest
is the transport: the photon part is 0.2 to 0.9 % above analog (TLE).

Each mode runs in batches (seeds seed, seed+1, ...): the uncertainty is the
standard error over the batches. The default sizes (10 batches) give about 0.15 % on the
liver; time: see the README.

Usage: test158b_dose_rate_vrt_vs_analog.py [rad ...] [--grid 2mm] [-t threads]
"""

import json

import click
import numpy as np
import scipy.stats

from opengate.tests import utility
from test158_dose_rate_helpers import (
    DATA,
    EXCLUDED_VOI,
    NUCLIDES,
    expected_vrt_ratio,
    geant4_version,
    reference_file,
    run_batches,
)

TOL = 0.015

# decays per batch (e-, gamma_tle): with 10 batches, about 0.15 % on the liver,
# 3 to 15 CPU min per mode (2 mm)
SIZES = {
    "Lu177": (4e5, 1.1e6),
    "Y90": (3e5, None),
    "Tc99m": (2e6, 1.7e5),
    "I131": (2e5, 3e5),
    "In111": (1e6, 1e5),
}


def compare(rad, grid, threads, batches, scale, output, data):
    ref = json.loads(reference_file(rad, grid, data).read_text())
    ne, ng = SIZES[rad]
    e = run_batches(rad, "e-", grid, ne * scale, threads, batches, output, data=data)
    g = None
    if ng is not None:
        g = run_batches(
            rad, "gamma_tle", grid, ng * scale, threads, batches, output, data=data
        )
    k = expected_vrt_ratio(ref["emission"], rad)
    ks = scipy.stats.t.ppf(1 - 0.001 / 2, batches - 1)
    print(
        f"\n{rad} {grid}: reference Geant4 {ref['geant4']} ({ref['decays']:.3g} "
        f"decays), this Geant4 {geant4_version()}"
    )
    print(
        f"expected VRT / analog from the emissions: electrons {100 * (k['e-'] - 1):+.2f} %, "
        f"photons {100 * (k['gamma'] - 1):+.2f} %"
    )
    print(
        f"{'VOI':13s} {'analog':>11s} {'VRT':>11s} {'raw':>8s} "
        f"{'corrected':>9s} {'+-':>6s} {'gamma':>6s}   (k = {ks:.2f})"
    )
    is_ok = True
    rows = []
    for name, r in ref["voi"].items():
        if name not in e["voi"]:
            continue
        de, ue = e["voi"][name]["dose_gy_per_decay"], e["voi"][name]["rel_unc"]
        dg, ug = (
            (g["voi"][name]["dose_gy_per_decay"], g["voi"][name]["rel_unc"])
            if g
            else (0.0, 0.0)
        )
        v = de + dg
        c = de / k["e-"] + dg / k["gamma"]
        u_vrt = np.hypot(ue * de, ug * dg) / v
        d0, u0 = r["dose_gy_per_decay"], r["rel_unc"]
        raw, corr = v / d0 - 1, c / d0 - 1
        u = (1 + corr) * np.hypot(u0, u_vrt)
        excluded = name in EXCLUDED_VOI
        ok = excluded or abs(corr) <= TOL + ks * u
        is_ok = is_ok and ok
        status = "excluded" if excluded else ("ok" if ok else "FAIL")
        print(
            f"{name:13s} {d0:11.4e} {v:11.4e} {100 * raw:+7.2f}% {100 * corr:+8.2f}% "
            f"{100 * u:5.2f}% {100 * dg / v:5.1f}%  {status}"
        )
        rows.append(
            {
                "voi": name,
                "analog": d0,
                "vrt": v,
                "raw": raw,
                "corrected": corr,
                "unc": u,
                "gamma_fraction": dg / v,
                "ok": bool(ok),
            }
        )
    for label, c in (("e-", e), ("gamma_tle", g)):
        if c:
            u = c["voi"]["liver"]["rel_unc"]
            t = c["duration_s"] * threads  # wall x threads
            print(
                f"{label:10s} {c['decays']:.3g} decays, {t:.0f} CPU s, liver {100 * u:.3f} %"
            )
    (output / f"compare_{rad}_{grid}.json").write_text(json.dumps(rows, indent=1))
    return is_ok


@click.command()
@click.argument("rads", nargs=-1)
@click.option("--grid", default="2mm", type=click.Choice(["2mm", "4mm"]))
@click.option("-t", "--threads", default=1, help="threads per batch")
@click.option("--batches", default=10)
@click.option("--scale", default=1.0, help="multiply the decays per batch")
@click.option("--data", default=str(DATA), help="data folder")
def go(rads, grid, threads, batches, scale, data):
    paths = utility.get_default_test_paths(__file__, output_folder="test158_dose_rate")
    rads = rads or NUCLIDES
    is_ok = True
    for rad in rads:
        ok = compare(rad, grid, threads, batches, scale, paths.output, data)
        print(f"{rad}: {'ok' if ok else 'FAIL'} (tolerance {100 * TOL} % + k sigma)")
        is_ok = is_ok and ok
    utility.test_ok(is_ok)


if __name__ == "__main__":
    go()
