#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json
import pathlib
from opengate.exception import warning
from opengate.geometry.materials import HounsfieldUnit_to_material
from opengate.image import get_translation_between_images_center, read_image_info
from opengate.logger import INFO
from opengate.managers import Simulation
from opengate.sources.utility import DEFAULT_DATABASE, set_source_energy_spectrum
import numpy as np
import radionuclide_data as rd
from opengate.utility import g4_best_unit, g4_units, get_data_folder


def get_ion_z_a_e(rad):
    """
    Parse a radionuclide specification into (Z, A, E), E the excitation energy
    of the ion in keV (0 for a ground state).
    Accepts:
      - Dictionary lookup: 'Lu177', 'Y90', 'In111', 'I131', 'Ac225', etc.
      - Numeric format: '89 225', 'ion 89 225', '89, 225', '89-225', [89, 225],
        with the excitation energy (keV) as an optional third number
      - Element notation: 'Ac225', 'Ac-225', '225Ac', 'Tb161'
      - Metastable states: 'Tc99m', 'Xe131m' (the level energy from the decay data)
    """
    rad_list = {
        "Lu177": {"Z": 71, "A": 177},
        "Y90": {"Z": 39, "A": 90},
        "In111": {"Z": 49, "A": 111},
        "I131": {"Z": 53, "A": 131},
        "Ac225": {"Z": 89, "A": 225},
        "Ra223": {"Z": 88, "A": 223},
        "Bi213": {"Z": 83, "A": 213},
        "Pb212": {"Z": 82, "A": 212},
        "Tb161": {"Z": 65, "A": 161},
    }
    if isinstance(rad, (list, tuple)):
        z = int(rad[0])
        a = int(rad[1])
        e = float(rad[2]) if len(rad) > 2 else 0
        return z, a, e

    if not isinstance(rad, str):
        raise ValueError(f"Unsupported radionuclide specification: {rad}")

    rad_str = rad.strip()
    if rad_str in rad_list:
        return rad_list[rad_str]["Z"], rad_list[rad_str]["A"], 0

    if rad_str.startswith("ion"):
        parts = rad_str.split()
        z = int(parts[1])
        a = int(parts[2])
        e = float(parts[3]) if len(parts) > 3 else 0
        return z, a, e

    # Format: "89 225" or "89, 225" or "89-225"
    import re

    m = re.match(r"^(\d+)[,\s_-]+(\d+)(?:[,\s_-]+([\d.]+))?$", rad_str)
    if m:
        z = int(m.group(1))
        a = int(m.group(2))
        e = float(m.group(3)) if m.group(3) else 0
        return z, a, e

    # Metastable state: "Tc99m", "Xe131m"
    if re.match(r"^[a-zA-Z]+[-_]?\d+m\d*$", rad_str):
        try:
            info = rd.info(rad_str)
        except rd.NotInDatabase as e:
            raise ValueError(f"Unknown radionuclide '{rad}': {e}")
        return info["Z"], info["A"], info["level_keV"]

    import opengate_core as g4

    # Element symbol + mass: "Ac225", "Ac-225"
    m = re.match(r"^([a-zA-Z]+)[-_]?(\d+)$", rad_str)
    if m:
        elem = m.group(1).capitalize()
        a = int(m.group(2))
        z = g4.G4NistManager.Instance().GetZ(elem)
        if z == 0:
            raise ValueError(f"Unknown element symbol '{elem}' in radionuclide '{rad}'")
        return z, a, 0

    # Mass + element symbol: "225Ac"
    m = re.match(r"^(\d+)[-_]?([a-zA-Z]+)$", rad_str)
    if m:
        a = int(m.group(1))
        elem = m.group(2).capitalize()
        z = g4.G4NistManager.Instance().GetZ(elem)
        if z == 0:
            raise ValueError(f"Unknown element symbol '{elem}' in radionuclide '{rad}'")
        return z, a, 0

    raise ValueError(f"Cannot parse radionuclide name or ion definition '{rad}'")


def get_lines(radionuclide, kinds, database, min_energy_keV=1.0):
    """
    The lines of several emission types of the radionuclide (database: a name or
    a list, see opengate.sources.utility.get_spectrum),
    sorted by energy: energies (Geant4 units) and weights (per decay), as lists.
    A type the radionuclide does not emit is skipped.
    The lines below min_energy_keV are skipped. ICRP 107 lists outer shell
    X-rays and Auger electrons of a few tens of eV, more than one per decay
    but a negligible part of the energy (0.08 % for Lu177); each one would
    cost a Geant4 event, and Geant4 stops electrons below 1 keV at once.
    """
    energies, weights = [], []
    for kind in kinds:
        try:
            t = rd.lines(radionuclide, kind, database)
        except rd.NotInDatabase:
            continue
        for e, w in zip(t["energy_keV"], t["intensity"]):
            if e >= min_energy_keV:
                energies.append(e)
                weights.append(w)
    order = np.argsort(energies)
    energies = list(np.array(energies, dtype=float)[order] * g4_units.keV)
    weights = list(np.array(weights, dtype=float)[order])
    return energies, weights


def has_beta_spectrum(radionuclide, database):
    """True if the database has a beta- spectrum of the radionuclide"""
    try:
        rd.spectrum_histogram(radionuclide, "beta-", database)
    except rd.NotInDatabase:
        return False
    return True


def add_ce_auger_source(
    sim, beta_source, radionuclide, activity, database, min_energy_keV=1.0
):
    """
    Add a voxel source of the conversion and Auger electrons of the radionuclide,
    with the same image and position as beta_source. Their lines (per decay) come
    from the database, without the lines below min_energy_keV: the source scales
    the activity by their sum.
    Return the source, or None if the radionuclide has no such electrons.
    """
    energies, weights = get_lines(
        radionuclide, ("ce", "auger"), database, min_energy_keV
    )
    if not energies:
        return None
    source = sim.add_source("VoxelSource", "vox_ce_auger")
    source.attached_to = beta_source.attached_to
    source.particle = "e-"
    source.activity = activity
    source.image = beta_source.image
    source.direction.type = "iso"
    source.position.translation = beta_source.position.translation
    source.energy.type = "spectrum_discrete"
    source.energy.spectrum_energies = energies
    source.energy.spectrum_weights = weights
    return source


def create_simulation(param):
    """
    param is dict with:
    - output_folder
    - visu
    - number_of_threads
    - ct_image
    - density_tolerance_gcm3
    - table_mat, table_density (optional): HU to material and density tables,
      default: the Schneider 2000 tables shipped with opengate
    - verbose:
    - radionuclide
    - activity_bq
    - database (optional, default ["ensdf", "icrp107"]): the decay data, a database
      or a list tried in order ("ensdf", "icrp107", "ddep"), see
      opengate.sources.utility.get_spectrum
    - min_line_energy_keV (optional, default 1): in the "e-", "gamma" and
      "gamma_tle" modes, the conversion and Auger electron lines and the gamma and
      X-ray lines below this energy are skipped (see get_lines). A larger value
      loses their energy.
    - mode: "" (analog, the ion and its decay), "e-" (the beta spectrum, and the
      conversion and Auger electrons in a second source), "gamma" or "gamma_tle"
      (the gamma and X-ray lines)
    - bremsstrahlung (optional, default True): in "e-" mode, create the bremsstrahlung
      photons and score them with the track-length estimator (TLE). Otherwise, the
      bremsstrahlung energy is deposited along the electron tracks.
    - voxel_navigation (optional, default "auto"): navigation in the CT voxels,
      "nested", "regular" or "auto". "auto": "regular" in "gamma_tle" mode (same
      dose, about twice as efficient, the TLE deposit of a step is split among the
      dose voxels it crosses), "nested" in the other modes (no gain for the
      electrons, and the DoseActor puts the deposit of a step at one point).
    """
    # create the simulation
    sim = Simulation()

    # main options
    sim.g4_verbose = False
    sim.visu = param.visu
    sim.visu_type = "vrml"
    sim.number_of_threads = param.number_of_threads
    sim.verbose_level = INFO
    param.output_folder = pathlib.Path(param.output_folder)
    sim.output_dir = param.output_folder

    # decay data: a database or a list of databases (tried in order), recorded
    # in dose_rate_param.json with the other parameters
    if not param.get("database"):
        param.database = DEFAULT_DATABASE
    if param.get("min_line_energy_keV") is None:
        param.min_line_energy_keV = 1.0
    if param.get("verbose"):
        print(f"Decay data of {param.radionuclide}: {param.database}")
    param.output_folder.mkdir(parents=True, exist_ok=True)
    with open(param.output_folder / "dose_rate_param.json", "w") as f:
        json.dump(param.to_dict(), f, indent=2, default=str)
    sim.progress_bar = True

    # units
    m = g4_units.m
    mm = g4_units.mm
    keV = g4_units.keV
    Bq = g4_units.Bq
    gcm3 = g4_units.g_cm3

    #  change world size
    world = sim.world
    world.size = [2 * m, 2 * m, 2 * m]

    # CT image
    if sim.visu:
        ct = sim.add_volume("Box", "ct")
        info = read_image_info(param.ct_image)
        ct.size = info.size
        ct.material = "G4_WATER"
        ct.color = [0, 0, 1, 1]
        sim.number_of_threads = 1
    else:
        ct = sim.add_volume("Image", "ct")
        ct.image = param.ct_image
        ct.material = "G4_AIR"  # material used by default
        if not param.get("table_mat"):
            param.table_mat = str(get_data_folder() / "Schneider2000MaterialsTable.txt")
        if not param.get("table_density"):
            param.table_density = str(
                get_data_folder() / "Schneider2000DensitiesTable.txt"
            )
        tol = param.density_tolerance_gcm3 * gcm3
        ct.voxel_materials, materials = HounsfieldUnit_to_material(
            sim, tol, param.table_mat, param.table_density
        )
        if param.verbose:
            print(f'Density tolerance = {g4_best_unit(tol, "Volumic Mass")}')
            print(
                f"Number of materials in the CT : {len(ct.voxel_materials)} materials"
            )
        ct.dump_label_image = param.output_folder / "labels.mhd"

    # Activity source from an image
    source = sim.add_source("VoxelSource", "vox")
    source.attached_to = ct.name
    if not param.get("mode"):
        # analog: the ion (E: excitation energy, keV)
        source.particle = "ion"
        z, a, e = get_ion_z_a_e(param.radionuclide)
        source.ion.Z = z
        source.ion.A = a
        source.ion.E = e * keV
    source.activity = param.activity_bq * Bq
    source.image = param.activity_image
    source.direction.type = "iso"
    source.energy.mono = 0 * keV
    # compute the translation to align the source with CT
    # (considering they are in the same physical space)
    source.position.translation = get_translation_between_images_center(
        param.ct_image, param.activity_image
    )

    # cuts
    sim.physics_manager.physics_list_name = "G4EmStandardPhysics_option3"
    sim.physics_manager.enable_decay = True
    sim.physics_manager.set_production_cut("world", "all", 1 * m)
    sim.physics_manager.set_production_cut("ct", "all", 2 * mm)

    if not hasattr(param, "mode") or param.mode is None:
        param.mode = ""

    bremsstrahlung = getattr(param, "bremsstrahlung", True)
    if bremsstrahlung is None:
        bremsstrahlung = True
    if param.mode == "e-":
        # electron source: the beta spectrum (the source scales the activity by
        # the integral of the spectrum, the betas per decay)
        source.particle = "e-"
        if has_beta_spectrum(param.radionuclide, param.database):
            set_source_energy_spectrum(source, param.radionuclide, param.database)
            # and the conversion and Auger electrons: a second source
            add_ce_auger_source(
                sim,
                source,
                param.radionuclide,
                param.activity_bq * Bq,
                param.database,
                param.min_line_energy_keV,
            )
        else:
            # no beta (EC or IT only, e.g. In111, Xe131m): this source emits the
            # conversion and Auger electrons (it scales the activity by their sum)
            energies, weights = get_lines(
                param.radionuclide,
                ("ce", "auger"),
                param.database,
                param.min_line_energy_keV,
            )
            if not energies:
                raise ValueError(
                    f"{param.radionuclide}: no electrons (beta, ce, Auger)"
                )
            source.energy.type = "spectrum_discrete"
            source.energy.spectrum_energies = energies
            source.energy.spectrum_weights = weights
        if bremsstrahlung:
            # no secondary electrons, but the bremsstrahlung photons are created
            # (scored with TLE, see below). Note: in a region, the "all" cut
            # overrides the per-particle cuts, so it is unset first.
            sim.physics_manager.set_production_cut("ct", "all", None)
            sim.physics_manager.set_production_cut("ct", "electron", 1 * m)
            sim.physics_manager.set_production_cut("ct", "positron", 1 * m)
            sim.physics_manager.set_production_cut("ct", "gamma", 2 * mm)
        else:
            sim.physics_manager.set_production_cut("ct", "all", 1 * m)
    elif "gamma" in param.mode:
        # photon source: the gamma and X-ray lines
        source.particle = "gamma"
        energies, weights = get_lines(
            param.radionuclide,
            ("gamma", "X"),
            param.database,
            param.min_line_energy_keV,
        )
        if not energies:
            raise ValueError(f"{param.radionuclide}: no gamma or X-ray lines")
        source.energy.type = "spectrum_discrete"
        source.energy.spectrum_energies = energies
        source.energy.spectrum_weights = weights
        sim.physics_manager.set_production_cut("ct", "all", 1 * m)

    # navigation in the CT voxels
    voxel_navigation = param.get("voxel_navigation") or "auto"
    if voxel_navigation == "auto":
        voxel_navigation = "regular" if param.mode == "gamma_tle" else "nested"
    if voxel_navigation not in ("nested", "regular"):
        raise ValueError(
            f"voxel_navigation must be 'auto', 'nested' or 'regular', "
            f"not '{voxel_navigation}'"
        )
    if voxel_navigation == "regular" and param.mode in ("", "gamma"):
        # the DoseActor puts the deposit of a step at one point of the step,
        # and a step may cross many voxels with the regular navigation
        warning(
            f"voxel_navigation 'regular' in mode '{param.mode or 'analog'}': the "
            f"photon deposits are spread along steps that may cross many voxels. "
            f"Use 'nested' (or 'auto') in this mode."
        )
    if not sim.visu:
        ct.voxel_navigation = voxel_navigation
        if param.verbose:
            print(f"Voxel navigation in the CT: {voxel_navigation}")

    # add dose actor (get the same size as the source)
    source_info = read_image_info(param.activity_image)
    if param.mode == "gamma_tle":
        dose = sim.add_actor("TLEDoseActor", "dose")
        dose.tle_threshold_type = "energy"
        dose.tle_threshold = source.energy.spectrum_energies[-1]
        print(f"tle_threshold = {dose.tle_threshold/keV} keV")
    elif param.mode == "e-" and bremsstrahlung:
        # the electrons are scored as with the DoseActor, all photons (the
        # bremsstrahlung) with the track-length estimator
        dose = sim.add_actor("TLEDoseActor", "dose")
    else:
        dose = sim.add_actor("DoseActor", "dose")
    dose.output_filename = "output.mhd"
    dose.dose_uncertainty.active = True
    dose.dose_squared.active = True
    dose.dose.active = True
    dose.attached_to = ct.name
    dose.size = source_info.size
    dose.spacing = source_info.spacing
    # translate the dose the same way as the source
    dose.translation = source.position.translation
    # set the origin of the dose like the source
    if not sim.visu:
        dose.output_coordinate_system = "attached_to_image"
    dose.hit_type = "random"
    dose.dose_uncertainty.active = True
    dose.dose_squared.active = True
    dose.dose.active = True

    # add stat actor
    stats = sim.add_actor("SimulationStatisticsActor", "Stats")
    stats.track_types_flag = True
    stats.output_filename = "stats.txt"
    stats.stats.write_to_disk = True

    return sim


def merge_vrt_dose_rate(folder_e, folder_gamma, output_folder, e_factor=1.0):
    """
    Merge the dose rate output images from electron and gamma simulations.
    Dose_total = e_factor * Dose_e + Dose_gamma
    """
    import itk
    import numpy as np
    import shutil

    folder_e = pathlib.Path(folder_e)
    folder_gamma = pathlib.Path(folder_gamma)
    output_folder = pathlib.Path(output_folder)
    output_folder.mkdir(parents=True, exist_ok=True)

    merged_files = []
    # Determine filename prefix: prefer 'output', fallback to 'edep'
    prefix = "output"
    if (
        not (folder_e / "output_edep.mhd").exists()
        and (folder_e / "edep_edep.mhd").exists()
    ):
        prefix = "edep"

    # Merge edep and dose images
    for suffix in ["edep.mhd", "dose.mhd"]:
        image_name = f"{prefix}_{suffix}"
        path_e = folder_e / image_name
        path_gamma = folder_gamma / image_name
        if path_e.exists() and path_gamma.exists():
            img_e = itk.imread(str(path_e))
            img_gamma = itk.imread(str(path_gamma))
            arr_e = itk.GetArrayFromImage(img_e)
            arr_gamma = itk.GetArrayFromImage(img_gamma)

            arr_total = float(e_factor) * arr_e + arr_gamma
            img_total = itk.GetImageFromArray(arr_total)
            img_total.CopyInformation(img_e)

            out_path = output_folder / f"output_{suffix}"
            itk.imwrite(img_total, str(out_path))
            merged_files.append(out_path)

    # Merge relative uncertainty if available
    unc_name = f"{prefix}_dose_uncertainty.mhd"
    dose_name = f"{prefix}_dose.mhd"
    unc_e_path = folder_e / unc_name
    unc_gamma_path = folder_gamma / unc_name
    dose_e_path = folder_e / dose_name
    dose_gamma_path = folder_gamma / dose_name

    if (
        unc_e_path.exists()
        and unc_gamma_path.exists()
        and dose_e_path.exists()
        and dose_gamma_path.exists()
    ):
        arr_unc_e = itk.GetArrayFromImage(itk.imread(str(unc_e_path)))
        arr_unc_gamma = itk.GetArrayFromImage(itk.imread(str(unc_gamma_path)))
        arr_dose_e = itk.GetArrayFromImage(itk.imread(str(dose_e_path)))
        arr_dose_gamma = itk.GetArrayFromImage(itk.imread(str(dose_gamma_path)))

        arr_dose_total = float(e_factor) * arr_dose_e + arr_dose_gamma
        # Absolute variance: (F * unc_e * dose_e)^2 + (unc_gamma * dose_gamma)^2
        abs_var = (float(e_factor) * arr_unc_e * arr_dose_e) ** 2 + (
            arr_unc_gamma * arr_dose_gamma
        ) ** 2
        with np.errstate(divide="ignore", invalid="ignore"):
            arr_unc_total = np.where(
                arr_dose_total > 0, np.sqrt(abs_var) / arr_dose_total, 0.0
            )

        img_unc_total = itk.GetImageFromArray(arr_unc_total.astype(np.float32))
        img_unc_total.CopyInformation(itk.imread(str(unc_e_path)))
        out_unc_path = output_folder / "output_dose_uncertainty.mhd"
        itk.imwrite(img_unc_total, str(out_unc_path))
        merged_files.append(out_unc_path)

    # Copy labels from electron run if present
    for label_file in ["labels.mhd", "labels.raw", "labels.json"]:
        src = folder_e / label_file
        if src.exists():
            shutil.copy2(src, output_folder / label_file)

    return merged_files
