#!/usr/bin/env python3
"""
Figure 1 of the PhaseSpaceActor section (user_guide_reference_actors.rst):
which steps are stored with steps_to_store = "entering", "exiting", "first".

Usage: python make_figure_phsp_steps_to_store.py [output.png]
Default output: ../source/figures/phsp_steps_to_store.png
"""

import sys
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Circle

C_ATT = "#cfe3f5"  # attached volume
C_ATT_EDGE = "#2f6ea6"
C_OTHER = "#e4e4e4"  # other volumes
C_DAUGHTER = "#a9cbe9"
C_ENTER = "#1a9850"
C_EXIT = "#d73027"
C_FIRST = "#4d4dff"

MS = 9  # marker size


def box(ax, x0, y0, x1, y1, fc, ec, lw=1.5, label=None, ls="-", z=1, bottom=False):
    ax.add_patch(
        Rectangle((x0, y0), x1 - x0, y1 - y0, fc=fc, ec=ec, lw=lw, ls=ls, zorder=z)
    )
    if label:
        y, va = (y0 + 0.1, "bottom") if bottom else (y1 - 0.1, "top")
        ax.text(
            x0 + 0.1, y, label, ha="left", va=va, fontsize=7.5, color=ec, zorder=z + 0.5
        )


def track(ax, pts, interactions=(), arrow=True):
    pts = np.array(pts, dtype=float)
    ax.plot(pts[:, 0], pts[:, 1], "-", color="k", lw=1.2, zorder=5)
    if arrow:
        a, b = pts[-2], pts[-1]
        ax.annotate(
            "",
            xy=b,
            xytext=a + 0.6 * (b - a),
            arrowprops=dict(arrowstyle="-|>", color="k", lw=1.2),
            zorder=5,
        )
    for p in interactions:
        ax.plot(*p, "o", ms=4, mfc="white", mec="k", zorder=6)


def entering(ax, p):
    ax.plot(*p, "^", ms=MS, color=C_ENTER, mec="k", mew=0.6, zorder=8)


def exiting(ax, p):
    ax.plot(*p, "s", ms=MS - 1, color=C_EXIT, mec="k", mew=0.6, zorder=8)


def first(ax, p):
    ax.plot(*p, "o", ms=MS + 7, mfc="none", mec=C_FIRST, mew=1.8, zorder=7)


def boundary_point(ax, p):
    # a step point on an internal boundary: nothing stored
    ax.plot(*p, "o", ms=3, color="k", zorder=6)


def setup(ax, title):
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(title, fontsize=10, loc="left")
    # the world (or the surroundings)
    ax.add_patch(Rectangle((0, 0), 10, 6, fc="white", ec="#999999", lw=0.8, zorder=0))


def seg_crossings(a, b, xs=(), ys=()):
    """Points where segment a-b crosses the lines x in xs, y in ys."""
    a, b = np.array(a, float), np.array(b, float)
    out = []
    for x in xs:
        t = (x - a[0]) / (b[0] - a[0])
        if 0 < t < 1:
            out.append(a + t * (b - a))
    for y in ys:
        t = (y - a[1]) / (b[1] - a[1])
        if 0 < t < 1:
            out.append(a + t * (b - a))
    return out


def panel_simple(ax):
    setup(ax, "(a) Volume crossed")
    box(ax, 3, 1.5, 7, 4.5, C_ATT, C_ATT_EDGE, label="attached")
    track(
        ax,
        [(0.5, 2.6), (3, 2.9), (5, 3.2), (7, 2.4), (9.5, 1.6)],
        interactions=[(5, 3.2)],
    )
    entering(ax, (3, 2.9))
    first(ax, (3, 2.9))
    exiting(ax, (7, 2.4))


def panel_reentry(ax):
    setup(ax, "(b) Exit and re-entry")
    box(ax, 3, 1.5, 7, 4.5, C_ATT, C_ATT_EDGE, label="attached")
    p = [
        (0.5, 0.3),
        (3, 2.4),
        (5.5, 4.5),
        (6.6, 5.4),
        (6.2, 4.5),
        (4.87, 1.5),
        (4.6, 0.9),
    ]
    track(ax, p, interactions=[(6.6, 5.4)])
    entering(ax, p[1])
    first(ax, p[1])
    exiting(ax, p[2])
    entering(ax, p[4])
    exiting(ax, p[5])


def panel_image(ax):
    setup(ax, "(c) Image volume (voxels)")
    box(ax, 2, 1, 8, 5, C_ATT, C_ATT_EDGE, label="attached (image)")
    for x in range(3, 8):
        ax.plot([x, x], [1, 5], color=C_ATT_EDGE, lw=0.5, zorder=2)
    for y in range(2, 5):
        ax.plot([2, 8], [y, y], color=C_ATT_EDGE, lw=0.5, zorder=2)
    a, b = (0.5, 1.7), (9.5, 4.3)
    track(ax, [a, b])
    pin, pout = seg_crossings(a, b, xs=(2, 8))
    inner = seg_crossings(a, b, xs=range(3, 8), ys=range(2, 5))
    inner = [p for p in inner if 2 < p[0] < 8]
    for p in inner:
        boundary_point(ax, p)
    entering(ax, pin)
    first(ax, pin)
    exiting(ax, pout)


def panel_daughter(ax):
    setup(ax, "(d) Daughter on the boundary")
    box(ax, 2, 1, 7, 5, C_ATT, C_ATT_EDGE)
    ax.text(
        3.0,
        1.1,
        "attached",
        ha="left",
        va="bottom",
        fontsize=7.5,
        color=C_ATT_EDGE,
        zorder=1.5,
    )
    box(ax, 5, 2, 7, 4, C_DAUGHTER, C_ATT_EDGE, lw=1.0, z=2)
    ax.text(
        6,
        4.05,
        "daughter",
        ha="center",
        va="bottom",
        fontsize=7.5,
        color=C_ATT_EDGE,
        zorder=3,
    )
    # track 1: leaves through the daughter
    t1 = [(0.5, 3.6), (2, 3.6), (5, 3.6), (7, 3.6), (9.5, 3.6)]
    track(ax, t1)
    entering(ax, t1[1])
    first(ax, t1[1])
    boundary_point(ax, t1[2])
    exiting(ax, t1[3])
    # track 2: daughter -> mother, then leaves the mother
    t2 = [(0.5, 1.07), (2, 1.5), (5, 2.37), (5.8, 2.6), (5, 3.2), (2.6, 5), (2.2, 5.3)]
    track(ax, t2, interactions=[(5.8, 2.6)])
    entering(ax, t2[1])
    first(ax, t2[1])
    boundary_point(ax, t2[2])
    boundary_point(ax, t2[4])
    exiting(ax, t2[5])


def panel_neighbour(ax):
    setup(ax, "(e) Into a neighbouring volume")
    box(ax, 1.5, 1.5, 5, 4.5, C_ATT, C_ATT_EDGE, label="attached")
    box(ax, 5, 1.5, 8.5, 4.5, C_OTHER, "#777777", label="other volume")
    p = [(0.3, 2.7), (1.5, 2.8), (5, 3.1), (8.5, 3.4), (9.7, 3.5)]
    track(ax, p)
    entering(ax, p[1])
    first(ax, p[1])
    exiting(ax, p[2])


def panel_inside(ax):
    setup(ax, "(f) Particle created inside")
    box(ax, 3, 1.5, 7, 4.5, C_ATT, C_ATT_EDGE, label="attached")
    p = [(4.5, 3.2), (7, 4.1), (9.3, 4.93)]
    track(ax, p)
    ax.plot(*p[0], "*", ms=12, color="#ffd400", mec="k", mew=0.6, zorder=7)
    first(ax, p[0])
    exiting(ax, p[1])
    ax.text(
        4.5,
        2.75,
        "created (source,\nsecondary)",
        ha="center",
        va="top",
        fontsize=7,
        zorder=7,
    )


def panel_world(ax):
    ax.set_xlim(-0.2, 10.4)
    ax.set_ylim(0, 6)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("(g) Attached to the world", fontsize=10, loc="left")
    box(ax, 0, 0, 10, 6, C_ATT, C_ATT_EDGE, label="attached (world)")
    box(ax, 3.5, 2, 6.5, 4, C_OTHER, "#777777", label="volume", z=2)
    a, b = (1.5, 1.2), (10, 5.0)
    p_in, p_out = seg_crossings(a, b, xs=(3.5, 6.5))
    track(ax, [a, p_in, p_out, b, (10.6, 5.27)])
    ax.plot(*a, "*", ms=12, color="#ffd400", mec="k", mew=0.6, zorder=7)
    first(ax, a)
    boundary_point(ax, p_in)
    boundary_point(ax, p_out)
    exiting(ax, b)


def panel_legend(ax):
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6)
    ax.set_aspect("equal")
    ax.axis("off")
    rows = [
        (lambda p: entering(ax, p), "entering (PrePosition)"),
        (lambda p: exiting(ax, p), "exiting (PostPosition)"),
        (lambda p: first(ax, p), "first (first step of the track\nin the volume)"),
        (lambda p: boundary_point(ax, p), "boundary inside: not stored"),
        (lambda p: ax.plot(*p, "o", ms=4, mfc="white", mec="k"), "interaction"),
    ]
    y = 5.6
    for draw, label in rows:
        draw((0.8, y))
        ax.text(1.6, y, label, va="center", fontsize=8.5)
        y -= 0.8


def main():
    default = Path(__file__).parent / ".." / "source" / "figures"
    out = sys.argv[1] if len(sys.argv) > 1 else default / "phsp_steps_to_store.png"
    fig, axes = plt.subplots(2, 4, figsize=(13, 5.0))
    panels = [
        panel_simple,
        panel_reentry,
        panel_image,
        panel_daughter,
        panel_neighbour,
        panel_inside,
        panel_world,
        panel_legend,
    ]
    for ax, f in zip(axes.flat, panels):
        f(ax)
    fig.tight_layout(h_pad=0.5)
    fig.savefig(out, dpi=150)
    print(Path(out).resolve())


if __name__ == "__main__":
    main()
