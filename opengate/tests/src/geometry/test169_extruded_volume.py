#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
ExtrudedVolume (G4ExtrudedSolid): the volume of a convex prism, a
non-convex prism (L shape, polygon given in the other direction) and a
frustum (2 sections, scales 1 and 0.5, an offset), against their exact
values. Then the proton beam of test067 in a water cube made as an
extruded square: the same R80 as the tesselated cube of test067.
"""

import opengate as gate
from opengate.tests import utility
import numpy as np
import itk

paths = utility.get_default_test_paths(
    __file__, "test169_extruded_volume", output_folder="test169"
)

if __name__ == "__main__":
    m = gate.g4_units.m
    mm = gate.g4_units.mm
    cm = gate.g4_units.cm
    um = gate.g4_units.um
    MeV = gate.g4_units.MeV

    sim = gate.Simulation()
    sim.random_engine = "MersenneTwister"
    sim.random_seed = 123456
    sim.number_of_threads = 1
    sim.output_dir = paths.output
    sim.world.size = [2 * m, 2 * m, 2 * m]
    sim.world.material = "G4_Galactic"

    # the water cube 300 mm, an extruded square
    h = 150 * mm
    cube = sim.add_volume("ExtrudedVolume", "cube")
    cube.polygon = [[-h, -h], [-h, h], [h, h], [h, -h]]
    cube.z = [-h, h]
    cube.material = "G4_WATER"

    # shapes to check the volume (not placed in the run)
    def volume_of(name, **kw):
        v = gate.geometry.volumes.ExtrudedVolume(name=name)
        for k, x in kw.items():
            setattr(v, k, x)
        return v.solid_info.cubic_volume

    is_ok = True
    tests = []
    # convex: a regular hexagon of radius 50 mm, 80 mm high
    a = np.radians(np.arange(6) * 60)
    hexagon = np.c_[50 * np.cos(a), 50 * np.sin(a)] * mm
    tests.append(
        (
            "hexagon",
            dict(polygon=hexagon.tolist(), z=[-40 * mm, 40 * mm]),
            3 * np.sqrt(3) / 2 * 50**2 * 80,
        )
    )
    # non-convex: an L (3 squares of 20 mm), counter clockwise, 10 mm high
    L = [[0, 0], [40, 0], [40, 20], [20, 20], [20, 40], [0, 40]]
    tests.append(
        ("L", dict(polygon=(np.array(L) * mm).tolist(), z=[0, 10 * mm]), 1200 * 10)
    )
    # frustum: a square of 40 mm, scale 1 then 0.5, offset at the top, 30 mm
    sq = (np.array([[-20, -20], [20, -20], [20, 20], [-20, 20]]) * mm).tolist()
    tests.append(
        (
            "frustum",
            dict(
                polygon=sq,
                z=[0, 30 * mm],
                offsets=[[0, 0], [5 * mm, 0]],
                scales=[1.0, 0.5],
            ),
            1600 * 30 * (1 + 0.5 + 0.25) / 3,
        )
    )
    for name, kw, ref in tests:
        v = volume_of(name, **kw)
        b = utility.check_diff_abs(v / mm**3, ref, tolerance=1e-6 * ref, txt=name)
        is_ok = is_ok and b

    # the beam of test067
    source = sim.add_source("GenericSource", "particle")
    source.particle = "proton"
    source.position.type = "point"
    source.direction.type = "momentum"
    source.direction.momentum = [0, 0, 1]
    source.position.translation = [0, 0, -30 * cm]
    source.energy.type = "gauss"
    source.energy.mono = 60 * MeV
    source.number_of_primaries = 100

    sim.physics_manager.physics_list_name = "QGSP_BIC_EMZ"
    sim.physics_manager.global_production_cuts.all = 500 * um

    stats = sim.add_actor("SimulationStatisticsActor", "Stats")
    dose = sim.add_actor("DoseActor", "dose")
    dose.attached_to = cube
    dose.size = [1, 1, 300]
    dose.spacing = [30 * cm, 30 * cm, 1 * mm]
    dose.hit_type = "random"
    dose.output_filename = "test169_dose.mhd"

    sim.run()
    print(stats)

    v = sim.volume_manager.get_volume("cube").solid_info.cubic_volume
    b = utility.check_diff_abs(v / mm**3, 300.0**3, tolerance=1e-3, txt="cube")
    is_ok = is_ok and b
    edep = np.squeeze(itk.GetArrayFromImage(dose.edep.get_data()))
    r80, _ = utility.getRange(np.arange(300), edep, percentLevel=0.8)
    b = utility.check_diff_abs(float(r80), 30.43, tolerance=1e-1, txt="R80")
    is_ok = is_ok and b

    utility.test_ok(is_ok)
