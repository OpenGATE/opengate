#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Helpers of the dose rate validation tests (test158): the VRT modes of
opengate_dose_rate against the analog ion source. See the README of this folder
and the deep dive dd_003.
"""

import json
import os
import pathlib

import numpy as np
import radionuclide_data as rd
from box import Box

import opengate as gate
import opengate_core as g4
from opengate.contrib.dose.doserate import create_simulation

HERE = pathlib.Path(__file__).resolve().parent

# the patient data (CT, activity, VOI) and the analog references
DATA = pathlib.Path(
    os.environ.get("OPENGATE_DOSE_RATE_DATA", HERE / "data_dose_rate_p009")
)

NUCLIDES = ["Lu177", "Y90", "Tc99m", "I131", "In111"]

# decay data of the VRT modes
DATABASE = ["ensdf", "icrp107"]

# the energy below which the VRT modes skip the lines (min_line_energy_keV)
EMIN_KEV = 1.0

# emissions later than this after the first decay come from a daughter
PROMPT_NS = 1e6

# The analog reference is one decay of the parent: the dose of a daughter that
# decays in the same event is subtracted. I131: 1.077 % of the decays (Geant4
# data) pass through Xe131m (11.9 d), whose dose is simulated apart.
DAUGHTERS = {"I131": ("Xe131m", 0.010768)}

# VOI left out of the comparison: the bowel holds gas voxels (HU < -500) of
# very low mass, whose electron dose is not reliable (mean of voxel doses)
EXCLUDED_VOI = ["bowel"]


def geant4_version():
    v = g4.GateInfo.get_G4Version().replace("$Name: ", "").replace("$", "")
    return v.strip()


def data_info(data=DATA):
    f = pathlib.Path(data) / "data_info.json"
    if not f.exists():
        raise FileNotFoundError(
            f"No dose rate test data in {data}: see the README of "
            f"{HERE} (or set OPENGATE_DOSE_RATE_DATA)"
        )
    return json.loads(f.read_text())


# ---------------------------------------------------------------------------
# emissions per decay


def g4_emission(rad, n, threads, output, seed=123456):
    """
    What the Geant4 ion source emits per decay of the parent: a point source in a
    water world, a phase space of the first step of every track. Return the
    number and energy (keV) of the photons and electrons per decay, all and
    above EMIN_KEV, and the same for the daughters (later than PROMPT_NS).
    """
    import uproot

    sim = gate.Simulation()
    sim.number_of_threads = threads
    sim.random_seed = seed
    sim.output_dir = pathlib.Path(output) / f"emission_{rad}"
    sim.progress_bar = False
    sim.verbose_level = gate.logger.NONE
    sim.world.size = [2 * gate.g4_units.m] * 3
    sim.world.material = "G4_WATER"
    sim.physics_manager.physics_list_name = "G4EmStandardPhysics_option3"
    sim.physics_manager.enable_decay = True
    sim.physics_manager.global_production_cuts.all = 1 * gate.g4_units.m

    from opengate.contrib.dose.doserate import get_ion_z_a_e

    z, a, e = get_ion_z_a_e(rad)
    source = sim.add_source("GenericSource", "ion")
    source.particle = "ion"
    source.ion.Z, source.ion.A = z, a
    source.ion.E = e * gate.g4_units.keV
    source.number_of_primaries = int(n)
    source.position.type = "point"
    source.direction.type = "iso"
    source.energy.mono = 0

    phsp = sim.add_actor("PhaseSpaceActor", "phsp")
    phsp.attached_to = "world"
    phsp.steps_to_store = "first"
    phsp.attributes = [
        "EventID",
        "ParentID",
        "ParticleName",
        "TrackVertexKineticEnergy",
        "TrackCreatorProcess",
        "GlobalTime",
    ]
    phsp.output_filename = "phsp.root"
    sim.run(start_new_process=True)

    d = uproot.open(phsp.get_output_path())["phsp"].arrays(library="np")
    m = d["TrackCreatorProcess"] == "RadioactiveDecay"
    d = {k: v[m] for k, v in d.items()}
    # time of the first decay of each event
    ev = d["EventID"].astype(int)
    # the decays seen (with several threads, the event ids may go beyond n)
    n = len(np.unique(ev))
    t0 = np.full(ev.max() + 1, np.inf)
    first = d["ParentID"] == 1
    np.minimum.at(t0, ev[first], d["GlobalTime"][first])
    prompt = d["GlobalTime"] - t0[ev] < PROMPT_NS
    E = d["TrackVertexKineticEnergy"] / gate.g4_units.keV
    out = {"decays": n, "geant4": geant4_version()}
    for label, mask in (("parent", prompt), ("daughters", ~prompt)):
        out[label] = {}
        for part in ("gamma", "e-"):
            x = E[mask & (d["ParticleName"] == part)]
            out[label][part] = {
                "n": len(x) / n,
                "E": float(x.sum() / n),
                "n_ge1": np.count_nonzero(x >= EMIN_KEV) / n,
                "E_ge1": float(x[x >= EMIN_KEV].sum() / n),
            }
    return out


def _db_lines(rad, kinds, database):
    e, w = [], []
    for k in kinds:
        try:
            t = rd.lines(rad, k, database)
        except rd.NotInDatabase:
            continue
        e += list(t["energy_keV"])
        w += list(t["intensity"])
    return np.array(e, float), np.array(w, float)


def _db_beta(rad, database):
    """betas per decay and their energy per decay (keV)"""
    try:
        s = rd.spectrum(rad, "beta-", database)
    except rd.NotInDatabase:
        return 0.0, 0.0
    e, y = np.asarray(s["energy_keV"], float), np.asarray(s["dn_de"], float)
    if s["binning"] == "edges":
        c, w = 0.5 * (e[1:] + e[:-1]), np.diff(e)
        return float(np.sum(y * w)), float(np.sum(c * y * w))
    return float(np.trapezoid(y, e)), float(np.trapezoid(e * y, e))


def db_emission(rad, database=DATABASE):
    """
    What the VRT modes emit per decay (decay data, lines above EMIN_KEV):
    photons (gamma and X lines) and electrons (beta spectrum, conversion and
    Auger lines), number and energy (keV).
    """
    pe, pw = _db_lines(rad, ("gamma", "X"), database)
    ce, cw = _db_lines(rad, ("ce", "auger"), database)
    nb, eb = _db_beta(rad, database)
    p, c = pe >= EMIN_KEV, ce >= EMIN_KEV
    return {
        "gamma": {"n": float(pw[p].sum()), "E": float((pe * pw)[p].sum())},
        "e-": {"n": float(cw[c].sum() + nb), "E": float((ce * cw)[c].sum() + eb)},
    }


def expected_vrt_ratio(g4_em, rad, database=DATABASE):
    """
    The ratio VRT / analog expected from the emissions alone, for the electron
    and the photon parts: the energy per decay of the decay data (lines above
    EMIN_KEV) over the energy that Geant4 emits (all, for the parent).
    """
    db = db_emission(rad, database)
    p = g4_em["parent"]
    return {
        part: db[part]["E"] / p[part]["E"] if p[part]["E"] > 0 else 1.0
        for part in ("e-", "gamma")
    }


# ---------------------------------------------------------------------------
# dose simulations of the patient


def build_simulation(rad, mode, grid, n, threads, seed, output, data=DATA):
    """
    One opengate_dose_rate simulation of the patient: mode "analog" (ion
    source, production cut 0.1 mm in the CT, nested navigation), "e-" or
    "gamma_tle" (the tool as it is used). The dose grid is the activity grid.
    n decays (activity n Bq during 1 s).
    """
    data = pathlib.Path(data)
    p = Box()
    p.ct_image = str(data / "ct_native.mhd")
    p.activity_image = str(data / f"activity_{grid}.mhd")
    p.radionuclide = rad
    p.activity_bq = n
    p.number_of_threads = threads
    p.visu = False
    p.verbose = False
    p.density_tolerance_gcm3 = 0.05
    p.output_folder = str(output)
    p.mode = "" if mode == "analog" else mode
    p.database = DATABASE
    sim = create_simulation(p)
    sim.random_seed = seed
    sim.progress_bar = False
    sim.verbose_level = gate.logger.NONE
    sim.volume_manager.get_volume("ct").dump_label_image = None
    dose = sim.get_actor("dose")
    dose.dose_uncertainty.active = False
    dose.dose_squared.active = False
    dose.edep.write_to_disk = False
    if mode == "analog":
        mm = gate.g4_units.mm
        pm = sim.physics_manager
        pm.set_production_cut("ct", "all", None)
        for part in ("electron", "positron", "gamma"):
            pm.set_production_cut("ct", part, 0.1 * mm)
    return sim


def voi_doses(dose_file, grid, data=DATA):
    """mean dose (Gy) in each VOI (mean of the voxel doses)"""
    import SimpleITK as sitk

    info = data_info(data)
    d = sitk.GetArrayFromImage(sitk.ReadImage(str(dose_file)))
    v = sitk.GetArrayFromImage(
        sitk.ReadImage(str(pathlib.Path(data) / f"voi_{grid}.mhd"))
    )
    out = {}
    for k, x in info["grids"][grid]["voi"].items():
        m = v == int(k)
        if m.any():
            out[x["name"]] = float(d[m].mean())
    return out


def run_batch(rad, mode, grid, n, threads, seed, output, data=DATA):
    """one batch: VOI doses per decay (Gy) and the time of the tracking (s, wall)"""
    output = pathlib.Path(output)
    sim = build_simulation(rad, mode, grid, n, threads, seed, output, data)
    sim.run(start_new_process=True)
    stats = sim.get_actor("Stats")
    doses = voi_doses(sim.get_actor("dose").dose.get_output_path(), grid, data)
    r = {
        "rad": rad,
        "mode": mode,
        "grid": grid,
        "n": n,
        "seed": seed,
        "threads": threads,
        "duration_s": stats.counts.duration / gate.g4_units.s,
        "dose_gy_per_decay": {k: v / n for k, v in doses.items()},
    }
    (output / "batch.json").write_text(json.dumps(r, indent=1))
    return r


def merge_batches(batches):
    """mean VOI dose per decay and its relative uncertainty (SEM over the batches)"""
    names = batches[0]["dose_gy_per_decay"].keys()
    out = {}
    for name in names:
        v = np.array([b["dose_gy_per_decay"][name] for b in batches])
        m = v.mean()
        u = v.std(ddof=1) / np.sqrt(len(v)) / m if m > 0 and len(v) > 1 else np.nan
        out[name] = {"dose_gy_per_decay": float(m), "rel_unc": float(u)}
    return out


def run_batches(rad, mode, grid, n, threads, batches, output, seed=123456, data=DATA):
    """batches simulations of n decays, with seeds seed, seed + 1, ..."""
    res = []
    for i in range(batches):
        o = pathlib.Path(output) / f"{rad}_{mode}_{grid}" / f"batch_{i:03d}"
        res.append(run_batch(rad, mode, grid, n, threads, seed + i, o, data))
        t = res[-1]["duration_s"]
        print(f"{rad} {mode} {grid} batch {i + 1}/{batches}: {n:.2g} decays, {t:.0f} s")
    return {
        "batches": len(res),
        "decays": n * len(res),
        "duration_s": float(sum(r["duration_s"] for r in res)),
        "voi": merge_batches(res),
    }


def reference_file(rad, grid, data=DATA):
    return pathlib.Path(data) / f"reference_{rad}_{grid}.json"
