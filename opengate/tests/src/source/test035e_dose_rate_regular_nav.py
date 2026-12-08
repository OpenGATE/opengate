#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
opengate_dose_rate, gamma_tle mode: the regular navigation in the CT (the
default, voxel_navigation = "auto") gives the same dose as the nested
navigation, with fewer steps. Both use the same random numbers and the TLE
deposit of a step is split among the dose voxels it crosses: the photons follow
the same paths, only the number of steps changes.
"""

import numpy as np
import itk
from box import Box
from opengate.contrib.dose.doserate import create_simulation
from opengate.tests import utility


def run(paths, navigation):
    dr_data = paths.data / "dose_rate_data"
    param = Box()
    param.ct_image = str(dr_data / "29_CT_5mm_crop.mhd")
    param.activity_image = str(dr_data / "activity_test_crop_4mm.mhd")
    param.radionuclide = "Lu177"
    param.activity_bq = 2e5
    param.number_of_threads = 1
    param.visu = False
    param.verbose = False
    param.density_tolerance_gcm3 = 0.05
    param.output_folder = str(paths.output / navigation)
    param.mode = "gamma_tle"
    param.voxel_navigation = navigation
    sim = create_simulation(param)
    sim.random_seed = 123456
    sim.progress_bar = False
    nav = sim.volume_manager.get_volume("ct").voxel_navigation
    sim.run(start_new_process=True)
    stats = sim.get_actor("stats")
    dose = itk.GetArrayFromImage(
        itk.imread(str(paths.output / navigation / "output_dose.mhd"))
    )
    return nav, stats.counts.steps, dose


if __name__ == "__main__":
    paths = utility.get_default_test_paths(__file__, "", output_folder="test035e")
    is_ok = True

    nav_auto, steps_auto, dose_auto = run(paths, "auto")
    b = nav_auto == "regular"
    utility.print_test(b, f"auto -> {nav_auto} in gamma_tle mode")
    is_ok = is_ok and b

    nav_n, steps_n, dose_n = run(paths, "nested")
    b = nav_n == "nested"
    utility.print_test(b, f"nested -> {nav_n}")
    is_ok = is_ok and b

    # fewer steps
    r = steps_auto / steps_n
    b = r < 0.8
    utility.print_test(
        b, f"steps regular / nested = {steps_auto} / {steps_n} = {r:.3f}"
    )
    is_ok = is_ok and b

    # same dose, voxel by voxel, up to the rounding: a deposit at a dose voxel
    # boundary may go to the neighbour voxel (seen in a few very low dose voxels)
    m = dose_n > 0
    rel = np.abs(dose_auto[m] - dose_n[m]) / dose_n[m]
    p999 = np.percentile(rel, 99.9)
    high = dose_n[m] > 0.01 * dose_n.max()
    total = dose_auto.sum() / dose_n.sum()
    b = (
        (dose_auto[~m] == 0).all()
        and p999 < 1e-6
        and rel[high].max() < 1e-5
        and abs(total - 1) < 1e-8
    )
    utility.print_test(
        b,
        f"same dose ({m.sum()} voxels): relative difference 99.9 % {p999:.2e}, "
        f"max above 1 % of the max {rel[high].max():.2e}, total ratio {total:.10f}",
    )
    is_ok = is_ok and b

    utility.test_ok(is_ok)
