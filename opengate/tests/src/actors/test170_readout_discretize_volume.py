#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
DigitizerAdderActor and DigitizerReadoutActor with crystals at different
depths in the volume tree (discussion #1250), group_volume and
discretize_volume as lists of volumes.

Two structures: world > head > crystal (3x3 copies, depth 2), and
world > lid > holder > lidcrystal (2x2 copies, depth 3).

1. Adder without group_volume, attached to both crystals: the hits are
   grouped by crystal, whatever its depth: singles in both structures, all
   inside a crystal. A pileup (all events at time 0, 1 us window: all the singles of
   a volume pile up) gives one digi per hit crystal.
2. Adder and pileup with group_volume = [crystal, lidcrystal] (two depths):
   same singles and pileup as 1. Pileup with group_volume = [head, holder]:
   one digi per structure.
3. A list of group volumes that does not contain all the hits: error.
4. Readout with discretize_volume = "crystal", attached to both crystals:
   the hits in the lid crystals are not inside "crystal", the simulation
   stops (before: singles silently at the centre of the wrong volume).
5. Readout with discretize_volume = [crystal, lidcrystal]: all singles at
   the centre of a crystal, in both structures.
6. Readout on the head only, grouped by head (several crystals per single),
   energy-weighted centroid: the centroid may fall in the gap between two
   crystals. The single then goes to the nearest crystal among those of its
   hits: all singles are at a crystal centre, and these singles are counted.
7. Same, both structures, group_volume = [head, holder] and
   discretize_volume = [crystal, lidcrystal].
"""

import numpy as np
import uproot

import opengate as gate
from opengate.tests import utility

cm = gate.g4_units.cm
keV = gate.g4_units.keV

# crystal centres (z = 20 cm for the head, -20 cm for the lid)
head_pitch = 6 * cm
lid_pitch = 9 * cm


def create_simulation(paths, mode):
    sim = gate.Simulation()
    sim.number_of_threads = 1
    sim.random_seed = 123456
    sim.output_dir = paths.output
    sim.progress_bar = False
    sim.world.size = [2 * gate.g4_units.m] * 3
    sim.world.material = "G4_AIR"

    # structure 1: world > head > crystal (depth 2)
    head = sim.add_volume("Box", "head")
    head.size = [20 * cm, 20 * cm, 2 * cm]
    head.translation = [0, 0, 20 * cm]
    head.material = "G4_AIR"
    crystal = sim.add_volume("Box", "crystal")
    crystal.mother = head.name
    crystal.size = [5 * cm, 5 * cm, 1 * cm]
    crystal.material = "G4_SODIUM_IODIDE"
    crystal.translation = gate.geometry.utility.get_grid_repetition(
        [3, 3, 1], [head_pitch, head_pitch, 0]
    )

    # structure 2: world > lid > holder > lidcrystal (depth 3)
    lid = sim.add_volume("Box", "lid")
    lid.size = [20 * cm, 20 * cm, 4 * cm]
    lid.translation = [0, 0, -20 * cm]
    lid.material = "G4_AIR"
    holder = sim.add_volume("Box", "holder")
    holder.mother = lid.name
    holder.size = [18 * cm, 18 * cm, 3 * cm]
    holder.material = "G4_AIR"
    lidcrystal = sim.add_volume("Box", "lidcrystal")
    lidcrystal.mother = holder.name
    lidcrystal.size = [8 * cm, 8 * cm, 1 * cm]
    lidcrystal.material = "G4_SODIUM_IODIDE"
    lidcrystal.translation = gate.geometry.utility.get_grid_repetition(
        [2, 2, 1], [lid_pitch, lid_pitch, 0]
    )

    source = sim.add_source("GenericSource", "source")
    source.particle = "gamma"
    source.energy.mono = 511 * keV
    source.direction.type = "iso"
    source.number_of_primaries = 100000

    hits = sim.add_actor("DigitizerHitsCollectionActor", "Hits")
    hits.attributes = ["TotalEnergyDeposit", "PostPosition", "GlobalTime"]
    hits.attributes += ["PreStepUniqueVolumeID"]
    hits.output_filename = f"test170_{mode}.root"

    both = [crystal.name, lidcrystal.name]
    hits.attached_to = both
    if mode == "adder":
        singles = sim.add_actor("DigitizerAdderActor", "Singles")
        singles.policy = "EnergyWinnerPosition"
    elif mode == "adder_list":
        singles = sim.add_actor("DigitizerAdderActor", "Singles")
        singles.policy = "EnergyWinnerPosition"
        singles.group_volume = both
    elif mode == "adder_list_missing":
        # the lid crystals are not inside crystal or head
        singles = sim.add_actor("DigitizerAdderActor", "Singles")
        singles.policy = "EnergyWinnerPosition"
        singles.group_volume = [crystal.name, head.name]
    elif mode == "readout_both":
        singles = sim.add_actor("DigitizerReadoutActor", "Singles")
        singles.policy = "EnergyWeightedCentroidPosition"
        singles.discretize_volume = crystal.name
    elif mode == "readout_list":
        singles = sim.add_actor("DigitizerReadoutActor", "Singles")
        singles.policy = "EnergyWeightedCentroidPosition"
        singles.discretize_volume = both
    elif mode == "readout_gap":
        # head only, grouped by head
        hits.attached_to = crystal.name
        singles = sim.add_actor("DigitizerReadoutActor", "Singles")
        singles.policy = "EnergyWeightedCentroidPosition"
        singles.group_volume = head.name
        singles.discretize_volume = crystal.name
    else:
        # readout_gap_list: both structures, grouped by structure
        singles = sim.add_actor("DigitizerReadoutActor", "Singles")
        singles.policy = "EnergyWeightedCentroidPosition"
        singles.group_volume = [head.name, holder.name]
        singles.discretize_volume = both
    singles.attached_to = hits.attached_to
    singles.input_digi_collection = hits.name
    singles.output_filename = hits.output_filename

    if mode.startswith("adder"):
        # all events at time 0 (+ flight time, ns): all the singles of a group
        # volume pile up
        for name, group in [
            ("Pileup", both if mode == "adder_list" else None),
            ("PileupStructure", [head.name, holder.name]),
        ]:
            pileup = sim.add_actor("DigitizerPileupActor", name)
            pileup.attached_to = hits.attached_to
            pileup.input_digi_collection = singles.name
            pileup.output_filename = hits.output_filename
            pileup.time_window = 1 * gate.g4_units.us
            pileup.group_volume = group
    return sim, singles


def read_singles(paths, mode, tree="Singles"):
    f = uproot.open(paths.output / f"test170_{mode}.root")
    s = f[tree].arrays(library="np")
    return np.c_[s["PostPosition_X"], s["PostPosition_Y"], s["PostPosition_Z"]]


def inside_crystals(p, z0, pitch, n, size, thickness):
    """True for the positions inside one of the n x n crystals"""
    c = (np.arange(n) - (n - 1) / 2) * pitch
    ix = np.abs(p[:, 0, None] - c[None, :]).min(axis=1) <= size / 2 + 1e-6
    iy = np.abs(p[:, 1, None] - c[None, :]).min(axis=1) <= size / 2 + 1e-6
    iz = np.abs(p[:, 2] - z0) <= thickness / 2 + 1e-6
    return ix & iy & iz


def is_crystal_centre(p, z0, pitch, n):
    """True for the positions at the centre of one of the n x n crystals"""
    c = (np.arange(n) - (n - 1) / 2) * pitch
    dx = np.abs(p[:, 0, None] - c[None, :]).min(axis=1)
    dy = np.abs(p[:, 1, None] - c[None, :]).min(axis=1)
    return (dx < 1e-6) & (dy < 1e-6) & (np.abs(p[:, 2] - z0) < 1e-6)


def run_fails(paths, mode):
    sim, _ = create_simulation(paths, mode)
    try:
        sim.run(start_new_process=True)
    except Exception as e:
        print(f"{mode}: error as expected: {e}")
        return True
    print(f"{mode}: no error")
    return False


if __name__ == "__main__":
    paths = utility.get_default_test_paths(__file__, output_folder="test170")
    is_ok = True

    # 1. adder without group_volume, crystals at two depths
    sim, _ = create_simulation(paths, "adder")
    sim.run(start_new_process=True)
    p = read_singles(paths, "adder")
    top = p[:, 2] > 0
    in_head = inside_crystals(p[top], 20 * cm, head_pitch, 3, 5 * cm, 1 * cm)
    in_lid = inside_crystals(p[~top], -20 * cm, lid_pitch, 2, 8 * cm, 1 * cm)
    b = top.sum() > 500 and (~top).sum() > 500 and in_head.all() and in_lid.all()
    utility.print_test(
        b,
        f"Adder, no group_volume: {top.sum()} singles in the head, "
        f"{(~top).sum()} in the lid, all inside a crystal",
    )
    is_ok = is_ok and b

    pileup = read_singles(paths, "adder", "Pileup")
    b = len(pileup) == 13
    utility.print_test(b, f"Pileup, no group_volume: {len(pileup)} digis (13)")
    is_ok = is_ok and b

    # 2. group_volume as a list (two depths): same as no group_volume
    sim, _ = create_simulation(paths, "adder_list")
    sim.run(start_new_process=True)
    p2 = read_singles(paths, "adder_list")
    b = p2.shape == p.shape and np.allclose(p2, p)
    utility.print_test(
        b, f"Adder, group_volume = [crystal, lidcrystal]: same {len(p2)} singles"
    )
    is_ok = is_ok and b
    pileup2 = read_singles(paths, "adder_list", "Pileup")
    b = pileup2.shape == pileup.shape and np.allclose(pileup2, pileup)
    utility.print_test(
        b, f"Pileup, group_volume = [crystal, lidcrystal]: same {len(pileup2)} digis"
    )
    is_ok = is_ok and b
    pileup3 = read_singles(paths, "adder_list", "PileupStructure")
    b = len(pileup3) == 2
    utility.print_test(
        b, f"Pileup, group_volume = [head, holder]: {len(pileup3)} digis (2)"
    )
    is_ok = is_ok and b

    # 3. a list of group volumes that does not contain all the hits: error
    b = run_fails(paths, "adder_list_missing")
    utility.print_test(b, "Hits outside all the group volumes of the list: error")
    is_ok = is_ok and b

    # 4. readout: hits outside the discretize volume: error
    b = run_fails(paths, "readout_both")
    utility.print_test(b, "Readout with hits outside discretize_volume is an error")
    is_ok = is_ok and b

    # 5. readout: discretize_volume as a list
    sim, readout = create_simulation(paths, "readout_list")
    sim.run(start_new_process=True)
    p = read_singles(paths, "readout_list")
    top = p[:, 2] > 0
    c_head = is_crystal_centre(p[top], 20 * cm, head_pitch, 3)
    c_lid = is_crystal_centre(p[~top], -20 * cm, lid_pitch, 2)
    b = top.sum() > 500 and (~top).sum() > 500 and c_head.all() and c_lid.all()
    utility.print_test(
        b,
        f"Readout, discretize_volume = [crystal, lidcrystal]: {top.sum()} singles "
        f"in the head, {(~top).sum()} in the lid, all at a crystal centre",
    )
    is_ok = is_ok and b

    # 6. readout: centroid in a gap, single at the nearest crystal of its hits
    sim, readout = create_simulation(paths, "readout_gap")
    sim.run(start_new_process=True)
    p = read_singles(paths, "readout_gap")
    n_snapped = readout.number_of_snapped_singles
    centred = is_crystal_centre(p, 20 * cm, head_pitch, 3)
    b = len(p) > 500 and centred.all() and 0 < n_snapped < len(p)
    utility.print_test(
        b,
        f"Readout, centroid policy: {len(p)} singles, all at a crystal centre "
        f"({centred.sum()}), {n_snapped} were outside a crystal",
    )
    is_ok = is_ok and b

    # 7. same with both structures: lists for group_volume and discretize_volume
    sim, readout = create_simulation(paths, "readout_gap_list")
    sim.run(start_new_process=True)
    p = read_singles(paths, "readout_gap_list")
    n_snapped = readout.number_of_snapped_singles
    top = p[:, 2] > 0
    c_head = is_crystal_centre(p[top], 20 * cm, head_pitch, 3)
    c_lid = is_crystal_centre(p[~top], -20 * cm, lid_pitch, 2)
    b = (
        top.sum() > 500
        and (~top).sum() > 500
        and c_head.all()
        and c_lid.all()
        and 0 < n_snapped < len(p)
    )
    utility.print_test(
        b,
        f"Readout, group_volume = [head, holder], discretize_volume = [crystal, "
        f"lidcrystal]: {top.sum()} + {(~top).sum()} singles, all at a crystal "
        f"centre, {n_snapped} were outside a crystal",
    )
    is_ok = is_ok and b

    utility.test_ok(is_ok)
