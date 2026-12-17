"""Build plans for slotted covers (geometry/cover.py): a dimensioned drawing (plate from the front, section through
the axis, the opening layout) and a 1:1 template of the plate, tiled over as many sheets as it needs (to mark out
and cut the openings). The STL goes next to the PDF (plans._write_csvs). Matplotlib only (Qt-free)."""
from __future__ import annotations

import math

import numpy as np

from .horn_plans import MARGIN, _page
from .plans import BRAND, DIM, INK, LINE, WOOD, WOOD_EDGE, dim_h, dim_v, fmt_len


def _openings(cover):
    """Opening contours in plate coordinates (x right, y up as mounted), with their orientation (+1 hole outline,
    -1 island inside a hole)."""
    t = math.radians(cover.rotation)
    R = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
    out = []
    for poly in cover.openings_2d(144).to_polygons():
        P = np.asarray(poly, float) @ R.T
        a2 = float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1]))
        out.append((P, 1 if a2 > 0 else -1))
    return out


def _front(ax, cover, lw=0.9):
    """The plate from the front: the disc, the openings cut out, the chamber's edge dashed."""
    from matplotlib.patches import Circle, Polygon
    ax.add_patch(Circle((0, 0), cover.outer_radius, fc=WOOD, ec=WOOD_EDGE, lw=lw, zorder=2))
    for P, sgn in _openings(cover):
        ax.add_patch(Polygon(P, closed=True, fc="white" if sgn > 0 else WOOD, ec=LINE, lw=lw * 0.8,
                             zorder=3 if sgn > 0 else 4))
    ax.add_patch(Circle((0, 0), cover.chamber_radius, fc="none", ec=DIM, lw=0.6, ls="--", zorder=5))
    ax.plot([-0.004, 0.004], [0, 0], color=BRAND, lw=0.6, zorder=6)
    ax.plot([0, 0], [-0.004, 0.004], color=BRAND, lw=0.6, zorder=6)


def section_cut(cover) -> list:
    """Closed (x, z) polygons of the cover cut through the axis along the drawing's horizontal (x across the
    plate as drawn, z from the baffle): the real cut, slots where the line crosses them."""
    d, tp, Rc, Ro = cover.chamber_depth, cover.plate, cover.chamber_radius, cover.outer_radius
    out = [np.array([(sg * Rc, 0.0), (sg * Ro, 0.0), (sg * Ro, d + tp), (sg * Rc, d + tp)]) for sg in (1, -1)]
    t = math.radians(cover.rotation)
    x = np.linspace(-Rc, Rc, 4001)
    solid = ~cover.openings_mask(x * math.cos(t), -x * math.sin(t))
    edges = np.flatnonzero(np.diff(np.r_[0, solid.astype(int), 0]))
    for a, b in zip(edges[::2], edges[1::2]):
        x0, x1 = x[a], x[min(b, len(x)) - 1]
        if x1 - x0 > 1e-5:
            out.append(np.array([(x0, d), (x1, d), (x1, d + tp), (x0, d + tp)]))
    return out


def drawing_page(pdf, size, project, cover, name, units, page_no):
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon
    from ..geometry.cover import PATTERN_NAMES
    fig = _page(pdf, size, f"Slotted cover: {name}", f"{PATTERN_NAMES[cover.pattern]}: the plate from the front "
                "(as mounted) and a section through the axis (baffle at the bottom)", page_no, project)
    Ro, Rc, d, tp = cover.outer_radius, cover.chamber_radius, cover.chamber_depth, cover.plate
    pad = 0.18 * Ro
    ax = fig.add_axes([0.03, 0.12, 0.40, 0.70])
    ax.set_aspect("equal"); ax.axis("off")
    _front(ax, cover)
    dim_h(ax, -Ro, Ro, -Ro, -Ro - 0.5 * pad, f"outside Ø {fmt_len(2 * Ro, units)}")
    dim_h(ax, -Rc, Rc, Ro * 0.0, Ro + 0.5 * pad, f"chamber Ø {fmt_len(2 * Rc, units)} (dashed, behind the plate)")
    ax.set_xlim(-Ro - pad, Ro + pad); ax.set_ylim(-Ro - 1.2 * pad, Ro + 1.2 * pad)

    # the section: a flat part, so its height is drawn 4x (labelled) to show the chamber and the plate
    k = 4.0
    ax2 = fig.add_axes([0.46, 0.56, 0.50, 0.24])
    ax2.axis("off")
    for P in section_cut(cover):
        ax2.add_patch(Polygon(np.c_[P[:, 0], k * P[:, 1]], closed=True, fc=WOOD, ec=WOOD_EDGE, lw=0.8,
                              hatch="////", zorder=2))
    top = k * (d + tp)
    ax2.plot([-1.1 * Ro, 1.1 * Ro], [0, 0], color=LINE, lw=1.2)
    ax2.plot([0, 0], [-0.05 * Ro, top + 0.08 * Ro], color=BRAND, lw=0.6, ls="-.")
    ax2.text(1.13 * Ro, 0.5 * k * d, f"chamber {fmt_len(d, units)}", fontsize=7, color=INK, va="center")
    ax2.text(1.13 * Ro, k * (d + 0.5 * tp), f"plate {fmt_len(tp, units)}", fontsize=7, color=INK, va="center")
    ax2.text(-1.1 * Ro, -0.04 * Ro, "baffle", fontsize=6.5, color=DIM, va="top")
    ax2.text(0, top + 0.12 * Ro, "SECTION THROUGH THE AXIS (heights drawn 4×)", fontsize=7.5, color=BRAND,
             ha="center", fontweight="bold")
    ax2.set_xlim(-1.15 * Ro, 1.6 * Ro); ax2.set_ylim(-0.12 * Ro, top + 0.25 * Ro)
    ax2.set_aspect("equal")

    w = cover.slot_width
    rows = [("Pattern", PATTERN_NAMES[cover.pattern]),
            ("Plate", f"Ø {fmt_len(2 * Ro, units)}, {fmt_len(tp, units)} thick"),
            ("Spacer ring", f"Ø {fmt_len(2 * Ro, units)} outside, Ø {fmt_len(2 * Rc, units)} inside, "
                            f"{fmt_len(d, units)} thick")]
    if cover.pattern == "center":
        rows.append(("Hole", f"Ø {fmt_len(2 * cover.open_radius, units)}, centered"))
    elif cover.pattern == "parallel":
        xs = ", ".join(("0" if x < 1e-9 else "±" + fmt_len(x, units))
                       for x in cover.slot_centres() if x > -1e-9)
        rows += [("Slots", f"{cover.count} × {fmt_len(w, units)} wide, inside Ø {fmt_len(2 * cover.open_radius, units)}"),
                 ("Slot centers from the middle", xs)]
    elif cover.pattern == "annular":
        rs = ", ".join(fmt_len(2 * r, units) for r in cover.ring_radii())
        rows += [("Ring slots", f"{cover.count} × {fmt_len(w, units)} wide"), ("Ring center diameters", rs),
                 ("Bridges", f"{cover.bridges} × {fmt_len(w, units)} wide" if cover.bridges else "none (glue the rings "
                  "to a mesh or grille)")]
    else:
        rows += [("Radial slots", f"{cover.count} × {fmt_len(w, units)} wide, every {360 / cover.count:.1f}°"),
                 ("From / to diameter", f"{fmt_len(2 * cover.inner_radius, units)} / "
                                        f"{fmt_len(2 * cover.open_radius, units)}")]
    if cover.rotation and cover.pattern != "center":
        rows.append(("Turned", f"{cover.rotation:.0f}° (as drawn)"))
    f = cover.resonance()
    rows += [("Open area", f"{cover.open_area() * 1e4:.1f} cm²"),
             ("Resonance (about)", f"{f / 1000:.1f} kHz" if f >= 1000 else f"{f:.0f} Hz")]
    y = 0.50
    for k, v in rows:
        fig.text(0.46, y, k, fontsize=8, color=DIM)
        fig.text(0.66, y, v, fontsize=8, color=INK, wrap=True)
        y -= 0.028
    fig.text(0.46, y - 0.01, "Mount the ring on the baffle centered on the driver, then the plate on the ring; seal "
             "both joints\n(a leak bypasses the openings). The template on the next sheet(s) marks the openings at "
             "1:1.\nThe STL saved next to this PDF is the ring and plate in one piece (mm, baffle side at z = 0).",
             fontsize=7.5, color=DIM, va="top")
    pdf.savefig(fig)
    plt.close(fig)
    return page_no + 1


def template_pages(pdf, size, project, cover, name, units, page_no):
    """The plate at 1:1, tiled. Returns the next page number."""
    import matplotlib.pyplot as plt
    W, H = size[0] * 0.0254, size[1] * 0.0254
    wx0, wx1 = MARGIN + 0.005, W - MARGIN - 0.005
    wy0, wy1 = 0.04, H - 0.03
    ww, wh = wx1 - wx0, wy1 - wy0
    Ro = cover.outer_radius
    lo = np.array([-Ro - 0.01, -Ro - 0.04])
    hi = np.array([Ro + 0.01, Ro + 0.01])
    nx = max(int(math.ceil((hi[0] - lo[0]) / ww - 1e-9)), 1)
    ny = max(int(math.ceil((hi[1] - lo[1]) / wh - 1e-9)), 1)
    lo = lo - 0.5 * (np.array([nx * ww, ny * wh]) - (hi - lo))
    bar = 0.1 if units != "in" else 0.1016
    g = 0.05 if units != "in" else 0.0508
    total, k = nx * ny, 0
    for j in range(ny):
        for i in range(nx):
            k += 1
            fig = plt.figure(figsize=size)
            fig.text(0.04, 0.985, f"SUBCASTE SOUND  ·  SIMCASTE  ·  COVER TEMPLATE 1:1  ·  {name}", color=BRAND,
                     fontsize=7, fontweight="bold", va="top")
            fig.text(0.96, 0.985, f"sheet {k} of {total} (column {i + 1}, row {j + 1})  ·  page {page_no}",
                     color=DIM, fontsize=7, ha="right", va="top")
            fig.text(0.04, 0.03, "Print at 100 % / actual size (no 'fit to page'), then check the bar is exactly "
                     f"{'4 inches' if units == 'in' else '100 mm'} long. The plate seen from the front, as mounted "
                     "(white: cut out).", color=DIM, fontsize=7, va="bottom")
            fig.text(0.04, 0.012, "The pink cross is the driver's axis. Trim each sheet on its frame and butt the "
                     "frames together: the labeled crosses check the alignment.", color=DIM, fontsize=7,
                     va="bottom")
            ax = fig.add_axes((wx0 / W, wy0 / H, ww / W, wh / H))
            x0, y0 = lo[0] + i * ww, lo[1] + j * wh
            ax.set_xlim(x0, x0 + ww); ax.set_ylim(y0, y0 + wh)
            ax.set_aspect("auto")
            ax.set_xticks([]); ax.set_yticks([])
            for sp in ax.spines.values():
                sp.set_color(DIM); sp.set_linewidth(0.4); sp.set_linestyle((0, (4, 3)))
            _front(ax, cover, lw=0.6)
            if total > 1:
                for x in np.arange(math.ceil(x0 / g) * g, x0 + ww, g):
                    for y in np.arange(math.ceil(y0 / g) * g, y0 + wh, g):
                        ax.plot([x - 0.003, x + 0.003], [y, y], color=DIM, lw=0.4, zorder=7)
                        ax.plot([x, x], [y - 0.003, y + 0.003], color=DIM, lw=0.4, zorder=7)
                        lab = (f"{x / 0.0254:.0f}, {y / 0.0254:.0f}" if units == "in"
                               else f"{x * 1000:.0f}, {y * 1000:.0f}")
                        ax.text(x + 0.0015, y + 0.0015, lab, fontsize=5, color=DIM, zorder=8, clip_on=True)
            if i == 0 and j == 0:
                yb, xb = y0 + 0.015, x0 + 0.02
                ax.plot([xb, xb + bar], [yb, yb], color=INK, lw=1.4)
                for xv in (xb, xb + bar):
                    ax.plot([xv, xv], [yb - 0.003, yb + 0.003], color=INK, lw=1.0)
                ax.text(xb + bar / 2, yb + 0.004, "4 in" if units == "in" else "100 mm", ha="center",
                        va="bottom", fontsize=7, color=INK)
            pdf.savefig(fig)
            plt.close(fig)
            page_no += 1
    return page_no


def cover_pages(pdf, size, project, cover, name, units, page_no) -> int:
    page_no = drawing_page(pdf, size, project, cover, name, units, page_no)
    return template_pages(pdf, size, project, cover, name, units, page_no)
