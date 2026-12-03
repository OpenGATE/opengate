#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
PhaseSpaceActor with steps_to_store = "exiting" and "entering", and
FluenceActor (counts the particles entering the attached volume), issue #1301.

A volume in a vacuum world. Three volumes, where a particle crosses
boundaries between parts of the attached volume (and may leave from one of
them):
- an image with voxel_navigation = "regular" (voxels);
- an image with voxel_navigation = "nested" (replicas);
- a box with a daughter box that touches one of its faces.

"exiting": a 140 keV gamma source at the centre of the volume. In vacuum, a
particle that leaves the (convex) volume goes straight to the world
boundary, so the phase space attached to the volume and the one attached to
the world (exiting = world boundary) must contain the same particles
(EventID, TrackID).

"entering": a 140 keV gamma beam from outside, focused on the centre. In
vacuum, each primary enters the volume exactly once and no secondary enters
(they are created inside): the "entering" phase space must contain each
primary once, the boundaries inside the volume must not count. Same for a
FluenceActor with a single voxel covering the volume: the counts must be the
number of primaries.
"""

import multiprocessing
from concurrent.futures import ProcessPoolExecutor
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


def run(paths, mode, source_location, n):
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
    source.number_of_primaries = n
    if source_location == "inside":
        source.position.type = "point"
        source.direction.type = "iso"
    else:
        # a beam from the -x side, focused on the centre of the volume
        source.position.type = "sphere"
        source.position.radius = 20 * mm
        source.position.translation = [-150 * mm, 0, 0]
        source.direction.type = "focused"
        source.direction.focus_point = [0, 0, 0]

    attributes = ["EventID", "TrackID", "ParentID"]
    if source_location == "inside":
        actors = {"vol": (vol.name, "exiting"), "world": ("world", "exiting")}
    else:
        actors = {"vol": (vol.name, "entering"), "first": (vol.name, "first")}
    phsps = {}
    for k, (attached_to, steps) in actors.items():
        ps = sim.add_actor("PhaseSpaceActor", f"phsp_{k}")
        ps.attached_to = attached_to
        ps.steps_to_store = steps
        ps.attributes = attributes
        ps.output_filename = f"test159_{mode}_{source_location}_{k}.root"
        phsps[k] = ps

    if source_location == "outside":
        fluence = sim.add_actor("FluenceActor", "fluence")
        fluence.attached_to = vol.name
        fluence.size = [1, 1, 1]
        fluence.spacing = [60 * mm] * 3
        fluence.output_filename = f"test159_{mode}_fluence.mhd"

    sim.physics_manager.physics_list_name = "G4EmStandardPhysics_option4"
    sim.run()

    # read the phase spaces
    data = {}
    for k, ps in phsps.items():
        tree = uproot.open(ps.get_output_path())[ps.name]
        data[k] = tree.arrays(library="np")
        print(
            f"{mode:8s} {source_location:8s} {ps.name:12s} {ps.steps_to_store:8s} "
            f"entries: {tree.num_entries}"
        )

    def keys(a, mask=None):
        e, t = a["EventID"], a["TrackID"]
        if mask is not None:
            e, t = e[mask], t[mask]
        return set(zip(e.tolist(), t.tolist()))

    name = f"{mode} (source {source_location})"
    if source_location == "inside":
        k_vol, k_world = keys(data["vol"]), keys(data["world"])
        is_ok = len(k_vol) > 0.5 * n
        utility.print_test(
            is_ok, f"{name}: some particles exit the volume ({len(k_vol)})"
        )
        b = k_vol == k_world
        utility.print_test(
            b,
            f"{name}: same particles exiting the volume and the world "
            f"({len(k_vol)} vs {len(k_world)})",
        )
        return is_ok and b

    ent, first = data["vol"], data["first"]
    n_ent = len(ent["EventID"])
    is_ok = n_ent == n
    utility.print_test(
        is_ok, f"{name}: one 'entering' step per primary ({n_ent} vs {n})"
    )
    b = np.all(ent["ParentID"] == 0)
    utility.print_test(b, f"{name}: no secondary is 'entering'")
    is_ok = is_ok and b
    b = keys(ent) == keys(first, first["ParentID"] == 0)
    utility.print_test(
        b, f"{name}: 'entering' = 'first' for the primaries ({len(keys(ent))})"
    )
    is_ok = is_ok and b
    counts = itk.array_from_image(itk.imread(fluence.get_output_path("counts")))
    b = np.isclose(counts.sum(), n)
    utility.print_test(
        b, f"{name}: FluenceActor counts = number of primaries ({counts.sum()} vs {n})"
    )
    return is_ok and b


def main():
    paths = utility.get_default_test_paths(__file__, None, "test159")
    create_image(paths.output / "test159_image.mhd")
    n = 2000
    # each simulation in its own process (the FluenceActor cannot be sent to
    # a process started by sim.run(start_new_process=True))
    configs = [
        (mode, loc)
        for mode in ["regular", "nested", "box"]
        for loc in ["inside", "outside"]
    ]
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(
        max_workers=3, mp_context=ctx, max_tasks_per_child=1
    ) as pool:
        futures = [pool.submit(run, paths, m, loc, n) for m, loc in configs]
        results = [f.result() for f in futures]
    utility.test_ok(all(results))


if __name__ == "__main__":
    main()
