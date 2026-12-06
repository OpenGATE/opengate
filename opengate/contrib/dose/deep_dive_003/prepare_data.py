#!/usr/bin/env python3
"""
Deep dive 003: the patient data of the validation of opengate_dose_rate.

The patient of deep dive 001, same box and CT (native grid), with:
- the activity (PET, SUL) on a 2 mm grid (the native PET grid, no filter)
  and on a 4 mm grid (as dd_001: Gaussian pre-filter, then linear);
- artificial spherical lesions of 10, 20 and 40 mm diameter, at 10 times
  the mean activity concentration of their host: lungs and liver (10, 20,
  40 mm), lumbar spine (20 mm in L3-L5, 10 mm in L1-L5; 40 mm does not fit in a
  bone of the crop; 10 mm from the other lesions). Each sphere is placed where it fits in its host (distance
  map, 1 mm margin), at least 20 mm from the other lesions. The activity of a
  voxel is replaced by the lesion activity, weighted by the fraction of the
  voxel in the sphere (4x4x4 sub-samples);
- VOIs on both grids: the organs of dd_001 (TotalSegmentator), the patient
  lesions (20), and the artificial lesions (31-38, voxels whose center is in
  the sphere).
Input: the input folder of deep dive 001 (labels, body, PET, lesions) and
its data folder (DD001_DATA: data_info.json, ct_native.mhd). Output: DATA
(dd003_config.py), the CT copied, so that the folder is complete (it is also
the data folder of the advanced test test158).
"""

import json
import pathlib
import shutil
import sys

import click
import numpy as np
import SimpleITK as sitk

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "deep_dive_001"))
from prepare_data import VOIS, LESIONS_ID, resample  # noqa: E402
from dd003_config import DATA  # noqa: E402

# id -> (name, host VOI name, diameter mm, TotalSegmentator ids of the host or None)
LESIONS = {
    33: ("lung_40", "lungs", 40, None),
    32: ("lung_20", "lungs", 20, None),
    31: ("lung_10", "lungs", 10, None),
    36: ("liver_40", "liver", 40, None),
    35: ("liver_20", "liver", 20, None),
    34: ("liver_10", "liver", 10, None),
    38: ("spine_20", "lumbar_spine", 20, [115, 116, 117]),  # L3-L5
    37: ("spine_10", "lumbar_spine", 10, [113, 114, 115, 116, 117]),
}
RATIO = 10.0
MARGIN = 1.0  # mm, between the sphere and the host boundary
GAP = 20.0  # mm, between two lesions (spine: 10 mm, the vertebrae are small)


def grid_centers(img):
    """physical coordinates (z, y, x arrays, numpy order) of the voxel centers"""
    o, s, n = np.array(img.GetOrigin()), np.array(img.GetSpacing()), img.GetSize()
    z = o[2] + s[2] * np.arange(n[2])
    y = o[1] + s[1] * np.arange(n[1])
    x = o[0] + s[0] * np.arange(n[0])
    return z, y, x


def sphere_fraction(img, c, r, sub=4):
    """fraction of each voxel inside the sphere (center c = x, y, z mm, radius r)"""
    s = np.array(img.GetSpacing())
    z, y, x = grid_centers(img)
    f = np.zeros(img.GetSize()[::-1], np.float32)
    # bounding box of the sphere
    kz = np.where(np.abs(z - c[2]) <= r + s[2])[0]
    ky = np.where(np.abs(y - c[1]) <= r + s[1])[0]
    kx = np.where(np.abs(x - c[0]) <= r + s[0])[0]
    off = (np.arange(sub) + 0.5) / sub - 0.5
    for iz in kz:
        for iy in ky:
            for ix in kx:
                pz = z[iz] + off * s[2]
                py = y[iy] + off * s[1]
                px = x[ix] + off * s[0]
                d2 = (
                    (pz[:, None, None] - c[2]) ** 2
                    + (py[None, :, None] - c[1]) ** 2
                    + (px[None, None, :] - c[0]) ** 2
                )
                f[iz, iy, ix] = np.mean(d2 <= r * r)
    return f


def place_lesions(lab, voi2):
    """centers (x, y, z mm) of the artificial lesions, from the native labels"""
    la = sitk.GetArrayFromImage(lab)
    # the labels inside the box of the 2 mm grid only
    z, y, x = grid_centers(voi2)
    s2 = np.array(voi2.GetSpacing())
    lo = np.array([x[0], y[0], z[0]]) - s2 / 2
    hi = np.array([x[-1], y[-1], z[-1]]) + s2 / 2
    zl, yl, xl = grid_centers(lab)
    inbox = (
        ((zl >= lo[2]) & (zl <= hi[2]))[:, None, None]
        & ((yl >= lo[1]) & (yl <= hi[1]))[None, :, None]
        & ((xl >= lo[0]) & (xl <= hi[0]))[None, None, :]
    )
    host_ids = {name: ids for _, (name, ids) in VOIS.items()}
    taken = np.zeros(la.shape, bool)  # lesions placed so far (+ gap)
    taken |= (
        sitk.GetArrayFromImage(
            sitk.Resample(
                sitk.ReadImage(str(PATIENT / "lesions_merged.nii.gz")),
                lab,
                sitk.Transform(),
                sitk.sitkNearestNeighbor,
                0,
            )
        )
        > 0
    )
    centers = {}
    for k, (name, host, diam, ts_ids) in LESIONS.items():
        r = diam / 2
        ids = ts_ids or host_ids[host]
        m = np.isin(la, ids) & inbox
        mi = sitk.GetImageFromArray(m.astype(np.uint8))
        mi.CopyInformation(lab)
        d = sitk.GetArrayFromImage(
            sitk.SignedMaurerDistanceMap(
                mi, insideIsPositive=True, squaredDistance=False, useImageSpacing=True
            )
        )
        # distance to the other lesions (+ gap)
        ti = sitk.GetImageFromArray(taken.astype(np.uint8))
        ti.CopyInformation(lab)
        dt = sitk.GetArrayFromImage(
            sitk.SignedMaurerDistanceMap(
                ti, insideIsPositive=False, squaredDistance=False, useImageSpacing=True
            )
        )
        gap = 10.0 if host == "lumbar_spine" else GAP
        score = np.minimum(d - r - MARGIN, dt - r - gap)
        idx = np.unravel_index(np.argmax(score), score.shape)
        if score[idx] < 0:
            raise ValueError(f"{name}: no room (best margin {score[idx]:.1f} mm)")
        c = np.array([xl[idx[2]], yl[idx[1]], zl[idx[0]]])
        centers[k] = c
        # mark the sphere as taken
        taken |= (
            (zl[:, None, None] - c[2]) ** 2
            + (yl[None, :, None] - c[1]) ** 2
            + (xl[None, None, :] - c[0]) ** 2
        ) <= r * r
        print(
            f"lesion {k} {name:9s} center {np.round(c, 1)} mm, margin {score[idx]:.1f} mm"
        )
    return centers


@click.command()
@click.argument("input_folder", type=click.Path(exists=True))
@click.argument("dd001_data", type=click.Path(exists=True))
@click.option("--output", default=None, help="default: DATA (dd003_config.py)")
def go(input_folder, dd001_data, output):
    global PATIENT
    PATIENT = pathlib.Path(input_folder)
    out = pathlib.Path(output or DATA)
    out.mkdir(parents=True, exist_ok=True)
    dd001 = pathlib.Path(dd001_data)
    info001 = json.loads((dd001 / "data_info.json").read_text())
    box_min, box_size = info001["box_min"], info001["box_size"]
    for ext in (".mhd", ".raw"):
        shutil.copy(dd001 / f"ct_native{ext}", out / f"ct_native{ext}")

    lab = sitk.ReadImage(str(PATIENT / "labels.nii.gz"))
    body = sitk.ReadImage(str(PATIENT / "body.nii.gz"))
    pet = sitk.ReadImage(str(PATIENT / "pet_sul.nii.gz"), sitk.sitkFloat32)
    les = sitk.ReadImage(str(PATIENT / "lesions_merged.nii.gz"))

    # VOIs of dd_001 on the native CT grid
    la = sitk.GetArrayFromImage(lab)
    voi_a = np.zeros(la.shape, np.uint8)
    for k, (_, ids) in VOIS.items():
        voi_a[np.isin(la, ids)] = k
    les_r = sitk.Resample(les, lab, sitk.Transform(), sitk.sitkNearestNeighbor, 0)
    voi_a[sitk.GetArrayFromImage(les_r) > 0] = LESIONS_ID
    voi = sitk.GetImageFromArray(voi_a)
    voi.CopyInformation(lab)

    grids = {}
    for g, sp, prefilter in (("2mm", 2.0, False), ("4mm", 4.0, True)):
        spacing = (sp, sp, sp)
        b = resample(body, spacing, box_min, box_size, sitk.sitkNearestNeighbor, 0)
        act = resample(pet, spacing, box_min, box_size, sitk.sitkLinear, 0, prefilter)
        a = sitk.GetArrayFromImage(act)
        a[sitk.GetArrayFromImage(b) == 0] = 0
        a[a < 0] = 0
        v = resample(voi, spacing, box_min, box_size, sitk.sitkNearestNeighbor, 0)
        grids[g] = [act, a, v, sitk.GetArrayFromImage(v)]

    centers = place_lesions(lab, grids["2mm"][2])

    names = {k: v[0] for k, v in VOIS.items()} | {LESIONS_ID: "lesions"}
    info = {
        "patient": PATIENT.name,
        "box_min": box_min,
        "box_size": box_size,
        "ct": "ct_native.mhd",
        "ratio": RATIO,
        "lesions": {},
        "grids": {},
    }
    for g, (act, a, v, va) in grids.items():
        a0 = a.copy()
        for k, (name, host, diam, _) in LESIONS.items():
            host_k = [kk for kk, n in names.items() if n == host][0]
            conc = a0[va == host_k].mean() * RATIO
            f = sphere_fraction(act, centers[k], diam / 2)
            a[:] = a * (1 - f) + conc * f
            zc, yc, xc = grid_centers(act)
            inside = (
                (zc[:, None, None] - centers[k][2]) ** 2
                + (yc[None, :, None] - centers[k][1]) ** 2
                + (xc[None, None, :] - centers[k][0]) ** 2
            ) <= (diam / 2) ** 2
            va[inside] = k
            if g == "2mm":
                info["lesions"][str(k)] = {
                    "name": name,
                    "host": host,
                    "diameter_mm": diam,
                    "center_mm": [float(x) for x in centers[k]],
                    "concentration_sul": float(conc),
                }
        ai = sitk.GetImageFromArray(a.astype(np.float32))
        ai.CopyInformation(act)
        sitk.WriteImage(ai, str(out / f"activity_{g}.mhd"))
        vi = sitk.GetImageFromArray(va)
        vi.CopyInformation(v)
        sitk.WriteImage(vi, str(out / f"voi_{g}.mhd"))
        allnames = names | {k: L[0] for k, L in LESIONS.items()}
        gi = {"spacing": act.GetSpacing(), "size": act.GetSize(), "voi": {}}
        for k, n in allnames.items():
            m = va == k
            gi["voi"][str(k)] = {
                "name": n,
                "voxels": int(m.sum()),
                "activity_fraction": float(a[m].sum() / a.sum()),
            }
            print(
                f"{g} VOI {k:2d} {n:14s} {m.sum():8d} voxels, activity {100 * a[m].sum() / a.sum():5.2f} %"
            )
        info["grids"][g] = gi
    (out / "data_info.json").write_text(json.dumps(info, indent=2))


if __name__ == "__main__":
    go()
