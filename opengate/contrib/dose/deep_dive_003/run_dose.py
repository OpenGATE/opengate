#!/usr/bin/env python3
"""
Deep dive 003: one dose rate simulation of the patient (opengate_dose_rate
create_simulation), in one mode:
- analog: the ion source (Geant4 radioactive decay), DoseActor, nested
  navigation, production cut --cut in the CT (reference: 0.1 mm);
- e-, gamma_tle: the VRT modes with their own settings (the tool as used),
  or with --cut, the cut of the reference in the CT.
Dose grid = activity grid (2 or 4 mm). The CT is the native CT of dd_001.
--kill-decay-photons: the electron part of the analog dose.

Output: <out>/<name>/ with the dose images, dose_rate_param.json and
summary.json (times, counts, settings). A campaign is a set of jobs (one
seed each) in RESULTS/<campaign>/jobs/, merged with merge_jobs.py, e.g.
  for i in $(seq 0 99); do
    python run_dose.py --rad Lu177 --mode analog --cut 0.1 --n 3e6 --light \
      --seed $((1000 + i)) --tag _j$i --out $DD003_WORK/results/Lu177_analog_2mm_cut0.1/jobs
  done
"""

import json
import pathlib
import time

import click
from box import Box

import opengate as gate
from opengate.contrib.dose.doserate import create_simulation
from dd003_config import DATA, RESULTS

NUCLIDES = ["Lu177", "Y90", "Tc99m", "I131", "In111", "Xe131m"]


def roi_doses(dose_file, voi_file, info, grid):
    """mean dose (Gy, for the simulated decays) in each VOI"""
    import numpy as np
    import SimpleITK as sitk

    d = sitk.GetArrayFromImage(sitk.ReadImage(str(dose_file)))
    v = sitk.GetArrayFromImage(sitk.ReadImage(str(voi_file)))
    out = {}
    for k, x in info["grids"][grid]["voi"].items():
        m = v == int(k)
        out[x["name"]] = float(d[m].mean()) if m.any() else None
    return out


@click.command()
@click.option("--rad", default="Lu177", type=click.Choice(NUCLIDES))
@click.option(
    "--mode", default="analog", type=click.Choice(["analog", "e-", "gamma_tle"])
)
@click.option("--grid", default="2mm", type=click.Choice(["2mm", "4mm"]))
@click.option("--n", default=1e5, help="number of decays (activity_bq x 1 s)")
@click.option("--cut", default=None, type=float, help="production cut in the CT (mm)")
@click.option("--threads", default=1)
@click.option("--seed", default=123456)
@click.option("--database", default="ensdf,icrp107", help="VRT modes")
@click.option("--data", default=str(DATA))
@click.option("--out", default=str(RESULTS))
@click.option("--tag", default="")
@click.option("--light", is_flag=True, help="dose image only (jobs: merge_jobs.py)")
@click.option(
    "--kill-decay-photons",
    is_flag=True,
    help="analog: no dose from the photons of the decay (killed at their "
    "first interaction, steps ignored): the electron part of the analog dose",
)
def go(
    rad,
    mode,
    grid,
    n,
    cut,
    threads,
    seed,
    database,
    data,
    out,
    tag,
    light,
    kill_decay_photons,
):
    data = pathlib.Path(data)
    info = json.loads((data / "data_info.json").read_text())
    c = "" if cut is None else f"_cut{cut:g}"
    k = "_nophot" if kill_decay_photons else ""
    name = f"{rad}_{mode}{k}_{grid}{c}_n{n:.0e}_s{seed}{tag}".replace("+", "")
    folder = pathlib.Path(out) / name
    folder.mkdir(parents=True, exist_ok=True)

    p = Box()
    p.ct_image = str(data / info["ct"])
    p.activity_image = str(data / f"activity_{grid}.mhd")
    p.radionuclide = rad
    p.activity_bq = n
    p.number_of_threads = threads
    p.visu = False
    p.verbose = False
    p.density_tolerance_gcm3 = 0.05
    p.output_folder = str(folder)
    p.mode = "" if mode == "analog" else mode
    p.database = database.split(",")

    sim = create_simulation(p)
    sim.random_seed = seed
    sim.progress_bar = False
    sim.verbose_level = gate.logger.NONE
    ct = sim.volume_manager.get_volume("ct")
    ct.dump_label_image = None
    dose = sim.get_actor("dose")
    if light:
        dose.dose_uncertainty.active = False
        dose.dose_squared.active = False
        dose.edep.write_to_disk = False
    if kill_decay_photons:
        from opengate.actors.filters import GateFilterBuilder

        F = GateFilterBuilder()
        kill = sim.add_actor("KillAccordingProcessesActor", "kill_decay_photons")
        kill.attached_to = "ct"
        kill.processes_to_kill = ["all"]
        # the photons of the decay are killed at their first interaction, with
        # their secondaries; the dose actor ignores their steps (with a
        # 0.1 mm cut the Compton electron is not produced: its energy is
        # deposited at the photon step)
        decay_photon = (F.ParticleName == "gamma") & (
            F.TrackCreatorProcess == "RadioactiveDecay"
        )
        kill.filter = decay_photon
        sim.get_actor("dose").filter = ~decay_photon
    if cut is not None:
        mm = gate.g4_units.mm
        pm = sim.physics_manager
        pm.set_production_cut("ct", "all", None)
        for part in ("electron", "positron", "gamma"):
            pm.set_production_cut("ct", part, cut * mm)

    t0 = time.time()
    sim.run(start_new_process=True)
    wall = time.time() - t0
    cnt = sim.get_actor("stats").counts
    s = gate.g4_units.s
    summary = {
        "name": name,
        "rad": rad,
        "mode": mode,
        "grid": grid,
        "n": n,
        "cut_mm": cut,
        "kill_decay_photons": kill_decay_photons,
        "threads": threads,
        "seed": seed,
        "database": p.database,
        "ct": p.ct_image,
        "wall_s": wall,
        "init_s": cnt.init / s,
        "duration_s": cnt.duration / s,
        "events": cnt.events,
        "tracks": cnt.tracks,
        "steps": cnt.steps,
        "track_types": cnt.track_types,
    }
    if kill_decay_photons:
        summary["killed"] = sim.get_actor(
            "kill_decay_photons"
        ).number_of_killed_particles
    summary["roi_dose_gy"] = roi_doses(
        folder / "output_dose.mhd", data / f"voi_{grid}.mhd", info, grid
    )
    (folder / "summary.json").write_text(json.dumps(summary, indent=1))
    print(
        f"{name}: tracking {summary['duration_s']:.1f} s, init {summary['init_s']:.1f} s, "
        f"wall {wall:.1f} s, events {cnt.events}, steps/event {cnt.steps / max(cnt.events, 1):.1f}"
    )


if __name__ == "__main__":
    go()
