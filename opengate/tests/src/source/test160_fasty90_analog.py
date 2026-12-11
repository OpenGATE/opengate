#!/usr/bin/env python3
"""Compare FastY90 escape yield with analog Y-90 decay in water."""

from math import sqrt
from tempfile import TemporaryDirectory

import opengate as gate
import uproot
from opengate.actors.filters import GateFilterBuilder
from opengate.tests import utility


def count_escaping_photons(decays, seed, analog):
    units = gate.g4_units
    energy_cut = 50 * units.keV
    sim = gate.Simulation()
    sim.random_seed = seed
    sim.run_timing_intervals = [[0, units.s]]
    sim.world.size = [100 * units.mm] * 3
    sim.world.material = "G4_Galactic"

    water = sim.add_volume("Sphere", "water")
    water.rmax = 30 * units.mm
    water.material = "G4_WATER"

    sim.physics_manager.physics_list_name = "G4EmStandardPhysics_option4"
    sim.physics_manager.global_production_cuts.all = 0.01 * units.mm
    sim.physics_manager.enable_decay = True

    if analog:
        source = sim.add_source("GenericSource", "y90")
        source.particle = "ion 39 90"
        source.energy.mono = 0
        source.user_particle_life_time = 0
        source.number_of_primaries = decays
        stats = sim.add_actor("SimulationStatisticsActor", "stats")
        stats.write_to_disk = False
    else:
        source = sim.add_source("FastY90Source", "y90")
        # The one-second activity interval specifies the expected decay count.
        source.activity = decays * units.Bq
        source.min_brem_energy = energy_cut
        source.positron_probability = 0
    source.position.type = "point"

    escaping = sim.add_actor("PhaseSpaceActor", "escaping")
    escaping.attached_to = water
    escaping.steps_to_store = "exiting"
    escaping.attributes = ["PostKineticEnergy"]
    escaping.output_filename = "escaping.root"
    filters = GateFilterBuilder()
    escaping.filter = (filters.ParticleName == "gamma") & (
        filters.PostKineticEnergy >= energy_cut
    )

    with TemporaryDirectory() as output_dir:
        sim.output_dir = output_dir
        sim.run(start_new_process=True)
        with uproot.open(escaping.get_output_path()) as output:
            count = output["escaping"].num_entries
    if analog:
        assert stats.counts.events == decays
    return count


if __name__ == "__main__":
    analog_decays = 2_000_000
    fast_decays = 5_000_000
    analog_count = count_escaping_photons(analog_decays, seed=167931, analog=True)
    fast_count = count_escaping_photons(fast_decays, seed=167932, analog=False)
    assert analog_count > 0 and fast_count > 0, (analog_count, fast_count)

    analog_yield = analog_count / analog_decays
    fast_yield = fast_count / fast_decays
    ratio = fast_yield / analog_yield
    # Allow two standard errors for independent Monte Carlo counts so sampling
    # noise near the 3% model tolerance does not cause intermittent failures.
    standard_error = ratio * sqrt(1 / analog_count + 1 / fast_count)
    tolerance = 0.03 + 2 * standard_error
    success = utility.print_test(
        abs(ratio - 1) <= tolerance,
        f"Escaping photons per 1000 decays: {1000 * fast_yield:.3f} FastY90, "
        f"{1000 * analog_yield:.3f} analog. Relative difference: {ratio - 1:+.2%} "
        f"(tolerance: 3% + {2 * standard_error:.2%} Monte Carlo allowance).",
    )
    utility.test_ok(success)
