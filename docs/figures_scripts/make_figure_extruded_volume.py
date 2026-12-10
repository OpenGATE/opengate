#!/usr/bin/env python3
"""
Figure 1 of the volumes section (user_guide_reference_volumes.rst):
ExtrudedVolume (G4ExtrudedSolid). (a) a polygon extruded along z (2
sections, the defaults: a right prism); (b) 3 sections with offsets and
scales; (c) use: the convex envelope of a CT (2D convex hull of its non-air
voxels, extruded along z), compared to the bounding box of the image.

Usage: python make_figure_extruded_volume.py [output.png]
Default output: ../source/figures/extruded_volume.png
"""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from scipy.spatial import ConvexHull

C_FACE = "#cfe3f5"
C_EDGE = "#2f6ea6"
C_POLY = "#d95f02"

# polygon (x, y) in cm, in order
POLYGON = np.array([[-4, -3], [-5, 1], [-2, 4], [3, 3.5], [5, 0], [3, -3.5]])


def sections(polygon, z, offsets, scales):
    """3D vertices of the polygon at each z section"""
    return [
        np.c_[polygon * s + np.array(o), np.full(len(polygon), zz)]
        for zz, o, s in zip(z, offsets, scales)
    ]


def draw_extruded(ax, polygon, z, offsets, scales, title):
    """The extruded polygon, with the polygon of each section in orange"""
    secs = sections(polygon, z, offsets, scales)
    faces = []
    n = len(polygon)
    for a, b in zip(secs[:-1], secs[1:]):
        for i in range(n):
            j = (i + 1) % n
            faces.append([a[i], a[j], b[j], b[i]])
    faces += [secs[0], secs[-1]]
    ax.add_collection3d(
        Poly3DCollection(faces, facecolor=C_FACE, edgecolor="none", alpha=0.5)
    )
    # edges along z (blue), and the polygon at each section (orange)
    for a, b in zip(secs[:-1], secs[1:]):
        for i in range(n):
            ax.plot(*np.c_[a[i], b[i]], color=C_EDGE, lw=0.8)
    for sec in secs:
        ax.plot(*np.r_[sec, sec[:1]].T, color=C_POLY, lw=2)
    ax.set_xlim(-6, 6)
    ax.set_ylim(-6, 6)
    ax.set_zlim(min(z) - 0.5, max(z) + 0.5)
    ax.set_xlabel("x (cm)", fontsize=8, labelpad=-4)
    ax.set_ylabel("y (cm)", fontsize=8, labelpad=-4)
    ax.set_zlabel("z (cm)", fontsize=8, labelpad=-4)
    ax.tick_params(labelsize=7, pad=-2)
    ax.view_init(elev=22, azim=-60)
    ax.set_box_aspect((1, 1, (max(z) - min(z)) / 12 + 0.1))
    ax.set_title(title, fontsize=10)


def ct_mask(spacing=4.0):
    """A synthetic CT slice (mm): body (ellipse) and couch (slab)"""
    x = np.arange(-250, 250, spacing) + spacing / 2
    X, Y = np.meshgrid(x, x)
    body = (X / 165) ** 2 + ((Y - 10) / 115) ** 2 <= 1
    couch = (np.abs(X) <= 210) & (Y >= -140) & (Y <= -120)
    return x, X, Y, body | couch


def draw_ct(ax):
    x, X, Y, mask = ct_mask()
    s = x[1] - x[0]
    ax.imshow(
        mask,
        origin="lower",
        extent=(x[0] - s / 2, x[-1] + s / 2, x[0] - s / 2, x[-1] + s / 2),
        cmap="Greys",
        vmin=0,
        vmax=2.2,
        interpolation="nearest",
    )
    # bounding box of the image
    h = 250
    ax.plot([-h, h, h, -h, -h], [-h, -h, h, h, -h], "--", color="0.35", lw=1.2)
    # 2D convex hull of the non-air voxels (their corners), projected along z
    px, py = X[mask], Y[mask]
    corners = np.concatenate(
        [np.c_[px + dx, py + dy] for dx in (-s / 2, s / 2) for dy in (-s / 2, s / 2)]
    )
    hull = corners[ConvexHull(corners).vertices]
    ax.fill(*hull.T, facecolor=C_FACE, edgecolor=C_EDGE, lw=1.6, alpha=0.45)
    ax.plot(*hull.T, "o", color=C_POLY, ms=3)
    box_area = (2 * h) ** 2
    hull_area = ConvexHull(hull).volume
    ax.text(
        0,
        205,
        f"envelope: {len(hull)} vertices, {100 * hull_area / box_area:.0f} % of the box area",
        ha="center",
        fontsize=8,
    )
    ax.text(-h + 8, -h + 12, "bounding box of the image", fontsize=8, color="0.3")
    ax.set_xlim(-h - 15, h + 15)
    ax.set_ylim(-h - 15, h + 15)
    ax.set_aspect("equal")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_title("(c) convex envelope of a CT (top view)", fontsize=10)


def main(dest):
    fig = plt.figure(figsize=(16, 5.4))
    ax = fig.add_subplot(1, 3, 1, projection="3d")
    n = 2
    draw_extruded(
        ax,
        POLYGON,
        [-3, 3],
        [[0, 0]] * n,
        [1] * n,
        "(a) 2 sections (z = -3, 3 cm), the defaults:\na right prism",
    )
    ax = fig.add_subplot(1, 3, 2, projection="3d")
    draw_extruded(
        ax,
        POLYGON,
        [-3, 0, 3],
        [[0, 0], [1, 0], [0, 1]],
        [1, 0.6, 0.9],
        "(b) 3 sections: z = -3, 0, 3 cm\noffsets (0, 0), (1, 0), (0, 1) cm, scales 1, 0.6, 0.9",
    )
    ax = fig.add_subplot(1, 3, 3)
    draw_ct(ax)
    fig.subplots_adjust(left=0.02, right=0.98, bottom=0.1, top=0.9, wspace=0.2)
    fig.savefig(dest, dpi=110)
    print(dest)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        out = Path(sys.argv[1])
    else:
        out = (
            Path(__file__).parent / ".." / "source" / "figures" / "extruded_volume.png"
        )
    main(out)
