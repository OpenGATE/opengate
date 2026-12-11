#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Dose rate validation, part a: what the Geant4 ion source (analog mode) emits per
decay, against the decay data of the VRT modes (ENSDF, lines above 1 keV).

For each radionuclide: the photon and electron energy per decay of the parent.
The test fails if, above 1 keV, Geant4 and the decay data differ by more than
1 % for the photons or 3 % for the electrons (a part with less than 1 % of the
emitted energy is not tested: Y90 photons). The last column is the electron
ratio VRT / analog expected from the emissions alone (the VRT modes skip the
electrons below 1 keV): test158b corrects the VRT dose by it.
No patient data needed. About 2 min per radionuclide (2e5 decays, 1 thread).

Usage: test158a_dose_rate_emission.py [-n 2e5] [-t threads] [rad ...]
"""

import json

import click

from opengate.tests import utility
from test158_dose_rate_helpers import (
    NUCLIDES,
    db_emission,
    expected_vrt_ratio,
    g4_emission,
    geant4_version,
)

TOL = {"gamma": 0.01, "e-": 0.03}


@click.command()
@click.argument("rads", nargs=-1)
@click.option("-n", default=2e5, help="decays per radionuclide")
@click.option("-t", "--threads", default=1)
def go(rads, n, threads):
    paths = utility.get_default_test_paths(__file__, output_folder="test158_dose_rate")
    rads = rads or NUCLIDES
    print(f"Geant4 {geant4_version()}, {n:.2g} decays per radionuclide")
    print(
        f"{'':7s} {'':6s} {'G4 all':>8s} {'G4>=1keV':>9s} {'data':>8s} "
        f"{'data/G4>=1-1':>12s} {'data/G4all-1':>12s}   (keV per decay)"
    )
    is_ok = True
    results = {}
    for rad in rads:
        g = g4_emission(rad, n, threads, paths.output)
        db = db_emission(rad)
        ratio = expected_vrt_ratio(g, rad)
        results[rad] = {"g4": g, "data": db, "expected_vrt_ratio": ratio}
        for part in ("gamma", "e-"):
            p = g["parent"][part]
            d = db[part]["E"]
            rel = d / p["E_ge1"] - 1 if p["E_ge1"] > 0 else 0.0
            # a part with less than 1 % of the energy is not tested (Y90 photons)
            total = sum(g["parent"][x]["E"] for x in ("gamma", "e-"))
            ok = abs(rel) <= TOL[part] or p["E"] < 0.01 * total
            is_ok = is_ok and ok
            print(
                f"{rad:7s} {part:6s} {p['E']:8.2f} {p['E_ge1']:9.2f} {d:8.2f} "
                f"{100 * rel:+11.2f}% {100 * (ratio[part] - 1):+11.2f}%  "
                f"{'ok' if ok else 'FAIL'}"
            )
        dd = g["daughters"]
        if dd["gamma"]["n"] + dd["e-"]["n"] > 0:
            print(
                f"{rad:7s} daughters (later than 1 ms): gamma {dd['gamma']['E']:.2f} "
                f"keV, e- {dd['e-']['E']:.2f} keV per decay (not in the reference)"
            )
    f = paths.output / "emission.json"
    f.write_text(json.dumps(results, indent=1))
    print(
        f"Tolerance (above 1 keV): photons {100 * TOL['gamma']} %, electrons {100 * TOL['e-']} %"
    )
    print(f"Output: {f}")
    utility.test_ok(is_ok)


if __name__ == "__main__":
    go()
