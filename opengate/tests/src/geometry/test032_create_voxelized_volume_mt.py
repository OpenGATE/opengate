#!/usr/bin/env python3

import json

import itk
import numpy as np
import opengate as gate
import opengate.contrib.phantoms.nemaiec as gate_iec
import opengate_core as g4
from opengate.tests import utility

if __name__ == "__main__":
    if not g4.GateInfo.get_G4MULTITHREADED():
        print("Skipping parallel voxelization with sequential Geant4")
        utility.test_ok(True)
        raise SystemExit(0)

    paths = utility.get_default_test_paths(__file__, "", output_folder="test032")
    sim = gate.Simulation()
    sim.output_dir = paths.output
    sim.verbose_level = gate.logger.NONE
    sim.world.size = [gate.g4_units.m] * 3
    iec = gate_iec.add_iec_phantom(sim)

    ref_labels, ref_image = sim.voxelize_geometry(iec, spacing=(1, 1, 1), margin=1)
    labels, image = sim.voxelize_geometry(
        iec, spacing=(1, 1, 1), margin=1, filename="test032_mt", number_of_threads=4
    )
    with open(paths.output / "test032_mt_labels.json") as f:
        saved_labels = json.load(f)

    is_ok = labels == saved_labels and labels.keys() == ref_labels.keys()
    utility.print_test(is_ok, "Volume names and saved labels")
    if is_ok:
        # Match labels by volume name since thread scheduling can change their order.
        lookup = np.full(256, -1, dtype=np.int16)
        for name, info in labels.items():
            ref = ref_labels[name]
            is_ok &= info["material"] == ref["material"]
            lookup[info["label"]] = ref["label"]
        utility.print_test(is_ok, "Volume materials")

        voxels = itk.array_view_from_image(image)
        expected = itk.array_view_from_image(ref_image)
        same = np.array_equal(lookup[voxels], expected)
        utility.print_test(same, "Voxel assignments by volume name")
        is_ok &= same

    utility.test_ok(is_ok)
