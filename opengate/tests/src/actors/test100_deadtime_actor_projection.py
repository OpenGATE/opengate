#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Dead time followed by other digitizer modules (energy windows, projection),
as in a SPECT digitizer. The digis released by the dead time actor at the
end of each run are processed without a current event: the projection actor
must accept them. The fraction of singles kept after a paralyzable dead time
is compared with exp(-n tau), n the rate of the singles before the dead time.
"""

import numpy as np
import SimpleITK as sitk

import opengate as gate
from opengate.tests import utility

if __name__ == "__main__":
    paths = utility.get_default_test_paths(__file__, None, "test100")

    mm = gate.g4_units.mm
    keV = gate.g4_units.keV
    ns = gate.g4_units.ns
    sec = gate.g4_units.s
    Bq = gate.g4_units.Bq

    sim = gate.Simulation()
    sim.number_of_threads = 1
    sim.random_seed = 123456
    sim.output_dir = paths.output
    sim.world.size = [1000 * mm] * 3

    crystal = sim.add_volume("Box", "crystal")
    crystal.size = [300 * mm, 300 * mm, 10 * mm]
    crystal.translation = [0, 0, 100 * mm]
    crystal.material = "G4_SODIUM_IODIDE"

    src = sim.add_source("GenericSource", "src")
    src.particle = "gamma"
    src.energy.mono = 140 * keV
    src.activity = 2e6 * Bq
    src.direction.type = "iso"

    hc = sim.add_actor("DigitizerHitsCollectionActor", "hits")
    hc.attached_to = crystal.name
    hc.attributes = [
        "PostPosition",
        "TotalEnergyDeposit",
        "PreStepUniqueVolumeID",
        "PostStepUniqueVolumeID",
        "GlobalTime",
    ]
    hc.output_filename = ""

    sc = sim.add_actor("DigitizerAdderActor", "singles")
    sc.attached_to = crystal.name
    sc.input_digi_collection = hc.name
    sc.output_filename = ""

    # all the singles, before the dead time
    ew0 = sim.add_actor("DigitizerEnergyWindowsActor", "ew_before")
    ew0.attached_to = crystal.name
    ew0.input_digi_collection = sc.name
    ew0.channels = [{"name": "before", "min": 1 * keV, "max": 200 * keV}]
    ew0.output_filename = ""

    tau = 2000 * ns
    dt = sim.add_actor("DigitizerDeadTimeActor", "dead_time")
    dt.attached_to = crystal.name
    dt.input_digi_collection = sc.name
    dt.group_volume = crystal.name
    dt.dead_time = tau
    dt.policy = "Paralyzable"
    dt.output_filename = ""

    # the same window after the dead time
    ew1 = sim.add_actor("DigitizerEnergyWindowsActor", "ew_after")
    ew1.attached_to = crystal.name
    ew1.input_digi_collection = dt.name
    ew1.channels = [{"name": "after", "min": 1 * keV, "max": 200 * keV}]
    ew1.output_filename = ""

    proj = sim.add_actor("DigitizerProjectionActor", "projection")
    proj.attached_to = crystal.name
    proj.input_digi_collections = ["before", "after"]
    proj.spacing = [4 * mm, 4 * mm]
    proj.size = [80, 80]
    proj.output_filename = "test100_projection.mhd"

    stats = sim.add_actor("SimulationStatisticsActor", "stats")

    run_duration = 0.02 * sec
    sim.run_timing_intervals = [[0, run_duration], [run_duration, 2 * run_duration]]

    sim.run()
    print(stats)

    img = sitk.GetArrayFromImage(
        sitk.ReadImage(str(proj.get_output_path("counts")))
    )  # slices: (run 0: before, after), (run 1: before, after)
    is_ok = True
    for run in range(2):
        before = img[2 * run].sum()
        after = img[2 * run + 1].sum()
        n = before / (run_duration / sec)  # rate, counts per second
        expected = np.exp(-n * tau / sec)
        kept = after / before
        # binomial uncertainty of the kept fraction
        sigma = np.sqrt(expected * (1 - expected) / before)
        ok = abs(kept - expected) < 4 * sigma
        print(
            f"run {run}: singles before {before:.0f} after {after:.0f}, "
            f"kept {kept:.4f}, exp(-n tau) {expected:.4f} (+- {sigma:.4f}) {ok}"
        )
        is_ok = is_ok and ok

    utility.test_ok(is_ok)
