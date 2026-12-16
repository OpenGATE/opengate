#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import numpy as np
import uproot

from opengate.utility import g4_units

# The schema FixedNMockGenerator's seven columns fill, in the order it returns
# them. A generator object has no manifest, so the actor's 'outputs' has to say
# this instead. The two transverse position columns are the model's own; the
# depth is a constant, since the mock emits everything at the module center.
MOCK_GENERATOR_OUTPUTS = [
    {"attribute": "PostPositionLocalModule", "component": "y", "unit": "mm"},
    {"attribute": "PostPositionLocalModule", "component": "z", "unit": "mm"},
    {"attribute": "Direction", "component": "x", "unit": "1"},
    {"attribute": "Direction", "component": "y", "unit": "1"},
    {"attribute": "Direction", "component": "z", "unit": "1"},
    {"attribute": "KineticEnergy", "unit": "MeV"},
    {"attribute": "GlobalTime", "unit": "ns", "semantics": "relative_to_hit"},
    {
        "attribute": "PostPositionLocalModule",
        "component": "x",
        "unit": "mm",
        "value": 0.0,
    },
]


class FixedNMockGenerator:
    """
    Mock generator for the tests. All photons of a hit get the x and y it was
    called with, direction +z, 3 eV and a delay of 1 ns. The columns are
    declared in MOCK_GENERATOR_OUTPUTS.
    """

    def __init__(self):
        self.call_count = 0

    def generate_batch(self, x, y, z, time, n_photons):
        self.call_count += 1
        X = np.full(n_photons, x)
        Y = np.full(n_photons, y)
        dX = np.zeros(n_photons)
        dY = np.zeros(n_photons)
        dZ = np.ones(n_photons)
        Ekine = np.full(n_photons, 3.0e-6)  # MeV, ~3 eV optical photon in BGO
        # a delay after the hit, not an absolute time: the actor adds the hit's
        # own GlobalTime to it (semantics 'relative_to_hit')
        Time = np.full(n_photons, 1.0)
        return X, Y, dX, dY, dZ, Ekine, Time


def check_output(output_root_path, hits_root_path):
    """
    Reads the actor output and checks that
      1. there are more photon rows than hits,
      2. GlobalTime is positive everywhere,
      3. every photon carries the GlobalTime of the hit its SourceHitIndex
         points to, plus the mock's 1 ns.
    Returns True if all checks pass.
    """
    ok = True

    with uproot.open(output_root_path) as f:
        tree_name = list(f.keys())[0]
        tree = f[tree_name]
        time = tree["GlobalTime"].array(library="np")
        src_idx = tree["SourceHitIndex"].array(library="np")
        n_output = len(time)

    with uproot.open(hits_root_path) as f:
        tree_name = list(f.keys())[0]
        tree = f[tree_name]
        edep = tree["TotalEnergyDeposit"].array(library="np")
        hit_time = tree["GlobalTime"].array(library="np")
        n_hits = len(edep)

    if n_output == 0:
        print(f"FAIL: output has 0 rows")
        ok = False
    elif n_output < n_hits:
        print(
            f"FAIL: output rows ({n_output}) < input hits ({n_hits}); "
            f"expected more photons than hits on average"
        )
        ok = False
    else:
        mean_per_hit = n_output / n_hits
        print(
            f"OK: {n_output} photon rows from {n_hits} hits "
            f"(mean {mean_per_hit:.1f} photons/hit)"
        )

    if np.any(time <= 0):
        print("FAIL: GlobalTime column contains non-positive values")
        ok = False
    else:
        print(f"OK: all GlobalTime values are positive (min={time.min():.3e})")

    # SourceHitIndex counts the hits that deposited energy (single thread, so
    # it starts at 0), and the mock delays every photon by 1 ns after its hit
    rows = np.flatnonzero(edep > 0)
    index = src_idx.astype(np.int64)
    if n_output and index.max() >= len(rows):
        print("FAIL: a SourceHitIndex points past the last hit")
        ok = False
    elif n_output:
        expected = hit_time[rows[index]] + 1.0 * g4_units.ns
        if not np.array_equal(time, expected):
            print("FAIL: photons do not carry the time of their own hit")
            ok = False
        else:
            print("OK: every photon carries the time of its own hit plus 1 ns")

    return ok
