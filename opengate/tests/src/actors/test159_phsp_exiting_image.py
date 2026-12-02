#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
PhaseSpaceActor with steps_to_store = "exiting" (issue #1301).

A volume in a vacuum world, with a 140 keV gamma source at its centre. Two
phase spaces store the exiting steps: one attached to the volume, one
attached to the world. In vacuum, a particle that leaves the (convex) volume
goes straight to the world boundary, so both phase spaces must contain the
same particles (EventID, TrackID).

Three volumes, where the particle never exits from the attached physical
volume itself but from one of its daughters:
- an image with voxel_navigation = "regular" (exits from a voxel);
- an image with voxel_navigation = "nested" (exits from a replica);
- a box with a daughter box that touches one of its faces.
The phase space attached to the world checks that "exiting" works for the
world (the world boundary).
"""

import numpy as np
import itk
import uproot
import opengate as gate
from opengate.tests import utility

mm = gate.g4_units.mm
keV = gate.g4_units.keV


def create_image(filename):
    # 6 x 6 x 6 voxels of 10 mm, a checkerboard of water and bone
    # (different materials so that the voxels are not merged)
    idx = np.indices((6, 6, 6)).sum(axis=0)
    arr = np.where(idx % 2 == 0, 0, 1000).astype(np.int16)
    img = itk.image_from_array(arr)
    img.SetSpacing([10.0, 10.0, 10.0])
    itk.imwrite(img, str(filename))


def run(paths, mode, n):
    sim = gate.Simulation()
    sim.output_dir = paths.output
    sim.random_seed = 123456
    sim.progress_bar = False
    sim.world.size = [1000 * mm] * 3
    sim.world.material = "G4_Galactic"

    if mode == "box":
        vol = sim.add_volume("Box", "vol")
        vol.size = [60 * mm] * 3
        vol.material = "G4_WATER"
        # a daughter that touches the +x face of its mother
        d = sim.add_volume("Box", "daughter")
        d.mother = vol.name
        d.size = [20 * mm, 60 * mm, 60 * mm]
        d.translation = [20 * mm, 0, 0]
        d.material = "G4_BONE_COMPACT_ICRU"
    else:
        vol = sim.add_volume("Image", "vol")
        vol.image = paths.output / "test159_image.mhd"
        vol.material = "G4_Galactic"
        vol.voxel_materials = [
            [-1, 500, "G4_WATER"],
            [500, 2000, "G4_BONE_COMPACT_ICRU"],
        ]
        vol.voxel_navigation = mode

    source = sim.add_source("GenericSource", "src")
    source.particle = "gamma"
    source.energy.mono = 140 * keV
    source.position.type = "point"
    source.direction.type = "iso"
    source.number_of_primaries = n

    phsps = {}
    for name in [vol.name, "world"]:
        ps = sim.add_actor("PhaseSpaceActor", f"phsp_{name}")
        ps.attached_to = name
        ps.steps_to_store = "exiting"
        ps.attributes = ["EventID", "TrackID", "KineticEnergy"]
        ps.output_filename = f"test159_{mode}_{name}.root"
        phsps[name] = ps

    stats = sim.add_actor("SimulationStatisticsActor", "stats")
    sim.physics_manager.physics_list_name = "G4EmStandardPhysics_option4"
    sim.run(start_new_process=True)
    print(stats)

    # read the two phase spaces
    keys = {}
    for name, ps in phsps.items():
        tree = uproot.open(ps.get_output_path())[ps.name]
        a = tree.arrays(library="np")
        keys[name] = set(zip(a["EventID"].tolist(), a["TrackID"].tolist()))
        print(f"{mode:8s} {ps.name:12s} exiting steps: {tree.num_entries}")

    is_ok = len(keys[vol.name]) > 0.5 * n
    utility.print_test(
        is_ok, f"{mode}: some particles exit the volume ({len(keys[vol.name])})"
    )
    b = keys[vol.name] == keys["world"]
    utility.print_test(
        b,
        f"{mode}: same particles exiting the volume and the world "
        f"({len(keys[vol.name])} vs {len(keys['world'])})",
    )
    return is_ok and b


def main():
    paths = utility.get_default_test_paths(__file__, None, "test159")
    create_image(paths.output / "test159_image.mhd")
    n = 2000
    is_ok = True
    for mode in ["regular", "nested", "box"]:
        is_ok = run(paths, mode, n) and is_ok
    utility.test_ok(is_ok)


if __name__ == "__main__":
    main()
