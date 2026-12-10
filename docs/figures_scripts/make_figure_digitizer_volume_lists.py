#!/usr/bin/env python3
"""
Figure of the DigitizerReadoutActor section (user_guide_reference_actors.rst):
group_volume and discretize_volume as lists of volumes at different depths,
and the singles whose centroid is in a gap (nearest hit crystal). Runs a
small simulation (geometry of test170, 200k primaries, a few seconds).

Usage: python make_figure_digitizer_volume_lists.py [output.png]
Default output: ../source/figures/digitizer_volume_lists.png
"""

import sys
import tempfile
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import uproot
from matplotlib.patches import Rectangle

import opengate as gate

cm = gate.g4_units.cm
keV = gate.g4_units.keV
mm = gate.g4_units.mm

HEAD = dict(z=20 * cm, n=3, pitch=6 * cm, size=5 * cm, box=20 * cm)
LID = dict(z=-20 * cm, n=2, pitch=9 * cm, size=8 * cm, box=20 * cm, holder=18 * cm)


def simulate(out):
    sim = gate.Simulation()
    sim.number_of_threads = 1
    sim.random_seed = 123456
    sim.output_dir = out
    sim.progress_bar = False
    sim.verbose_level = "NONE"
    sim.world.size = [2 * gate.g4_units.m] * 3
    sim.world.material = "G4_AIR"
    head = sim.add_volume("Box", "head")
    head.size = [20 * cm, 20 * cm, 2 * cm]
    head.translation = [0, 0, HEAD["z"]]
    head.material = "G4_AIR"
    crystal = sim.add_volume("Box", "crystal")
    crystal.mother = "head"
    crystal.size = [5 * cm, 5 * cm, 1 * cm]
    crystal.material = "G4_SODIUM_IODIDE"
    crystal.translation = gate.geometry.utility.get_grid_repetition(
        [3, 3, 1], [HEAD["pitch"], HEAD["pitch"], 0]
    )
    lid = sim.add_volume("Box", "lid")
    lid.size = [20 * cm, 20 * cm, 4 * cm]
    lid.translation = [0, 0, LID["z"]]
    lid.material = "G4_AIR"
    holder = sim.add_volume("Box", "holder")
    holder.mother = "lid"
    holder.size = [18 * cm, 18 * cm, 3 * cm]
    holder.material = "G4_AIR"
    lc = sim.add_volume("Box", "lidcrystal")
    lc.mother = "holder"
    lc.size = [8 * cm, 8 * cm, 1 * cm]
    lc.material = "G4_SODIUM_IODIDE"
    lc.translation = gate.geometry.utility.get_grid_repetition(
        [2, 2, 1], [LID["pitch"], LID["pitch"], 0]
    )
    src = sim.add_source("GenericSource", "source")
    src.particle = "gamma"
    src.energy.mono = 511 * keV
    src.direction.type = "iso"
    src.number_of_primaries = 200000
    both = ["crystal", "lidcrystal"]
    hits = sim.add_actor("DigitizerHitsCollectionActor", "Hits")
    hits.attached_to = both
    hits.attributes = [
        "TotalEnergyDeposit",
        "PostPosition",
        "GlobalTime",
        "PreStepUniqueVolumeID",
        "EventID",
    ]
    hits.output_filename = "fig.root"
    ro = sim.add_actor("DigitizerReadoutActor", "Singles")
    ro.attached_to = both
    ro.input_digi_collection = "Hits"
    ro.output_filename = "fig.root"
    ro.policy = "EnergyWeightedCentroidPosition"
    ro.group_volume = ["head", "holder"]
    ro.discretize_volume = both
    sim.run()
    return Path(out) / "fig.root"


def crystal_centres(s):
    c = (np.arange(s["n"]) - (s["n"] - 1) / 2) * s["pitch"]
    return c


def inside_crystal(x, y, s):
    c = crystal_centres(s)
    return (np.abs(x - c[:, None]).min(0) <= s["size"] / 2) & (
        np.abs(y - c[:, None]).min(0) <= s["size"] / 2
    )


def events(hits, singles, s, top):
    """Per event in this structure: hits, centroid, single, snapped flag"""
    hz = hits["PostPosition_Z"]
    hsel = (hz > 0) if top else (hz < 0)
    ssel = (singles["PostPosition_Z"] > 0) if top else (singles["PostPosition_Z"] < 0)
    res = []
    sev = singles["EventID"][ssel]
    sx, sy = singles["PostPosition_X"][ssel], singles["PostPosition_Y"][ssel]
    for e, x0, y0 in zip(sev, sx, sy):
        m = hsel & (hits["EventID"] == e)
        x, y, w = (
            hits["PostPosition_X"][m],
            hits["PostPosition_Y"][m],
            hits["TotalEnergyDeposit"][m],
        )
        cx, cy = np.sum(x * w) / w.sum(), np.sum(y * w) / w.sum()
        snapped = not inside_crystal(np.array([cx]), np.array([cy]), s)[0]
        # number of crystals hit
        c = crystal_centres(s)
        ix = np.abs(x - c[:, None]).argmin(0)
        iy = np.abs(y - c[:, None]).argmin(0)
        ncry = len(set(zip(ix, iy)))
        res.append(
            dict(x=x, y=y, w=w, cx=cx, cy=cy, sx=x0, sy=y0, snapped=snapped, ncry=ncry)
        )
    return res


def pick(evs, n_snapped, n_other):
    a = [e for e in evs if e["snapped"]][:n_snapped]
    b = [e for e in evs if not e["snapped"] and e["ncry"] >= 2][:n_other]
    return a + b


def draw_top(ax, s, evs, title, holder=None):
    h = s["box"] / 2
    ax.add_patch(Rectangle((-h, -h), 2 * h, 2 * h, fc="0.97", ec="0.5", lw=1))
    if holder:
        ax.add_patch(
            Rectangle(
                (-holder / 2,) * 2, holder, holder, fc="none", ec="0.6", lw=0.8, ls=":"
            )
        )
    for cx in crystal_centres(s):
        for cy in crystal_centres(s):
            ax.add_patch(
                Rectangle(
                    (cx - s["size"] / 2, cy - s["size"] / 2),
                    s["size"],
                    s["size"],
                    fc="#dce6f2",
                    ec="#4a6fa5",
                    lw=1,
                )
            )
            ax.plot(cx, cy, "+", color="#4a6fa5", ms=5, mew=0.8)
    colors = plt.cm.tab10(np.arange(10))
    for i, e in enumerate(evs):
        c = colors[i % 10]
        ax.scatter(
            e["x"], e["y"], s=8 + 60 * e["w"] / e["w"].max(), color=c, alpha=0.8, lw=0
        )
        ax.plot(e["cx"], e["cy"], "x", color=c, ms=8, mew=2)
        ax.plot(e["sx"], e["sy"], "o", mfc="none", mec=c, ms=13, mew=2)
        ax.annotate(
            "",
            xy=(e["sx"], e["sy"]),
            xytext=(e["cx"], e["cy"]),
            arrowprops=dict(
                arrowstyle="->", color=c, lw=1.5, ls="--" if e["snapped"] else "-"
            ),
        )
    ax.set_xlim(-h - 5, h + 5)
    ax.set_ylim(-h - 5, h + 5)
    ax.set_aspect("equal")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_title(title, fontsize=10)


def draw_side(ax):
    def box(x, z, w, t, **kw):
        ax.add_patch(Rectangle((x - w / 2, z - t / 2), w, t, **kw))

    box(0, HEAD["z"], 200, 20, fc="0.97", ec="0.5")
    for c in crystal_centres(HEAD):
        box(c, HEAD["z"], 50, 10, fc="#dce6f2", ec="#4a6fa5")
    box(0, LID["z"], 200, 40, fc="0.97", ec="0.5")
    box(0, LID["z"], 180, 30, fc="none", ec="0.6", ls=":")
    for c in crystal_centres(LID):
        box(c, LID["z"], 80, 10, fc="#dce6f2", ec="#4a6fa5")
    ax.plot(0, 0, "*", color="k", ms=10)
    ax.text(8, 0, "source", va="center", fontsize=8)
    kw = dict(fontsize=8, va="center")
    ax.text(105, HEAD["z"] + 14, "head (depth 1)", **kw)
    ax.text(105, HEAD["z"] - 14, "crystal (depth 2)", **kw)
    ax.text(105, LID["z"] + 32, "lid (depth 1)", **kw)
    ax.text(105, LID["z"] + 2, "holder (depth 2)", **kw)
    ax.text(105, LID["z"] - 28, "lidcrystal (depth 3)", **kw)
    ax.text(
        -105,
        -262,
        'group_volume = ["head", "holder"]\ndiscretize_volume = ["crystal", "lidcrystal"]',
        fontsize=8,
        family="monospace",
        va="top",
    )
    ax.set_xlim(-110, 270)
    ax.set_ylim(-300, 240)
    ax.set_aspect("equal")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("z (mm)")
    ax.set_title("(a) two structures, crystals at depths 2 and 3", fontsize=10)


def main(dest):
    tmp = tempfile.mkdtemp()
    f = uproot.open(simulate(tmp))
    hits = f["Hits"].arrays(library="np")
    singles = f["Singles"].arrays(library="np")
    eh = pick(events(hits, singles, HEAD, True), 2, 3)
    el = pick(events(hits, singles, LID, False), 2, 3)
    print("head events", len(eh), "lid events", len(el))
    fig, axs = plt.subplots(
        1, 3, figsize=(15, 5.6), gridspec_kw=dict(width_ratios=[0.9, 1, 1])
    )
    draw_side(axs[0])
    draw_top(axs[1], HEAD, eh, "(b) head, top view: one single per event and head")
    draw_top(
        axs[2],
        LID,
        el,
        "(c) lid, top view: one single per event and holder",
        holder=LID["holder"],
    )
    # legend
    from matplotlib.lines import Line2D

    leg = [
        Line2D(
            [], [], marker="o", ls="", color="0.3", ms=5, label="hits (size: energy)"
        ),
        Line2D(
            [],
            [],
            marker="x",
            ls="",
            color="0.3",
            ms=8,
            mew=2,
            label="energy-weighted centroid",
        ),
        Line2D(
            [],
            [],
            marker="o",
            ls="",
            mfc="none",
            mec="0.3",
            ms=11,
            mew=2,
            label="single (crystal centre)",
        ),
        Line2D([], [], ls="-", color="0.3", label="centroid inside a crystal"),
        Line2D(
            [], [], ls="--", color="0.3", label="centroid in a gap: nearest hit crystal"
        ),
    ]
    fig.legend(handles=leg, loc="lower center", ncol=5, fontsize=9, frameon=False)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(dest, dpi=110)
    print(dest)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        out = Path(sys.argv[1])
    else:
        out = (
            Path(__file__).parent
            / ".."
            / "source"
            / "figures"
            / "digitizer_volume_lists.png"
        )
    main(out)
