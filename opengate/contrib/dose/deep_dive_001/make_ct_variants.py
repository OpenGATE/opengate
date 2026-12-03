#!/usr/bin/env python3
"""
Deep dive 001 (regular navigation), step 2: other ways to resample the CT
to 2.5 and 5 mm, from DATA/ct_native.mhd (masked, same box as the other grids):
- block mean ("mean"): each coarse voxel is the mean HU of the native voxels
  whose centers are inside it (no other smoothing);
- nearest neighbour ("nn"): the native voxel at the coarse voxel center.
prepare_data.py (s25, s5): Gaussian pre-filter + linear interpolation.
"""

import numpy as np
import SimpleITK as sitk
from dd001_config import DATA


def block_mean(native, ref):
    a = sitk.GetArrayFromImage(native).astype(np.float64)  # z, y, x
    o, s = np.array(native.GetOrigin()), np.array(native.GetSpacing())
    ro, rs = np.array(ref.GetOrigin()), np.array(ref.GetSpacing())
    rsize = ref.GetSize()
    idx = []
    # per axis: index of the coarse voxel that contains each native center
    for k, n in zip((2, 1, 0), a.shape):  # numpy axis order z, y, x -> itk k
        centers = o[k] + np.arange(n) * s[k]
        i = np.floor((centers - (ro[k] - rs[k] / 2)) / rs[k]).astype(np.int64)
        idx.append(i)
    iz, iy, ix = idx
    nx, ny, nz = rsize
    valid_z = (iz >= 0) & (iz < nz)
    valid_y = (iy >= 0) & (iy < ny)
    valid_x = (ix >= 0) & (ix < nx)
    flat = iz[:, None, None] * (ny * nx) + iy[None, :, None] * nx + ix[None, None, :]
    valid = valid_z[:, None, None] & valid_y[None, :, None] & valid_x[None, None, :]
    f = flat[valid]
    v = a[valid]
    total = np.bincount(f, weights=v, minlength=nx * ny * nz)
    count = np.bincount(f, minlength=nx * ny * nz)
    assert count.min() > 0, "a coarse voxel without native voxel"
    out = (total / count).reshape(nz, ny, nx)
    img = sitk.GetImageFromArray(np.round(out).astype(np.int16))
    img.CopyInformation(ref)
    return img


def go():
    data = DATA
    native = sitk.ReadImage(str(data / "ct_native.mhd"))
    for g in ("s25", "s5"):
        ref = sitk.ReadImage(str(data / f"ct_{g}.mhd"))
        m = block_mean(native, ref)
        sitk.WriteImage(m, str(data / f"ct_{g}mean.mhd"))
        nn = sitk.Resample(
            native, ref, sitk.Transform(), sitk.sitkNearestNeighbor, -1000
        )
        sitk.WriteImage(nn, str(data / f"ct_{g}nn.mhd"))
        for name, im in (("gauss+linear", ref), ("mean", m), ("nn", nn)):
            x = sitk.GetArrayFromImage(im)
            body = x != -1000
            print(
                f"{g} {name:13s} size {im.GetSize()} body voxels {body.sum()} "
                f"mean HU in body {x[body].mean():.1f} std {x[body].std():.1f}"
            )


if __name__ == "__main__":
    go()
