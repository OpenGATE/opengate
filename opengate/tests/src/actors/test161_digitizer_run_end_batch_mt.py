#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# Pileup and dead time actors time-sort their input and release their last
# digis at the end of each run. These digis must reach the downstream actors
# (here an energy window), in every run, also in multithreading (issue #1300).

import numpy as np
import uproot
from scipy.spatial.transform import Rotation

import opengate as gate
from opengate.tests import utility


def create_simulation(output, num_threads, run_duration, num_runs):
    sim = gate.Simulation()
    mm = gate.g4_units.mm
    cm = gate.g4_units.cm
    ns = gate.g4_units.ns
    keV = gate.g4_units.keV
    MeV = gate.g4_units.MeV
    Bq = gate.g4_units.Bq

    sim.output_dir = output
    sim.random_seed = 123456
    sim.number_of_threads = num_threads
    sim.progress_bar = False
    sim.world.size = [1000 * mm] * 3
    sim.world.material = "G4_AIR"
    sim.physics_manager.physics_list_name = "G4EmStandardPhysics_option3"
    sim.physics_manager.set_production_cut("world", "all", 1 * mm)

    # 8 BGO blocks on a ring
    ring = sim.add_volume("Box", "ring")
    ring.size = [80 * cm, 80 * cm, 10 * cm]
    ring.material = "G4_AIR"
    crystal = sim.add_volume("Box", "crystal")
    crystal.mother = ring.name
    crystal.size = [3 * cm, 5 * cm, 5 * cm]
    crystal.material = "G4_BGO"
    rotations = [Rotation.from_euler("z", 45 * i, degrees=True) for i in range(8)]
    crystal.translation = [list(r.apply([25 * cm, 0, 0])) for r in rotations]
    crystal.rotation = [r.as_matrix() for r in rotations]

    source = sim.add_source("GenericSource", "source")
    source.particle = "gamma"
    source.energy.mono = 511 * keV
    source.direction.type = "iso"
    source.position.type = "sphere"
    source.position.radius = 5 * mm
    source.activity = 50e6 * Bq

    root_filename = "digis.root"

    def add_digitizer(actor_type, name, input_name, **kwargs):
        a = sim.add_actor(actor_type, name)
        a.attached_to = crystal.name
        a.authorize_repeated_volumes = True
        if input_name is not None:
            a.input_digi_collection = input_name
        for k, v in kwargs.items():
            setattr(a, k, v)
        return a

    hits = add_digitizer("DigitizerHitsCollectionActor", "Hits", None)
    hits.attributes = [
        "PreStepUniqueVolumeID",
        "GlobalTime",
        "PostPosition",
        "TotalEnergyDeposit",
    ]
    hits.write_to_disk = False
    singles = add_digitizer("DigitizerAdderActor", "Singles", "Hits")
    singles.policy = "EnergyWinnerPosition"
    singles.output_filename = root_filename
    blur = add_digitizer("DigitizerBlurringActor", "BlurredTime", "Singles")
    blur.blur_attribute = "GlobalTime"
    blur.blur_method = "Gaussian"
    blur.blur_fwhm = 0.22 * ns
    blur.write_to_disk = False
    pileup = add_digitizer("DigitizerPileupActor", "Pileup", "BlurredTime")
    pileup.group_volume = crystal.name
    pileup.time_window = 5.9 * ns
    pileup.time_window_policy = "EnergyWinnerParalyzable"
    pileup.write_to_disk = False
    dead_time = add_digitizer("DigitizerDeadTimeActor", "DeadTime", "Pileup")
    dead_time.group_volume = crystal.name
    dead_time.dead_time = 5.9 * ns
    dead_time.policy = "Paralyzable"
    dead_time.output_filename = root_filename
    # wide open window: every dead time output must be accepted
    ew = add_digitizer("DigitizerEnergyWindowsActor", "EnergyWindow", "DeadTime")
    ew.output_filename = root_filename
    ew.channels = [{"name": "Accepted", "min": 0, "max": 100 * MeV}]

    sim.run_timing_intervals = [
        [i * run_duration, (i + 1) * run_duration] for i in range(num_runs)
    ]
    return sim, sim.output_dir / root_filename


def count_per_bin(root_file, tree, bins):
    with uproot.open(root_file) as f:
        t = f[tree]["GlobalTime"].array(library="np")
    return np.histogram(t, bins=bins)[0]


def check(root_file, run_duration, num_runs, num_threads):
    ok = True
    runs = np.arange(num_runs + 1) * run_duration
    fine = np.linspace(0, num_runs * run_duration, 10 * num_runs + 1)
    s = count_per_bin(root_file, "Singles", runs)
    d = count_per_bin(root_file, "DeadTime", runs)
    a = count_per_bin(root_file, "Accepted", runs)
    a_fine = count_per_bin(root_file, "Accepted", fine)
    print(f"Threads {num_threads}")
    print(f"  Singles  per run: {s}")
    print(f"  DeadTime per run: {d}")
    print(f"  Accepted per run: {a}")
    print(f"  Accepted per 1/10 run: {a_fine}")
    b = np.array_equal(a, d)
    ok = utility.print_test(b, "  Energy window gets every dead time digi") and ok
    b = np.all(d > 0.97 * s)
    ok = utility.print_test(b, "  Dead time output close to its input") and ok
    m = np.mean(a_fine)
    b = np.all(a_fine > 0.8 * m)
    ok = utility.print_test(b, "  No depleted time bin (end of runs)") and ok
    return ok


if __name__ == "__main__":
    paths = utility.get_default_test_paths(__file__, None, "test161")
    ms = gate.g4_units.ms
    run_duration = 5 * ms
    num_runs = 2
    is_ok = True
    for num_threads in [1, 4]:
        output = paths.output / f"t{num_threads}"
        sim, root_file = create_simulation(output, num_threads, run_duration, num_runs)
        sim.run(start_new_process=True)
        is_ok = check(root_file, run_duration, num_runs, num_threads) and is_ok

    utility.test_ok(is_ok)
