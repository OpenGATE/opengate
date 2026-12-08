#!/usr/bin/env python3
"""
Deep dive 001 (regular navigation): one dose rate simulation
(opengate_dose_rate create_simulation, Lu177), with a given CT grid,
navigation, tolerance and TLE step split.

Output: RESULTS/dose/<name>/ with the dose images and summary.json (times,
steps, settings). The analysis is in analyse_dose.py.
"""

import json
import time
import click
from box import Box
import opengate as gate
from opengate.contrib.dose.doserate import create_simulation
import os
from dd001_config import DATA, RESULTS

# DD001_INPROC=1: run in this process (e.g. for a profiler)
SUBPROC = os.environ.get("DD001_INPROC") is None


@click.command()
@click.option("--grid", default="s5", help="CT grid: native, s25, s5")
@click.option("--nav", default="nested", type=click.Choice(["nested", "regular"]))
@click.option("--tol", default=0.05, help="density tolerance g/cm3")
@click.option("--mode", default="gamma_tle", help="gamma_tle, e-, gamma, analog")
@click.option("--n", default=1e5, help="number of decays (activity_bq x 1 s)")
@click.option("--threads", default=1)
@click.option("--seed", default=123456)
@click.option("--hit", default="random", help="DoseActor hit_type")
@click.option("--split/--no-split", default=False, help="TLE split_step_in_voxels")
@click.option("--tag", default="")
def go(grid, nav, tol, mode, n, threads, seed, hit, split, tag):
    sp = "_split" if split else ""
    name = f"{mode}_{grid}_{nav}{sp}_tol{tol:g}_n{n:.0e}_s{seed}{tag}".replace("+", "")
    out = RESULTS / "dose" / name
    out.mkdir(parents=True, exist_ok=True)
    data = DATA

    p = Box()
    p.ct_image = str(data / f"ct_{grid}.mhd")
    p.activity_image = str(data / "activity_4mm.mhd")
    p.radionuclide = "Lu177"
    p.activity_bq = n
    p.number_of_threads = threads
    p.visu = False
    p.verbose = False
    p.density_tolerance_gcm3 = tol
    p.output_folder = str(out)
    p.mode = "" if mode == "analog" else mode
    p.voxel_navigation = nav

    sim = create_simulation(p)
    sim.random_seed = seed
    sim.progress_bar = False
    sim.verbose_level = gate.logger.NONE
    ct = sim.volume_manager.get_volume("ct")
    ct.dump_label_image = None
    dose = sim.get_actor("dose")
    dose.hit_type = hit
    if mode in ("gamma_tle", "e-"):
        # TLEDoseActor: explicit
        dose.split_step_in_voxels = split

    t0 = time.time()
    sim.run(start_new_process=SUBPROC)
    wall = time.time() - t0
    stats = sim.get_actor("stats")
    c = stats.counts
    s = gate.g4_units.s
    summary = {
        "name": name,
        "grid": grid,
        "nav": nav,
        "tol": tol,
        "mode": mode,
        "n": n,
        "threads": threads,
        "seed": seed,
        "hit_type": hit,
        "split": split,
        "materials": len(ct.voxel_materials),
        "wall_s": wall,
        "init_s": c.init / s,
        "duration_s": c.duration / s,
        "events": c.events,
        "tracks": c.tracks,
        "steps": c.steps,
        "track_types": c.track_types,
    }
    with open(out / "summary.json", "w") as f:
        json.dump(summary, f, indent=1)
    print(
        f"{name}: tracking {summary['duration_s']:.1f} s, init {summary['init_s']:.1f} s, "
        f"wall {wall:.1f} s, steps {c.steps}, steps/event {c.steps / max(c.events, 1):.1f}"
    )


if __name__ == "__main__":
    go()
