#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
VolumeExitCloningActor.

A 140 keV point source in a water box, a detector beside it. Analog: the
box and one detector. Clones: the gammas that exit the box are cloned to 3
copies of (box + detector) placed far away, one of them rotated, one with a
weight 0.5, and with two subsets of events. Each copy must give the analog
spectrum, times its weight and the fraction of the events of its subsets.
A water slab stands between the box and each detector. Then the same with
acceptance boxes (the slab and the detector of each copy): the clones whose
line misses them are not created, the spectra are unchanged (no scatter
outside the boxes: vacuum). Last, the actor attached to a vacuum envelope
around the box that also covers the place of the slab (no slab at the
origin): with clone_at="exit" the clones start on the envelope, after the
place of the slab, and miss it (more counts, checked); with
clone_at="step_start" they start where the gammas leave the box, and cross
the slab of their copy as in the analog.
"""

import numpy as np
import uproot
from scipy.spatial.transform import Rotation

import opengate as gate
from opengate.tests import utility

cm = gate.g4_units.cm
m = gate.g4_units.m
keV = gate.g4_units.keV

# clone k: translation, rotation, weight
CLONES = [
    ([0, 0, 3 * m], Rotation.identity().as_matrix(), 1.0),
    ([0, 0, -3 * m], Rotation.from_euler("z", 90, degrees=True).as_matrix(), 1.0),
    ([0, 3 * m, 0], Rotation.from_euler("y", 30, degrees=True).as_matrix(), 0.5),
]
# event i is cloned to the subset i mod 2: clone 0 gets all the events,
# clones 1 and 2 half of them
SUBSETS = [[0, 1], [0, 2]]
# expected factor of each clone against the analog
EXPECTED = [1.0, 0.5, 0.25]
SEED = 123
DETECTOR_POSITION = np.array([15 * cm, 0, 0])
SLAB_POSITION = np.array([7.5 * cm, 0, 0])
BOXES_CENTER = np.array([11 * cm, 0, 0])


def add_box_and_detector(sim, suffix, translation, rotation):
    box = sim.add_volume("Box", f"box{suffix}")
    box.size = [10 * cm] * 3
    box.material = "G4_WATER"
    box.translation = list(translation)
    box.rotation = rotation
    det = sim.add_volume("Box", f"detector{suffix}")
    det.size = [1 * cm, 10 * cm, 10 * cm]
    det.material = "G4_SODIUM_IODIDE"
    det.translation = list(rotation @ DETECTOR_POSITION + np.array(translation))
    det.rotation = rotation
    slab = sim.add_volume("Box", f"slab{suffix}")
    slab.size = [2 * cm, 10 * cm, 10 * cm]
    slab.material = "G4_WATER"
    slab.translation = list(rotation @ SLAB_POSITION + np.array(translation))
    slab.rotation = rotation
    return box, det


def add_singles(sim, det, mode):
    hc = sim.add_actor("DigitizerHitsCollectionActor", f"hits_{det.name}")
    hc.attached_to = det.name
    hc.output_filename = ""
    hc.attributes = [
        "TotalEnergyDeposit",
        "PostPosition",
        "PreStepUniqueVolumeID",
        "GlobalTime",
        "Weight",
        "EventID",
    ]
    sc = sim.add_actor("DigitizerAdderActor", f"singles_{det.name}")
    sc.attached_to = det.name
    sc.input_digi_collection = hc.name
    sc.policy = "EnergyWinnerPosition"
    sc.output_filename = f"test168_{mode}.root"
    return sc


def run(paths, mode, number_of_primaries):
    sim = gate.Simulation()
    sim.number_of_threads = 1
    sim.random_seed = 321 if mode == "analog" else SEED
    sim.output_dir = paths.output
    sim.progress_bar = False

    sim.world.size = [10 * m] * 3
    sim.world.material = "G4_Galactic"

    source = sim.add_source("GenericSource", "source")
    source.particle = "gamma"
    source.energy.mono = 140 * keV
    source.position.type = "sphere"
    source.position.radius = 1 * cm
    source.direction.type = "iso"
    source.number_of_primaries = number_of_primaries

    singles = []
    identity = Rotation.identity().as_matrix()
    if mode == "analog":
        box, det = add_box_and_detector(sim, "", [0, 0, 0], identity)
        singles.append(add_singles(sim, det, mode))
        clone = None
    else:
        box = sim.add_volume("Box", "box")
        box.size = [10 * cm] * 3
        box.material = "G4_WATER"
        attached = box
        if mode.startswith("envelope"):
            # the envelope covers the place of the slab (only in the copies)
            attached = sim.add_volume("Box", "envelope")
            attached.size = [18 * cm] * 3
            attached.material = "G4_Galactic"
            box.mother = attached.name
        for k, (t, r, _) in enumerate(CLONES):
            _, det = add_box_and_detector(sim, f"_{k}", t, r)
            singles.append(add_singles(sim, det, mode))
        copy_id = sim.activate_auxiliary_attribute("SplitCopyIDAttribute", "copy_id")
        clone = sim.add_actor("VolumeExitCloningActor", "clone")
        clone.attached_to = attached.name
        if mode == "envelope_step_start":
            clone.clone_at = "step_start"
        clone.translations = [c[0] for c in CLONES]
        clone.rotations = [c[1] for c in CLONES]
        clone.weights = [c[2] for c in CLONES]
        clone.subsets = SUBSETS
        clone.copy_id_attribute = copy_id.name
        if mode == "clone_aa":
            clone.acceptance_boxes = [
                [
                    {
                        # the slab and the detector
                        "center": r @ BOXES_CENTER + np.array(t),
                        "size": [9 * cm, 10 * cm, 10 * cm],
                        "rotation": r,
                    }
                ]
                for t, r, _ in CLONES
            ]

    stats = sim.add_actor("SimulationStatisticsActor", "stats")
    sim.run(start_new_process=True)
    print(stats)
    counts = None
    if clone is not None:
        clone = sim.get_actor("clone")
        counts = (
            clone.number_of_cloned_particles,
            clone.number_of_clones,
            clone.number_of_rejected_clones,
        )
    return [s.get_output_path() for s in singles], [s.name for s in singles], counts


def weighted_spectrum(path, tree, bins):
    d = uproot.open(path)[tree].arrays(library="np")
    e = d["TotalEnergyDeposit"] / keV
    w = d["Weight"]
    h = np.histogram(e, bins=bins, weights=w)[0]
    # variance per event and bin (one event may give several singles)
    b = np.digitize(e, bins) - 1
    keys = d["EventID"].astype(np.int64) * len(bins) + b
    u, inv = np.unique(keys, return_inverse=True)
    s = np.bincount(inv, weights=w)
    var = np.bincount(u % len(bins), weights=s**2, minlength=len(bins))[:-1]
    return h, var


if __name__ == "__main__":
    paths = utility.get_default_test_paths(__file__, output_folder="test168")
    n_primaries = 200000

    fa, ta, _ = run(paths, "analog", n_primaries)
    bins = np.array([0, 60, 100, 120, 130, 135, 150])
    ha, va = weighted_spectrum(fa[0], ta[0], bins)

    is_ok = True
    for mode in ("clone", "clone_aa", "envelope_exit", "envelope_step_start"):
        fc, tc, counts = run(paths, mode, n_primaries)
        print(f"== {mode}")
        if mode == "envelope_exit":
            # the clones miss the slab: more counts in the peak than the analog
            hc, vc = weighted_spectrum(fc[0], tc[0], bins)
            z = (hc[-1] - ha[-1]) / np.sqrt(va[-1] + vc[-1])
            print(
                f"clone 0, peak: analog {ha[-1]:.1f} clone {hc[-1]:.1f} z {z:+.2f} (expected > 4)"
            )
            is_ok = is_ok and z > 4
            continue
        for k in range(len(CLONES)):
            hc, vc = weighted_spectrum(fc[k], tc[k], bins)
            f = EXPECTED[k]
            print(f"clone {k} (expected x{f}): bin (keV)  analog x f   clone   z")
            for i in range(len(bins) - 1):
                v = f**2 * va[i] + vc[i]
                if v == 0:
                    continue
                z = (hc[i] - f * ha[i]) / np.sqrt(v)
                print(
                    f"  {bins[i]:4.0f}-{bins[i + 1]:4.0f}  {f * ha[i]:9.1f} {hc[i]:9.1f}   {z:+.2f}"
                )
                is_ok = is_ok and abs(z) < 4
            z = (hc.sum() - f * ha.sum()) / np.sqrt(f**2 * va.sum() + vc.sum())
            print(f"  total      {f * ha.sum():9.1f} {hc.sum():9.1f}   {z:+.2f}")
            is_ok = is_ok and abs(z) < 4

        # each cloned gamma gives 2 clones (subsets of 2), never cloned again;
        # with the acceptance boxes most of them are not created
        n_cloned, n_clones, n_rejected = counts
        print(f"cloned gammas {n_cloned}, clones {n_clones}, rejected {n_rejected}")
        # (the original is killed: at most one cloned gamma per event)
        is_ok = is_ok and 0 < n_cloned <= n_primaries
        is_ok = is_ok and n_clones + n_rejected == 2 * n_cloned
        if mode != "clone_aa":
            is_ok = is_ok and n_rejected == 0
        else:
            is_ok = is_ok and n_rejected > n_clones

    utility.test_ok(is_ok)
