#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
VolumeEntrySplittingActor + SplitCopyIDAttribute + adder group_by_attribute.

A 208 keV gamma beam through a lead plate onto a CdTe crystal, with an adder.
The gammas are split at the entry of the crystal (x10). The weighted
spectrum of the singles must agree with the analog one. Without the
grouping by copy, the copies of one gamma are added together by the adder:
singles above 208 keV appear (checked as well, it shows why the grouping is
needed).
"""

import numpy as np
import uproot

import opengate as gate
from opengate.tests import utility


def run(paths, mode, n_split, number_of_primaries):
    sim = gate.Simulation()
    sim.number_of_threads = 1
    sim.random_seed = 4567 + n_split
    sim.output_dir = paths.output
    sim.progress_bar = False

    cm = gate.g4_units.cm
    keV = gate.g4_units.keV

    sim.world.size = [1 * gate.g4_units.m] * 3
    sim.world.material = "G4_AIR"

    head = sim.add_volume("Box", "head")
    head.size = [10 * cm, 10 * cm, 5 * cm]
    head.material = "G4_AIR"

    plate = sim.add_volume("Box", "plate")
    plate.mother = head.name
    plate.size = [10 * cm, 10 * cm, 0.05 * cm]
    plate.translation = [0, 0, -1 * cm]
    plate.material = "G4_Pb"

    crystal = sim.add_volume("Box", "crystal")
    crystal.mother = head.name
    crystal.size = [10 * cm, 10 * cm, 0.6 * cm]
    crystal.translation = [0, 0, 1 * cm]
    crystal.material = "G4_CADMIUM_TELLURIDE"

    source = sim.add_source("GenericSource", "beam")
    source.particle = "gamma"
    source.energy.mono = 208 * keV
    source.position.type = "disc"
    source.position.radius = 2 * cm
    source.position.translation = [0, 0, -20 * cm]
    source.direction.type = "momentum"
    source.direction.momentum = [0, 0, 1]
    source.number_of_primaries = number_of_primaries

    hits_attributes = [
        "TotalEnergyDeposit",
        "PostPosition",
        "PreStepUniqueVolumeID",
        "GlobalTime",
        "Weight",
        "EventID",
    ]
    group = ""
    if mode != "analog":
        copy_id = sim.activate_auxiliary_attribute("SplitCopyIDAttribute", "copy_id")
        hits_attributes.append(copy_id.name)
        split = sim.add_actor("VolumeEntrySplittingActor", "split")
        split.attached_to = head.name
        split.split_volumes = [crystal.name]
        split.splitting_factor = n_split
        split.copy_id_attribute = copy_id.name
        if mode == "split":
            group = copy_id.name

    hc = sim.add_actor("DigitizerHitsCollectionActor", "hits")
    hc.attached_to = crystal.name
    hc.output_filename = ""
    hc.attributes = hits_attributes

    sc = sim.add_actor("DigitizerAdderActor", "singles")
    sc.attached_to = crystal.name
    sc.input_digi_collection = hc.name
    sc.policy = "EnergyWinnerPosition"
    sc.group_by_attribute = group
    sc.output_filename = f"test167_singles_{mode}.root"

    # the same hits read by pixel (charge induction, no induction: plain
    # readout by pixel), grouped by copy as well
    px = sim.add_actor("DigitizerChargeInductionActor", "pixels")
    px.attached_to = crystal.name
    px.input_digi_collection = hc.name
    px.pixel_size = [2.5 * gate.g4_units.mm, 2.5 * gate.g4_units.mm]
    px.number_of_pixels = [40, 40]
    px.neighbours = 0
    px.tables = "unit"
    px.signal_threshold = 0
    px.group_by_attribute = group
    px.output_filename = f"test167_pixels_{mode}.root"

    stats = sim.add_actor("SimulationStatisticsActor", "stats")
    sim.run(start_new_process=True)
    print(stats)
    return sc.get_output_path(), px.get_output_path()


def weighted_spectrum(path, bins, tree="singles"):
    d = uproot.open(path)[tree].arrays(library="np")
    e = d["TotalEnergyDeposit"] / gate.g4_units.keV
    w = d["Weight"]
    h = np.histogram(e, bins=bins, weights=w)[0]
    # variance: the copies of one gamma are correlated, so sum the weights
    # per event and bin first (Poisson per event)
    ev = d["EventID"]
    b = np.digitize(e, bins) - 1
    var = np.zeros(len(bins) - 1)
    keys = ev.astype(np.int64) * len(bins) + b
    u, inv = np.unique(keys, return_inverse=True)
    s = np.bincount(inv, weights=w)
    ub = u % len(bins)
    for i in range(len(bins) - 1):
        var[i] = np.sum(s[ub == i] ** 2)
    return h, var, e, w


if __name__ == "__main__":
    paths = utility.get_default_test_paths(__file__, output_folder="test167")
    n = 10
    n_primaries = 100000

    f_analog, p_analog = run(paths, "analog", 1, n_primaries)
    f_split, p_split = run(paths, "split", n, n_primaries)
    f_nogroup, p_nogroup = run(paths, "split_no_group", n, n_primaries)

    bins = np.array([0, 50, 100, 150, 180, 200, 204, 212, 230])
    ha, va, ea, wa = weighted_spectrum(f_analog, bins)
    hs, vs, es, ws = weighted_spectrum(f_split, bins)
    hn, vn, en, wn = weighted_spectrum(f_nogroup, bins)

    is_ok = True
    print("bin (keV)       analog    split     (split - analog) / sigma")
    for i in range(len(bins) - 1):
        if va[i] + vs[i] == 0:
            # empty in both (above the photopeak)
            print(f"{bins[i]:4.0f}-{bins[i + 1]:4.0f}  {ha[i]:9.1f} {hs[i]:9.1f}")
            continue
        z = (hs[i] - ha[i]) / np.sqrt(va[i] + vs[i])
        print(
            f"{bins[i]:4.0f}-{bins[i + 1]:4.0f}  {ha[i]:9.1f} {hs[i]:9.1f}   {z:+.2f}"
        )
        is_ok = is_ok and abs(z) < 4
    za = (hs.sum() - ha.sum()) / np.sqrt(va.sum() + vs.sum())
    print(f"total      {ha.sum():9.1f} {hs.sum():9.1f}   {za:+.2f}")
    is_ok = is_ok and abs(za) < 4

    # weights of the split singles: 1/n, 1/n^2 for the gammas that enter the
    # crystal again (split again), 1 for the electrons (not split)
    u, c = np.unique(np.round(ws, 9), return_counts=True)
    print(f"weights of the split singles: {dict(zip(u, c))}")
    f = np.mean(np.isclose(ws, 1 / n))
    ok = f > 0.99 and np.all(
        np.isclose(ws, 1 / n) | np.isclose(ws, 1 / n**2) | np.isclose(ws, 1)
    )
    print(f"fraction with the weight 1/{n}: {f:.4f} {ok}")
    is_ok = is_ok and ok

    # variance reduction of the split run (photopeak bin)
    print(f"variance, photopeak: analog {va[6]:.1f}, split {vs[6]:.1f}")
    is_ok = is_ok and vs[6] < va[6]

    # without the grouping, copies are summed: singles above 208 keV
    above_g = np.sum(es > 212)
    above_n = np.sum(en > 212)
    print(f"singles above 212 keV: grouped {above_g}, not grouped {above_n}")
    is_ok = is_ok and above_g == 0 and above_n > 0

    # the same with the charge induction actor (signals per pixel)
    ha, va, ea, wa = weighted_spectrum(p_analog, bins, "pixels")
    hs, vs, es, ws = weighted_spectrum(p_split, bins, "pixels")
    hn, vn, en, wn = weighted_spectrum(p_nogroup, bins, "pixels")
    print("pixels: bin (keV)  analog    split     (split - analog) / sigma")
    for i in range(len(bins) - 1):
        if va[i] + vs[i] == 0:
            continue
        z = (hs[i] - ha[i]) / np.sqrt(va[i] + vs[i])
        print(
            f"{bins[i]:4.0f}-{bins[i + 1]:4.0f}  {ha[i]:9.1f} {hs[i]:9.1f}   {z:+.2f}"
        )
        is_ok = is_ok and abs(z) < 4
    above_g = np.sum(es > 212)
    above_n = np.sum(en > 212)
    print(f"pixel signals above 212 keV: grouped {above_g}, not grouped {above_n}")
    is_ok = is_ok and above_g == 0 and above_n > 0

    utility.test_ok(is_ok)
