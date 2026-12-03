#!/usr/bin/env python3
"""
Deep dive 003 (dose rate validation): the figures and the tables, from DATA
and RESULTS (dd003_config.py), written in FIGURES.

- fig_data.png: coronal CT and activity, with the VOI (check of the data);
- fig_vrt_vs_analog.png: VRT / analog - 1 per VOI and radionuclide, raw and
  corrected for the emission differences;
- fig_profiles.png: dose profiles through the 20 mm liver lesion (mean over a
  10 mm band), Lu177 and In111, analog and VRT;
- tables.rst: the tables of the deep dive (list-table), numbered as in the text.

Campaigns (RESULTS/<name>/merged.json, see merge_jobs.py): <rad>_analog_<grid>_cut0.1
(I131: <...>_parent, Xe131m subtracted), <rad>_e-_<grid>, <rad>_gamma_tle_<grid>,
and for the electron / photon split <rad>_analog_nophot_<grid>_cut0.1.
Emissions: RESULTS/emission.json (test158a format).
"""

import json

import matplotlib
import numpy as np
import SimpleITK as sitk

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from dd003_config import DATA, FIGURES, RESULTS

NUCLIDES = ["Lu177", "Y90", "Tc99m", "I131", "In111"]
ORGANS = [
    "liver",
    "kidney_l",
    "kidney_r",
    "spleen",
    "lungs",
    "bladder",
    "prostate",
    "heart",
    "lumbar_spine",
    "bowel",
    "lesions",
]
SPHERES = [
    "liver_40",
    "liver_20",
    "liver_10",
    "lung_40",
    "lung_20",
    "lung_10",
    "spine_20",
    "spine_10",
]
VOIS = ORGANS + SPHERES

# categorical slots, fixed order (as dd_001)
C1, C2, C3, C4, C5 = "#2a78d6", "#1baf7a", "#eb6834", "#6250d6", "#c4407a"
INK = "#3d3d3a"
MUTED = "#8a897f"
GRIDLINE = "#e6e5df"


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=8)
    ax.grid(True, color=GRIDLINE, lw=0.6)
    ax.set_axisbelow(True)


def save(fig, name):
    FIGURES.mkdir(parents=True, exist_ok=True)
    f = FIGURES / name
    fig.savefig(f, dpi=150)
    plt.close(fig)
    print(f)


def load(name):
    f = RESULTS / name / "merged.json"
    return json.loads(f.read_text()) if f.exists() else None


def analog_name(rad, grid, nophot=False):
    n = f"{rad}_analog{'_nophot' if nophot else ''}_{grid}_cut0.1"
    return n + "_parent" if rad == "I131" else n


def emissions():
    return json.loads((RESULTS / "emission.json").read_text())


def compare(rad, grid, em):
    """per VOI: raw and corrected VRT / analog - 1, uncertainty, gamma fraction"""
    A = load(analog_name(rad, grid))
    E = load(f"{rad}_e-_{grid}")
    G = load(f"{rad}_gamma_tle_{grid}")
    if A is None or E is None:
        return None
    k = em[rad]["expected_vrt_ratio"]
    out = {}
    for v in VOIS:
        if v not in A["roi"] or v not in E["roi"]:
            continue
        a, ua = A["roi"][v]["dose_gy_per_decay"], A["roi"][v]["rel_unc"]
        e, ue = E["roi"][v]["dose_gy_per_decay"], E["roi"][v]["rel_unc"]
        g, ug = 0.0, 0.0
        if rad != "Y90" and G is not None:
            g, ug = G["roi"][v]["dose_gy_per_decay"], G["roi"][v]["rel_unc"]
        t = e + g
        uv = np.hypot(e * ue, g * ug) / t
        raw = t / a - 1
        corr = (e / k["e-"] + g / k["gamma"]) / a - 1
        out[v] = {
            "raw": raw,
            "corr": corr,
            "unc": (1 + raw) * np.hypot(ua, uv),
            "gamma": g / t,
            "analog": a,
        }
    return out


def split(rad, grid):
    """electron part (analog with the decay photons killed) and photon part
    (analog - electron part) against VRT e- and gamma_tle"""
    A, N = load(analog_name(rad, grid)), load(analog_name(rad, grid, True))
    E, G = load(f"{rad}_e-_{grid}"), load(f"{rad}_gamma_tle_{grid}")
    if None in (A, N, E, G):
        return None
    out = {}
    for v in VOIS:
        a, ua = A["roi"][v]["dose_gy_per_decay"], A["roi"][v]["rel_unc"]
        n, un = N["roi"][v]["dose_gy_per_decay"], N["roi"][v]["rel_unc"]
        e, ue = E["roi"][v]["dose_gy_per_decay"], E["roi"][v]["rel_unc"]
        g, ug = G["roi"][v]["dose_gy_per_decay"], G["roi"][v]["rel_unc"]
        p = a - n
        up = np.hypot(a * ua, n * un) / p
        out[v] = {
            "e": e / n - 1,
            "ue": e / n * np.hypot(ue, un),
            "g": g / p - 1,
            "ug": g / p * np.hypot(ug, up),
        }
    return out


def t1(c, v, ref=0.01):
    """CPU time (s, sum over the jobs) for an uncertainty ref on VOI v"""
    u = c["roi"][v]["rel_unc"]
    return c["duration_s"] * (u / ref) ** 2


def t1_vrt(rad, grid, v, ref=0.01):
    """VRT: e- and gamma_tle, the time of each set to minimise the total time
    for an uncertainty ref on the sum: (sqrt(a) + sqrt(b))^2 / ref^2, with
    a = (f_e u_e)^2 T_e, b = (f_g u_g)^2 T_g"""
    E, G = load(f"{rad}_e-_{grid}"), load(f"{rad}_gamma_tle_{grid}")
    e, ue = E["roi"][v]["dose_gy_per_decay"], E["roi"][v]["rel_unc"]
    s = np.sqrt(E["duration_s"]) * ue * e
    tot = e
    if rad != "Y90":
        g, ug = G["roi"][v]["dose_gy_per_decay"], G["roi"][v]["rel_unc"]
        s += np.sqrt(G["duration_s"]) * ug * g
        tot += g
    return (s / tot / ref) ** 2


# ---------------------------------------------------------------------------
# tables


def list_table(title, header, rows, widths=None):
    s = [f".. list-table:: {title}", "   :header-rows: 1"]
    if widths:
        s.append(f"   :widths: {' '.join(str(w) for w in widths)}")
    s.append("")
    for r in [header] + rows:
        s.append(f"   * - {r[0]}")
        for x in r[1:]:
            s.append(f"     - {x}")
    return "\n".join(s) + "\n"


def pc(x, u=None, d=2):
    if x is None or not np.isfinite(x):
        return "-"
    s = f"{100 * x:+.{d}f}"
    if u is not None:
        s += f" ± {100 * u:.{d}f}"
    return s


def tables(em, grid="2mm"):
    out = []
    # Table 1: emissions
    rows = []
    for rad in NUCLIDES:
        g, d, k = (
            em[rad]["g4"]["parent"],
            em[rad]["data"],
            em[rad]["expected_vrt_ratio"],
        )
        rows.append(
            [
                rad,
                f"{g['e-']['E']:.2f}",
                f"{g['e-']['E_ge1']:.2f}",
                f"{d['e-']['E']:.2f}",
                pc(k["e-"] - 1),
                f"{g['gamma']['E']:.2f}",
                f"{d['gamma']['E']:.2f}",
                pc(k["gamma"] - 1) if g["gamma"]["E"] > 1 else "-",
            ]
        )
    out.append(
        list_table(
            "**Table 1.** Energy emitted per decay of the parent (keV): Geant4 "
            "(ion source, 10\\ :sup:`6` decays) and the decay data of the VRT modes "
            "(ENSDF, lines above 1 keV). Ratio: decay data / Geant4 (all) - 1 (%).",
            [
                "",
                "e- Geant4",
                "e- Geant4 ≥ 1 keV",
                "e- data",
                "e- ratio",
                "photons Geant4",
                "photons data",
                "photons ratio",
            ],
            rows,
        )
    )
    # Tables 2 and 3: raw and corrected, per VOI
    cmp = {rad: compare(rad, grid, em) for rad in NUCLIDES}
    for key, num, title in (
        (
            "raw",
            2,
            "VRT / analog - 1 (%), dose per decay in each VOI, 2 mm, "
            "± 1 sigma. Last row: the photon part of the VRT liver dose.",
        ),
        (
            "corr",
            3,
            "Same as Table 2, the VRT electron and photon doses divided "
            "by the emission ratios of Table 1.",
        ),
    ):
        rows = []
        for v in VOIS:
            rows.append(
                [v.replace("_", " ")]
                + [
                    (
                        pc(cmp[r][v][key], cmp[r][v]["unc"])
                        if cmp[r] and v in cmp[r]
                        else "-"
                    )
                    for r in NUCLIDES
                ]
            )
        if key == "raw":
            rows.append(
                ["photons (liver)"]
                + [
                    f"{100 * cmp[r]['liver']['gamma']:.0f} %" if cmp[r] else "-"
                    for r in NUCLIDES
                ]
            )
        out.append(list_table(f"**Table {num}.** {title}", ["VOI"] + NUCLIDES, rows))
    # Table 4: split
    rows = []
    for rad in ("Lu177", "Tc99m", "I131", "In111"):
        s = split(rad, grid)
        if s is None:
            continue
        k = em[rad]["expected_vrt_ratio"]
        rows.append(
            [
                rad,
                pc(k["e-"] - 1),
                pc(s["liver"]["e"], s["liver"]["ue"]),
                pc(s["kidney_l"]["e"], s["kidney_l"]["ue"]),
                pc(k["gamma"] - 1),
                pc(s["liver"]["g"], s["liver"]["ug"]),
                pc(s["kidney_l"]["g"], s["kidney_l"]["ug"]),
            ]
        )
    out.append(
        list_table(
            "**Table 4.** Electron and photon parts, VRT / analog - 1 (%), 2 mm. "
            "Expected: the emission ratio of Table 1. I131: Xe131m subtracted.",
            [
                "",
                "e- expected",
                "e- liver",
                "e- kidney left",
                "photons expected",
                "photons liver",
                "photons kidney left",
            ],
            rows,
        )
    )
    # Table 5: time for 1 %
    rows = []
    for rad in NUCLIDES:
        A = load(analog_name(rad, grid))
        if A is None:
            continue
        r = [rad]
        for v in ("liver", "kidney_l", "lesions", "liver_20"):
            ta, tv = t1(A, v), t1_vrt(rad, grid, v)
            r.append(f"{ta:.0f} / {tv:.1f} (x {ta / tv:.0f})")
        rows.append(r)
    out.append(
        list_table(
            "**Table 5.** CPU time (s, one thread) for 1 % on the mean dose of a "
            "VOI, analog / VRT (speed-up), 2 mm. VRT: the e- and gamma_tle times "
            "that give 1 % on the sum in the shortest total time.",
            ["", "liver", "kidney left", "lesions", "liver 20 mm"],
            rows,
        )
    )
    # Table 6: 2 vs 4 mm
    rows = []
    for rad in NUCLIDES:
        c2, c4 = compare(rad, "2mm", em), compare(rad, "4mm", em)
        if c4 is None:
            continue
        r = [rad]
        for v in ("liver", "kidney_l", "lesions", "liver_20", "lung_20"):
            r.append(f"{pc(c2[v]['corr'], d=1)} / {pc(c4[v]['corr'], d=1)}")
        A2, A4 = load(analog_name(rad, "2mm")), load(analog_name(rad, "4mm"))
        r.append(
            f"{t1_vrt(rad, '2mm', 'liver'):.1f} / {t1_vrt(rad, '4mm', 'liver'):.1f}"
        )
        r.append(
            f"{A4['roi']['liver_20']['dose_gy_per_decay'] / A2['roi']['liver_20']['dose_gy_per_decay']:.3f}"
        )
        rows.append(r)
    if rows:
        out.append(
            list_table(
                "**Table 6.** 2 mm / 4 mm dose grid: corrected VRT / analog - 1 (%), "
                "VRT CPU time for 1 % on the liver (s), and the analog dose of the "
                "20 mm liver lesion, 4 mm / 2 mm.",
                [
                    "",
                    "liver",
                    "kidney left",
                    "lesions",
                    "liver 20 mm",
                    "lung 20 mm",
                    "VRT 1 % liver (s)",
                    "liver 20 mm, 4 / 2 mm",
                ],
                rows,
            )
        )
    FIGURES.mkdir(parents=True, exist_ok=True)
    (FIGURES / "tables.rst").write_text("\n".join(out))
    print(FIGURES / "tables.rst")
    return cmp


# ---------------------------------------------------------------------------
# figures


def fig_vrt_vs_analog(cmp):
    fig, axs = plt.subplots(1, 5, figsize=(13, 5.2), sharey=True)
    y = np.arange(len(VOIS))[::-1]
    for ax, rad in zip(axs, NUCLIDES):
        c = cmp[rad]
        style(ax)
        ax.axvspan(-1, 1, color=GRIDLINE, alpha=0.6, lw=0)
        ax.axvline(0, color=MUTED, lw=0.8)
        for v, yy in zip(VOIS, y):
            if v not in c:
                continue
            u = c[v]["unc"]
            ax.errorbar(
                100 * c[v]["raw"],
                yy + 0.15,
                xerr=100 * u,
                fmt="o",
                ms=4,
                mfc="white",
                mec=C3,
                ecolor=C3,
                elinewidth=1,
            )
            ax.errorbar(
                100 * c[v]["corr"],
                yy - 0.15,
                xerr=100 * u,
                fmt="o",
                ms=4,
                color=C1,
                elinewidth=1,
            )
        ax.set_xlim(-8, 6)
        ax.set_title(rad, fontsize=10, color=INK)
        ax.set_xlabel("VRT / analog - 1 (%)", fontsize=8, color=INK)
    axs[0].set_yticks(y)
    axs[0].set_yticklabels([v.replace("_", " ") for v in VOIS])
    axs[0].plot([], [], "o", mfc="white", mec=C3, label="raw")
    axs[0].plot([], [], "o", color=C1, label="corrected for the emissions")
    fig.legend(loc="upper center", ncol=2, frameon=False, fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    save(fig, "fig_vrt_vs_analog.png")


def read(path):
    return sitk.ReadImage(str(path))


def fig_profiles():
    info = json.loads((DATA / "data_info.json").read_text())
    les = [x for x in info["lesions"].values() if x["name"] == "liver_20"][0]
    fig, axs = plt.subplots(
        2, 2, figsize=(10, 5.5), sharex=True, gridspec_kw={"height_ratios": [2, 1]}
    )
    for j, rad in enumerate(("Lu177", "In111")):
        names = {
            "analog": analog_name(rad, "2mm"),
            "e": f"{rad}_e-_2mm",
            "g": f"{rad}_gamma_tle_2mm",
        }
        imgs = {k: read(RESULTS / n / "dose.mhd") for k, n in names.items()}
        unc = read(RESULTS / names["analog"] / "dose_rel_unc.mhd")
        idx = imgs["analog"].TransformPhysicalPointToIndex(les["center_mm"])
        # mean over a band of 5 x 5 voxels (10 mm) around the line
        sl = (slice(idx[2] - 2, idx[2] + 3), slice(idx[1] - 2, idx[1] + 3))
        full = {k: sitk.GetArrayFromImage(im)[sl] for k, im in imgs.items()}
        arr = {k: a.mean(axis=(0, 1)) * 1e15 for k, a in full.items()}
        da = full["analog"] * sitk.GetArrayFromImage(unc)[sl]
        ua = np.sqrt((da**2).sum(axis=(0, 1))) / np.maximum(
            full["analog"].sum(axis=(0, 1)), 1e-30
        )
        sp, org = imgs["analog"].GetSpacing()[0], imgs["analog"].GetOrigin()[0]
        x = org + sp * np.arange(len(arr["analog"])) - les["center_mm"][0]
        m = np.abs(x) <= 60
        vrt = arr["e"] + arr["g"]
        ax = axs[0, j]
        style(ax)
        ax.plot(x[m], arr["analog"][m], color=C3, lw=2, label="analog")
        ax.plot(x[m], vrt[m], color=C1, lw=1.2, ls="--", label="VRT (e- + gamma_tle)")
        ax.plot(x[m], arr["g"][m], color=C2, lw=1.2, label="VRT gamma_tle")
        ax.set_title(
            f"{rad}, through the 20 mm liver lesion (10 mm band)",
            fontsize=10,
            color=INK,
        )
        ax.set_ylabel("dose per decay (10$^{-15}$ Gy)", fontsize=8, color=INK)
        ax.legend(frameon=False, fontsize=8)
        ax = axs[1, j]
        style(ax)
        r = np.divide(
            vrt, arr["analog"], out=np.full_like(vrt, np.nan), where=arr["analog"] > 0
        )
        ax.fill_between(
            x[m],
            100 * (-2 * ua[m]),
            100 * (2 * ua[m]),
            color=GRIDLINE,
            lw=0,
            label="analog ± 2 sigma",
        )
        ax.plot(x[m], 100 * (r[m] - 1), color=C1, lw=1)
        ax.axhline(0, color=MUTED, lw=0.8)
        ax.set_ylim(-6, 6)
        ax.set_xlabel("x from the lesion center (mm)", fontsize=8, color=INK)
        ax.set_ylabel("VRT / analog - 1 (%)", fontsize=8, color=INK)
        ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    save(fig, "fig_profiles.png")


def fig_data():
    info = json.loads((DATA / "data_info.json").read_text())
    act = read(DATA / "activity_2mm.mhd")
    voi = read(DATA / "voi_2mm.mhd")
    ct = sitk.Resample(
        read(DATA / info["ct"]), act, sitk.Transform(), sitk.sitkLinear, -1000
    )
    les = [x for x in info["lesions"].values() if x["name"] == "liver_20"][0]
    idx = act.TransformPhysicalPointToIndex(les["center_mm"])
    j = idx[1]  # coronal slice through the 20 mm liver lesion
    c = sitk.GetArrayFromImage(ct)[:, j, :]
    a = sitk.GetArrayFromImage(act)[:, j, :]
    v = sitk.GetArrayFromImage(voi)[:, j, :]
    sp = act.GetSpacing()
    ext = (0, c.shape[1] * sp[0], 0, c.shape[0] * sp[2])
    fig, axs = plt.subplots(1, 2, figsize=(8, 6))
    axs[0].imshow(c, cmap="gray", vmin=-400, vmax=400, origin="lower", extent=ext)
    axs[0].contour(
        v > 0, levels=[0.5], colors=[C1], linewidths=0.6, origin="lower", extent=ext
    )
    axs[0].contour(
        v >= 31, levels=[0.5], colors=[C3], linewidths=1, origin="lower", extent=ext
    )
    axs[0].set_title(
        "CT, VOI (blue), artificial lesions (orange)", fontsize=9, color=INK
    )
    axs[1].imshow(
        np.log10(np.maximum(a, a.max() * 1e-4)),
        cmap="magma",
        origin="lower",
        extent=ext,
    )
    axs[1].set_title("activity (log scale)", fontsize=9, color=INK)
    for ax in axs:
        ax.set_xticks([])
        ax.set_yticks([])
    fig.tight_layout()
    save(fig, "fig_data.png")


def main():
    em = emissions()
    cmp = tables(em)
    fig_vrt_vs_analog(cmp)
    fig_profiles()
    fig_data()


if __name__ == "__main__":
    main()
