#!/usr/bin/env python3
"""
Deep dive 001 (regular navigation), step 1: the patient data.

Input folder: ct.nii.gz, labels.nii.gz (TotalSegmentator, 'total' task,
ids of VOIS below), body.nii.gz (body mask), pet_sul.nii.gz (PET),
lesions_merged.nii.gz (lesion mask), all on the CT grid except the PET.
From this PET/CT:
- crop z from 40 mm below the prostate to 20 mm above the lung apex
  (thorax + abdomen + pelvis), x/y on the body mask (+10 mm);
- CT: outside the body -> -1000 HU (no table), native grid, and resampled
  to 2.5 and 5 mm (Gaussian pre-filter, FWHM^2 = s_new^2 - s_old^2 per axis,
  then linear);
- activity: PET (SUL) on a 4 mm grid, outside the body -> 0, negative -> 0;
- VOIs on the 4 mm grid (nearest): organs from the TotalSegmentator labels
  and the lesions.
All images share the same physical box (same center).
Outputs in DATA (dd001_config.py).
"""

import json
import pathlib
import click
import numpy as np
import SimpleITK as sitk
from dd001_config import DATA

# VOI id -> (name, TotalSegmentator ids in labels.json), lesions added apart
VOIS = {
    1: ("liver", [9]),
    2: ("kidney_l", [5]),
    3: ("kidney_r", [6]),
    4: ("spleen", [12]),
    5: ("lungs", [39, 40, 41, 42, 43]),
    6: ("bladder", [14]),
    7: ("prostate", [11]),
    8: ("heart", [20]),
    9: ("lumbar_spine", [113, 114, 115, 116, 117]),
    10: ("bowel", [15, 16, 17]),
}
LESIONS_ID = 20


def z_range(lab_arr, ids, img):
    m = np.isin(lab_arr, ids)
    z = np.where(m.any(axis=(1, 2)))[0]
    o, s = img.GetOrigin()[2], img.GetSpacing()[2]
    return o + z.min() * s, o + z.max() * s


def resample(img, spacing, box_min, box_size, interp, default, prefilter=False):
    size = [int(round(box_size[i] / spacing[i])) for i in range(3)]
    origin = [box_min[i] + spacing[i] / 2 for i in range(3)]
    if prefilter:
        old = img.GetSpacing()
        fwhm = [np.sqrt(max(spacing[i] ** 2 - old[i] ** 2, 0)) for i in range(3)]
        sigma = [f / 2.355 for f in fwhm]
        if max(sigma) > 0:
            img = sitk.SmoothingRecursiveGaussian(
                sitk.Cast(img, sitk.sitkFloat32), sigma
            )
    return sitk.Resample(
        img,
        size,
        sitk.Transform(),
        interp,
        origin,
        spacing,
        (1, 0, 0, 0, 1, 0, 0, 0, 1),
        default,
        img.GetPixelID(),
    )


@click.command()
@click.argument("input_folder", type=click.Path(exists=True))
@click.option("--output", default=None, help="default: DATA (dd001_config.py)")
def go(input_folder, output):
    output = output or DATA
    d = pathlib.Path(input_folder)
    out = pathlib.Path(output)
    out.mkdir(parents=True, exist_ok=True)

    ct = sitk.ReadImage(str(d / "ct.nii.gz"), sitk.sitkFloat32)
    lab = sitk.ReadImage(str(d / "labels.nii.gz"))
    body = sitk.ReadImage(str(d / "body.nii.gz"))
    pet = sitk.ReadImage(str(d / "pet_sul.nii.gz"), sitk.sitkFloat32)
    les = sitk.ReadImage(str(d / "lesions_merged.nii.gz"))
    for im in (lab, body):
        assert im.GetSize() == ct.GetSize()
    assert np.allclose(np.diag(np.array(ct.GetDirection()).reshape(3, 3)), 1)

    lab_a = sitk.GetArrayFromImage(lab)
    body_a = sitk.GetArrayFromImage(body) > 0

    # z box: prostate - 40 mm to lung apex + 20 mm
    z0 = z_range(lab_a, [11], ct)[0] - 40
    z1 = z_range(lab_a, [39, 40, 41, 42, 43], ct)[1] + 20
    # x/y box: body in this z range
    o, s = np.array(ct.GetOrigin()), np.array(ct.GetSpacing())
    kz0 = max(int((z0 - o[2]) / s[2]), 0)
    kz1 = min(int((z1 - o[2]) / s[2]) + 1, ct.GetSize()[2])
    b = body_a[kz0:kz1]
    ys = np.where(b.any(axis=(0, 2)))[0]
    xs = np.where(b.any(axis=(0, 1)))[0]
    x0, x1 = o[0] + xs.min() * s[0] - 10, o[0] + xs.max() * s[0] + 10
    y0, y1 = o[1] + ys.min() * s[1] - 10, o[1] + ys.max() * s[1] + 10
    # extent: a multiple of 20 mm (so 2.5, 4 and 5 mm grids share the box)
    box_min, box_size = [], []
    for a0, a1 in ((x0, x1), (y0, y1), (z0, z1)):
        ext = np.ceil((a1 - a0) / 20) * 20
        c = (a0 + a1) / 2
        box_min.append(c - ext / 2)
        box_size.append(ext)
    print(f"box min {np.round(box_min, 1)} size {box_size} mm")

    # CT: outside the body -> -1000
    ct_a = sitk.GetArrayFromImage(ct)
    ct_a[~body_a] = -1000
    ct_m = sitk.GetImageFromArray(ct_a)
    ct_m.CopyInformation(ct)

    # native grid: keep the native spacing, the box rounded to it
    native = tuple(float(x) for x in ct.GetSpacing())
    grids = {"native": native, "s25": (2.5, 2.5, 2.5), "s5": (5.0, 5.0, 5.0)}
    info = {"input": str(d), "box_min": box_min, "box_size": box_size, "ct": {}}
    for name, sp in grids.items():
        img = resample(
            ct_m, sp, box_min, box_size, sitk.sitkLinear, -1000, name != "native"
        )
        img = sitk.Cast(sitk.Round(img), sitk.sitkInt16)
        f = out / f"ct_{name}.mhd"
        sitk.WriteImage(img, str(f))
        info["ct"][name] = {"file": f.name, "spacing": sp, "size": img.GetSize()}
        print(f"{f} {img.GetSize()} {sp}")

    # 4 mm grid: activity and VOIs
    sp4 = (4.0, 4.0, 4.0)
    body4 = resample(body, sp4, box_min, box_size, sitk.sitkNearestNeighbor, 0)
    act = resample(pet, sp4, box_min, box_size, sitk.sitkLinear, 0, True)
    act_a = sitk.GetArrayFromImage(act)
    act_a[sitk.GetArrayFromImage(body4) == 0] = 0
    act_a[act_a < 0] = 0
    act2 = sitk.GetImageFromArray(act_a.astype(np.float32))
    act2.CopyInformation(act)
    sitk.WriteImage(act2, str(out / "activity_4mm.mhd"))

    # VOIs: organs, then the lesions on top
    voi_a = np.zeros(lab_a.shape, dtype=np.uint8)
    for k, (_, ids) in VOIS.items():
        voi_a[np.isin(lab_a, ids)] = k
    les_a = sitk.GetArrayFromImage(les)
    if les_a.shape == lab_a.shape:
        voi_a[les_a > 0] = LESIONS_ID
    else:
        les_r = sitk.Resample(les, ct, sitk.Transform(), sitk.sitkNearestNeighbor, 0)
        voi_a[sitk.GetArrayFromImage(les_r) > 0] = LESIONS_ID
    voi = sitk.GetImageFromArray(voi_a)
    voi.CopyInformation(ct)
    voi4 = resample(voi, sp4, box_min, box_size, sitk.sitkNearestNeighbor, 0)
    sitk.WriteImage(voi4, str(out / "voi_4mm.mhd"))
    v4 = sitk.GetArrayFromImage(voi4)
    names = {k: v[0] for k, v in VOIS.items()} | {LESIONS_ID: "lesions"}
    info["voi"] = {
        str(k): {"name": n, "voxels_4mm": int((v4 == k).sum())}
        for k, n in names.items()
    }
    info["activity"] = {
        "file": "activity_4mm.mhd",
        "size": act2.GetSize(),
        "sum_sul": float(act_a.sum()),
    }
    for k, n in names.items():
        m = v4 == k
        frac = act_a[m].sum() / act_a.sum() if m.any() else 0
        info["voi"][str(k)]["activity_fraction"] = float(frac)
        print(f"VOI {k:2d} {n:14s} {m.sum():7d} voxels, activity {100 * frac:5.1f} %")
    with open(out / "data_info.json", "w") as fp:
        json.dump(info, fp, indent=2)


if __name__ == "__main__":
    go()
