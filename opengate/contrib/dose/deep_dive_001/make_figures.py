#!/usr/bin/env python3
"""
Deep dive 001 (regular navigation): all the figures, from DATA and RESULTS
(dd001_config.py), written in FIGURES.

- fig_step_ratio.png: predicted step ratio vs tolerance (label_stats.py);
- fig_ct_labels.png: axial CT slice and its labels (tolerance 0.05);
- fig_dose_profile.png: dose profile through the kidneys, gamma_tle, native
  CT, nested vs regular, with and without the TLE step split (the 1e7 timing
  runs of run_all.sh);
- fig_data_qc.png: coronal CT, labels, activity and VOIs (check of the data).
"""

import json
import numpy as np
import SimpleITK as sitk
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from label_stats import hu_to_labels
import opengate as gate
from opengate.geometry.materials import HounsfieldUnit_to_material
from opengate.utility import get_data_folder
from dd001_config import DATA, RESULTS, FIGURES

# categorical slots, fixed order
C1, C2, C3, C4 = "#2a78d6", "#1baf7a", "#eb6834", "#6250d6"
GRID_COLORS = {"native": C1, "native_median": C2, "s25": C3, "s5": C4}
INK = "#3d3d3a"
MUTED = "#8a897f"
GRIDLINE = "#e6e5df"


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=9)
    ax.grid(True, color=GRIDLINE, lw=0.6)
    ax.set_axisbelow(True)


def save(fig, name):
    f = FIGURES / name
    fig.savefig(f, dpi=150)
    plt.close(fig)
    print(f)


def grid_name(g, spacing):
    if g == "native":
        return "native ({:.2g} x {:.2g} x {:.2g} mm)".format(*spacing)
    if g == "native_median":
        return "native, median 3x3x3"
    return f"{spacing[0]:g} mm"


def labels_of(ct_a, tol=0.05):
    sim = gate.Simulation()
    vm, _ = HounsfieldUnit_to_material(
        sim,
        tol * gate.g4_units.g_cm3,
        str(get_data_folder() / "Schneider2000MaterialsTable.txt"),
        str(get_data_folder() / "Schneider2000DensitiesTable.txt"),
    )
    return hu_to_labels(ct_a, vm)


def random_lut(n):
    lut = np.random.default_rng(1).random((n + 1, 3)) * 0.8 + 0.2
    lut[0] = 0
    return lut


def fig_step_ratio(res):
    tols = sorted({r["tolerance_gcm3"] for r in res})
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    ax = axes[0]
    for g, c in GRID_COLORS.items():
        rr = sorted(
            [r for r in res if r["grid"] == g], key=lambda r: r["tolerance_gcm3"]
        )
        if not rr:
            continue
        y = [r["step_ratio"] for r in rr]
        ax.plot(
            tols, y, "-o", color=c, lw=2, ms=5, label=grid_name(g, rr[0]["spacing"])
        )
    ax.set_xscale("log")
    ax.set_ylim(0, 1)
    ax.set_xlabel("density tolerance (g/cm3)", color=INK)
    ax.set_ylabel("geometry steps, regular / nested", color=INK)
    ax.set_title(
        "Predicted step ratio (isotropic tracks in the body)", fontsize=10, color=INK
    )
    style(ax)
    ax.legend(fontsize=8, frameon=False)
    ax = axes[1]
    for g, c in GRID_COLORS.items():
        rr = sorted(
            [r for r in res if r["grid"] == g], key=lambda r: r["tolerance_gcm3"]
        )
        if not rr:
            continue
        y = [10 / r["run_length_mm"] for r in rr]
        ax.plot(tols, y, "-o", color=c, lw=2, ms=5)
        if g != "native_median":
            ax.axhline(10 * rr[0]["voxel_crossings_per_mm"], color=c, lw=1.2, ls="--")
    ax.set_xscale("log")
    ax.set_ylim(0)
    ax.set_xlabel("density tolerance (g/cm3)", color=INK)
    ax.set_ylabel("geometry steps per cm", color=INK)
    ax.set_title(
        "Steps per cm: regular (lines), nested (dashed)", fontsize=10, color=INK
    )
    style(ax)
    fig.tight_layout()
    save(fig, "fig_step_ratio.png")


def kidney_slice(voi, sp):
    """Axial slice index (native grid) and 4 mm (z, y) through the kidneys."""
    k = np.where(np.isin(voi, [2, 3]))
    z4, y4 = int(np.median(k[0])), int(np.median(k[1]))
    z = int(round((z4 + 0.5) * 4 / sp[2] - 0.5))
    return z, z4, y4


def fig_ct_labels():
    ct = sitk.ReadImage(str(DATA / "ct_native.mhd"))
    ct_a = sitk.GetArrayFromImage(ct)
    sp = ct.GetSpacing()
    voi = sitk.GetArrayFromImage(sitk.ReadImage(str(DATA / "voi_4mm.mhd")))
    z, _, _ = kidney_slice(voi, sp)
    lab = labels_of(ct_a[z : z + 1])[0]
    lab[ct_a[z] == -1000] = 0  # outside the body: black
    lut = random_lut(int(lab.max()))
    ext = [0, ct_a.shape[2] * sp[0], ct_a.shape[1] * sp[1], 0]
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.8))
    ax[0].imshow(ct_a[z], cmap="gray", vmin=-150, vmax=250, extent=ext)
    ax[0].set_title("CT, axial slice (HU -150 to 250)", fontsize=9, color=INK)
    ax[1].imshow(lut[lab], interpolation="nearest", extent=ext)
    n = len(np.unique(lab[ct_a[z] != -1000]))
    ax[1].set_title(
        f"labels, tolerance 0.05 g/cm3 ({n} materials in this slice)",
        fontsize=9,
        color=INK,
    )
    for a in ax:
        a.set_xticks([])
        a.set_yticks([])
    fig.tight_layout()
    save(fig, "fig_ct_labels.png")


def fig_dose_profile():
    runs = {
        "nested, no split": ("gamma_tle_native_nested_tol0.05_n1e07_s1", C1, "-"),
        "regular, no split": ("gamma_tle_native_regular_tol0.05_n1e07_s1", C3, "-"),
        "regular + split": ("gamma_tle_native_regular_split_tol0.05_n1e07_s1", C2, "-"),
        "nested + split": ("gamma_tle_native_nested_split_tol0.05_n1e07_s1", INK, ":"),
    }
    voi = sitk.GetArrayFromImage(sitk.ReadImage(str(DATA / "voi_4mm.mhd")))
    _, z4, y4 = kidney_slice(voi, (4, 4, 4))
    kid = np.where(np.isin(voi[z4, y4], [2, 3]))[0]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    for label, (name, c, ls) in runs.items():
        f = RESULTS / "dose" / name / "output_dose.mhd"
        if not f.exists():
            print(f"missing {f}")
            continue
        d = sitk.GetArrayFromImage(sitk.ReadImage(str(f)))
        prof = d[z4, y4]
        x = (np.arange(len(prof)) + 0.5) * 4
        lw = 2.4 if ls == ":" else 1.6
        ax.plot(x, prof * 1e6, ls=ls, color=c, lw=lw, label=label)
    for k in (kid.min(), kid.max()):
        ax.axvline(k * 4 + (0 if k == kid.min() else 4), color=MUTED, lw=0.8, ls="--")
    ax.set_xlabel("x (mm), line through the kidneys (dashed: kidney limits)", color=INK)
    ax.set_ylabel("dose (µGy), 10^7 decays", color=INK)
    ax.set_title(
        "gamma_tle, native CT, tolerance 0.05 g/cm3, 4 mm dose voxels",
        fontsize=10,
        color=INK,
    )
    style(ax)
    ax.legend(fontsize=8, frameon=False, ncol=2)
    fig.tight_layout()
    save(fig, "fig_dose_profile.png")


def fig_data_qc():
    ct = sitk.ReadImage(str(DATA / "ct_native.mhd"))
    ct_a = sitk.GetArrayFromImage(ct)
    sp = ct.GetSpacing()
    act = sitk.GetArrayFromImage(sitk.ReadImage(str(DATA / "activity_4mm.mhd")))
    voi = sitk.GetArrayFromImage(sitk.ReadImage(str(DATA / "voi_4mm.mhd")))
    _, _, y4 = kidney_slice(voi, sp)
    y = int(round((y4 + 0.5) * 4 / sp[1] - 0.5))
    lab = labels_of(ct_a[:, y : y + 1, :])[:, 0, :]
    lab[ct_a[:, y, :] == -1000] = 0
    lut = random_lut(int(lab.max()))
    ext = [0, ct_a.shape[2] * sp[0], 0, ct_a.shape[0] * sp[2]]
    fig, axes = plt.subplots(1, 4, figsize=(12, 5))
    axes[0].imshow(
        ct_a[:, y, :], cmap="gray", vmin=-300, vmax=400, origin="lower", extent=ext
    )
    axes[0].set_title("CT (HU -300 to 400)", fontsize=9)
    axes[1].imshow(lut[lab], origin="lower", extent=ext, interpolation="nearest")
    axes[1].set_title("labels, tolerance 0.05 g/cm3", fontsize=9)
    axes[2].imshow(
        act[:, y4, :],
        cmap="gray_r",
        origin="lower",
        extent=ext,
        vmax=np.percentile(act[act > 0], 99.5),
    )
    axes[2].set_title("activity (PET, 4 mm)", fontsize=9)
    axes[3].imshow(
        np.ma.masked_equal(voi[:, y4, :], 0),
        cmap="tab20",
        origin="lower",
        extent=ext,
        interpolation="nearest",
    )
    axes[3].set_title("VOIs (TotalSegmentator, lesions)", fontsize=9)
    for ax in axes:
        ax.set_xticks([])
        ax.set_yticks([])
    fig.tight_layout()
    save(fig, "fig_data_qc.png")


if __name__ == "__main__":
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig_step_ratio(json.load(open(RESULTS / "label_stats.json")))
    fig_ct_labels()
    fig_dose_profile()
    fig_data_qc()
