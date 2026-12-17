"""Build plans (PDF) for a wizard enclosure: cover + cut list, a dimensioned assembled drawing, the internal layout,
a dimensioned exploded view, and one dimensioned drawing per unique panel. Rendered with matplotlib (Qt-free).

    from speakersim.post.plans import write_plans
    write_plans(doc, "my speaker plans.pdf", units="in")

Driver cut-outs and round-port holes are drawn; driver screw holes and a wiring hole are deliberately left out
(the simulation has no wiring hole, and both are easy to add when building).
"""
from __future__ import annotations

from datetime import datetime
from fractions import Fraction

import numpy as np

from .report import BRAND, DIM, INK

WOOD = "#e9dcc6"
WOOD_EDGE = "#8a7a5e"
CUT = "#ffffff"
LINE = "#2a2a2e"


# ------------------------------------------------------------------ units
def fmt_len(m: float, units: str) -> str:
    """Workshop format: inches to the nearest 1/16 (as a fraction), mm to 0.5 mm, cm to 0.1 cm."""
    if units == "in":
        x = m / 0.0254
        sixteenths = int(round(x * 16))
        whole, rest = divmod(sixteenths, 16)
        if rest == 0:
            return f'{whole}"'
        fr = Fraction(rest, 16)
        return f'{whole} {fr.numerator}/{fr.denominator}"' if whole else f'{fr.numerator}/{fr.denominator}"'
    if units == "cm":
        return f"{m * 100:.1f} cm"
    v = round(m * 2000) / 2
    return f"{v:.0f} mm" if v == int(v) else f"{v:.1f} mm"


def both(m: float, units: str) -> str:
    if units == "in":
        return f"{fmt_len(m, 'in')} ({m * 1000:.0f} mm)"
    return fmt_len(m, units)


# ------------------------------------------------------------------ page + drawing helpers
def _page(pdf_pages, size, title, subtitle, page_no, project):
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=size)
    fig.text(0.04, 0.955, "SUBCASTE SOUND  ·  SIMCASTE  ·  BUILD PLANS", color=BRAND, fontsize=8, fontweight="bold")
    fig.text(0.04, 0.915, title, color=INK, fontsize=17, fontweight="bold")
    if subtitle:
        fig.text(0.04, 0.885, subtitle, color=DIM, fontsize=9)
    fig.text(0.96, 0.955, project, color=DIM, fontsize=8, ha="right")
    fig.text(0.96, 0.025, f"page {page_no}", color=DIM, fontsize=7.5, ha="right")
    fig.text(0.04, 0.025, "All dimensions are finished sizes. Check every driver cut-out against the real driver "
             "before cutting.", color=DIM, fontsize=7.5)
    return fig


def _draw_ax(fig, rect):
    ax = fig.add_axes(rect)
    ax.set_aspect("equal")
    ax.axis("off")
    return ax


def dim_h(ax, x0, x1, y_obj, y_dim, text, fs=7.5):
    """Horizontal dimension from x0 to x1, drawn at height y_dim, with extension lines from y_obj."""
    ax.plot([x0, x0], [y_obj, y_dim], color=DIM, lw=0.5)
    ax.plot([x1, x1], [y_obj, y_dim], color=DIM, lw=0.5)
    ax.annotate("", (x0, y_dim), (x1, y_dim), arrowprops=dict(arrowstyle="<|-|>", color=LINE, lw=0.7,
                                                               shrinkA=0, shrinkB=0, mutation_scale=7))
    va = "bottom" if y_dim >= y_obj else "top"
    ax.text((x0 + x1) / 2, y_dim + (0.004 if va == "bottom" else -0.004), text, ha="center", va=va, fontsize=fs,
            color=INK, bbox=dict(fc="white", ec="none", pad=0.4))


def dim_v(ax, y0, y1, x_obj, x_dim, text, fs=7.5):
    ax.plot([x_obj, x_dim], [y0, y0], color=DIM, lw=0.5)
    ax.plot([x_obj, x_dim], [y1, y1], color=DIM, lw=0.5)
    ax.annotate("", (x_dim, y0), (x_dim, y1), arrowprops=dict(arrowstyle="<|-|>", color=LINE, lw=0.7,
                                                               shrinkA=0, shrinkB=0, mutation_scale=7))
    ha = "right" if x_dim <= x_obj else "left"
    ax.text(x_dim + (-0.004 if ha == "right" else 0.004), (y0 + y1) / 2, text, ha=ha, va="center", fontsize=fs,
            color=INK, rotation=90, rotation_mode="anchor" if False else "default",
            bbox=dict(fc="white", ec="none", pad=0.4))


def _rect(ax, x0, y0, x1, y1, fc=WOOD, ec=WOOD_EDGE, lw=0.9, hatch=None, z=2, ls="-"):
    from matplotlib.patches import Rectangle
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc=fc, ec=ec, lw=lw, hatch=hatch, zorder=z, ls=ls))


def _hole(ax, u, v, d, z=4):
    from matplotlib.patches import Circle
    ax.add_patch(Circle((u, v), d / 2, fc=CUT, ec=LINE, lw=0.9, zorder=z))
    r = d / 2 * 1.12
    ax.plot([u - r, u + r], [v, v], color=BRAND, lw=0.5, ls="-.", zorder=z + 1)
    ax.plot([u, u], [v - r, v + r], color=BRAND, lw=0.5, ls="-.", zorder=z + 1)


# ------------------------------------------------------------------ 3D
def _cuboid_faces(lo, hi):
    """Six faces of an axis-aligned box in plot coordinates (X = x, Y = depth, Z = height)."""
    x0, y0, z0 = lo[0], lo[2], lo[1]
    x1, y1, z1 = hi[0], hi[2], hi[1]
    P = lambda x, y, z: (x, y, z)  # noqa: E731
    return [
        [P(x0, y0, z0), P(x1, y0, z0), P(x1, y1, z0), P(x0, y1, z0)],
        [P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1)],
        [P(x0, y0, z0), P(x1, y0, z0), P(x1, y0, z1), P(x0, y0, z1)],
        [P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1)],
        [P(x0, y0, z0), P(x0, y1, z0), P(x0, y1, z1), P(x0, y0, z1)],
        [P(x1, y0, z0), P(x1, y1, z0), P(x1, y1, z1), P(x1, y0, z1)],
    ]


def _hole_poly3d(b, h, offset):
    """A driver/port hole as a circle polygon on the board's outward face (plot coordinates)."""
    ua, va, fu, fv = b.axes
    th = np.linspace(0, 2 * np.pi, 48)
    pts = []
    for a in th:
        u = h.u + h.d / 2 * np.cos(a)
        v = h.v + h.d / 2 * np.sin(a)
        p = np.zeros(3)
        p[ua] = (b.hi[ua] - u) if fu else (b.lo[ua] + u)
        p[va] = (b.hi[va] - v) if fv else (b.lo[va] + v)
        p[b.taxis] = b.hi[b.taxis] + 0.004   # stand off the face so the 3D depth sort draws it on top
        p = p + offset
        pts.append((p[0], p[2], p[1]))
    return pts


CAM = np.array([0.62, 0.42, 0.86])    # direction towards the viewer: front-right, a little above
CAM = CAM / np.linalg.norm(CAM)
_RIGHT = np.cross([0.0, 1.0, 0.0], CAM); _RIGHT /= np.linalg.norm(_RIGHT)
_UP = np.cross(CAM, _RIGHT)


def _proj(p):
    p = np.asarray(p, float)
    return float(p @ _RIGHT), float(p @ _UP)


def _draw_3d(ax, cl, explode=0.0, labels=False, units="mm"):
    """Isometric-style view drawn in 2D: each board's camera-facing faces, painted far to near (boards are
    separate boxes, so ordering by their centers is reliable), holes on the visible faces."""
    from matplotlib.patches import Polygon
    W, H, D = cl.outer
    centre = np.array([W / 2, H / 2, D / 2])
    items = []
    for b in cl.boards:
        off = np.zeros(3)
        if explode and b.role not in ("internal", "chamber"):
            c = (b.lo + b.hi) / 2
            sgn = np.sign(c[b.taxis] - centre[b.taxis]) or 1
            off[b.taxis] = sgn * explode * cl.outer[b.taxis] * 0.55
        items.append((b, b.lo + off, b.hi + off, off))
    def order(it):
        b_, lo_, hi_, _ = it
        c = (lo_ + hi_) / 2
        if b_.role in ("internal", "chamber"):
            layer = 1
        else:   # outer walls facing away from the viewer go behind everything, those facing it in front
            outward = np.sign(c[b_.taxis] - centre[b_.taxis]) * CAM[b_.taxis]
            layer = 2 if outward > 0 else 0
        return layer, float(c @ CAM)
    items.sort(key=order)
    xs, ys = [], []
    for b, lo, hi, off in items:
        fc = WOOD if b.role not in ("internal", "chamber") else "#d8c7a6"
        for axis in range(3):
            for side in (0, 1):
                n = np.zeros(3); n[axis] = 1 if side else -1
                if n @ CAM <= 0:
                    continue
                q = [lo.copy(), lo.copy(), lo.copy(), lo.copy()]
                o = [i for i in range(3) if i != axis]
                val = hi[axis] if side else lo[axis]
                corners = [(lo[o[0]], lo[o[1]]), (hi[o[0]], lo[o[1]]), (hi[o[0]], hi[o[1]]), (lo[o[0]], hi[o[1]])]
                for k, (u, v) in enumerate(corners):
                    q[k][axis] = val; q[k][o[0]] = u; q[k][o[1]] = v
                pts = [_proj(x) for x in q]
                shade = {0: 0.93, 1: 1.0, 2: 0.97}[axis]
                col = np.clip(np.array(matplotlib_rgb(fc)) * shade, 0, 1)
                ax.add_patch(Polygon(pts, closed=True, fc=col, ec=WOOD_EDGE, lw=0.5))
                xs += [x for x, _ in pts]; ys += [y for _, y in pts]
        for h in b.holes:
            n = np.zeros(3); n[b.taxis] = 1
            if n @ CAM > 0:
                pts3 = _hole_poly3d(b, h, off)          # (X, depth, height) order -> back to (x, y, z)
                ax.add_patch(Polygon([_proj((x, z, y)) for x, y, z in pts3], closed=True, fc="#3a3a40", ec=LINE,
                                     lw=0.5))
        if labels:
            cx, cy = _proj((lo + hi) / 2)
            ax.text(cx, cy, f" {b.letter} ", fontsize=9, fontweight="bold", color="white", zorder=20,
                    bbox=dict(fc=BRAND, ec="none", pad=0.25, boxstyle="round"), ha="center", va="center")
    pad = 0.05 * max(cl.outer)
    ax.set_xlim(min(xs) - pad, max(xs) + pad)
    ax.set_ylim(min(ys) - pad, max(ys) + pad)
    ax.set_aspect("equal")
    ax.axis("off")


def matplotlib_rgb(c):
    from matplotlib.colors import to_rgb
    return to_rgb(c)


def _side_section(ax, cl, letters=True):
    """Cut through the middle (x = W/2), front on the right: walls hatched, internal panels labeled, driver and
    port holes shown as gaps, port tubes drawn."""
    W, H, D = cl.outer
    xm = W / 2
    for b in cl.boards:
        if b.taxis == 0:
            continue
        if b.role == "chamber" and not (b.lo[0] - 1e-9 <= xm <= b.hi[0] + 1e-9):
            continue                                   # a chamber off the middle is not in this cut
        _rect(ax, b.lo[2], b.lo[1], b.hi[2], b.hi[1], fc=WOOD if b.role not in ("internal", "chamber") else "#d8c7a6",
              hatch="////" if b.role not in ("internal", "chamber") else None, lw=0.6)
        ua, va, fu, fv = b.axes
        for h in b.holes:   # holes crossed by the cut appear as gaps in the panel
            if b.taxis == 2:
                x = b.lo[0] + h.u
                if abs(x - xm) < h.d / 2:
                    half = np.sqrt((h.d / 2) ** 2 - (x - xm) ** 2)
                    yc = b.lo[1] + h.v
                    _rect(ax, b.lo[2] - 1e-4, yc - half, b.hi[2] + 1e-4, yc + half, fc="white", ec="none", z=5)
            elif b.taxis == 1:
                zc = (b.hi[2] - h.v) if fv else (b.lo[2] + h.v)
                _rect(ax, zc - h.d / 2, b.lo[1] - 1e-4, zc + h.d / 2, b.hi[1] + 1e-4, fc="white", ec="none", z=5)
        if letters and b.role in ("internal", "chamber"):
            ax.text((b.lo[2] + b.hi[2]) / 2, (b.lo[1] + b.hi[1]) / 2, b.letter, fontsize=7.5, fontweight="bold",
                    color="white", ha="center", va="center", zorder=9,
                    bbox=dict(fc=BRAND, ec="none", pad=0.2, boxstyle="round"))
    for tb in cl.tubes:
        if tb.center is None or tb.axis is None:
            continue
        c, n = np.asarray(tb.center, float), np.asarray(tb.axis, float)
        a = int(np.argmax(np.abs(n)))
        if a == 0:
            continue                                   # through a side: seen end-on, not in this cut
        ri, ro = tb.inner_d / 2, tb.outer_d / 2
        z_in = c[a] - np.sign(n[a]) * tb.length       # the inner end
        lo_a, hi_a = sorted((c[a], z_in))
        if a == 2:                                     # front or back: runs left-right in the drawing
            for y0, y1 in ((c[1] + ri, c[1] + ro), (c[1] - ro, c[1] - ri)):
                _rect(ax, lo_a, y0, hi_a, y1, fc="#9a9aa2", ec=LINE, lw=0.4, z=6)
            ax.text((lo_a + hi_a) / 2, c[1], "port tube", fontsize=6.5, color=DIM, ha="center", va="center",
                    zorder=7)
        else:                                          # top or bottom: runs up-down
            for z0, z1 in ((c[2] + ri, c[2] + ro), (c[2] - ro, c[2] - ri)):
                _rect(ax, z0, lo_a, z1, hi_a, fc="#9a9aa2", ec=LINE, lw=0.4, z=6)


# ------------------------------------------------------------------ pages
def _cover(pdf, size, project, cl, units, kind_title, notes):
    import matplotlib.pyplot as plt
    W, H, D = cl.outer
    fig = _page(pdf, size, "Build plans", f"{kind_title}  ·  outside {fmt_len(W, units)} wide × "
                f"{fmt_len(H, units)} high × {fmt_len(D, units)} deep  ·  {datetime.now():%d %b %Y}", 1, project)
    n_rows = len(cl.groups) + 1
    tab_h = 0.042 * n_rows
    ax = fig.add_axes([0.04, 0.84 - tab_h, 0.92, tab_h]); ax.axis("off")
    ax.set_title("Cut list", loc="left", fontsize=11, color=INK, fontweight="bold")
    rows = []
    for letter, g, qty, name in cl.groups:
        b = g[0]
        u, v = b.size
        L, Wd = max(u, v), min(u, v)
        feats = []
        if b.holes:
            n_drv = sum(h.what == "driver cut-out" for h in b.holes)
            n_port = sum(h.what == "port tube" for h in b.holes)
            if n_drv:
                feats.append(f"{n_drv} driver cut-out" + ("s" if n_drv > 1 else ""))
            if n_port:
                feats.append("port hole")
        if b.cutouts:
            feats.append(f"{len(b.cutouts)} opening" + ("s" if len(b.cutouts) > 1 else ""))
        if b.notes:
            feats.append("shortened for the " + ("slot port" if "slot" in b.notes[0] else "mouth"))
        rows.append([letter, str(qty), name, both(L, units), both(Wd, units), fmt_len(b.thickness, units),
                     ", ".join(feats) or "-"])
    tab = ax.table(cellText=rows, colLabels=["Part", "Qty", "Name", "Length", "Width", "Thickness", "Features"],
                   bbox=[0, 0, 1, 1], cellLoc="left", colLoc="left",
                   colWidths=[0.05, 0.04, 0.25, 0.15, 0.15, 0.08, 0.28])
    tab.auto_set_font_size(False)
    tab.set_fontsize(8)
    for (r, c), cell in tab.get_celld().items():
        cell.set_edgecolor("#d6d6da")
        if r == 0:
            cell.set_text_props(fontweight="bold", color="white")
            cell.set_facecolor(INK)
        elif c == 0:
            cell.set_text_props(fontweight="bold", color=BRAND)
    total = sum(q for _, _, q, _ in cl.groups)
    area = sum(b.size[0] * b.size[1] for b in cl.boards)
    import textwrap
    y = 0.84 - tab_h - 0.045
    fs = 8 if n_rows < 9 else 7.5
    fig.text(0.04, y, f"{total} boards in {len(cl.groups)} different sizes, all {fmt_len(cl.wall, units)} sheet "
             f"material (MDF or plywood). Total board area about {area:.2f} m² ({area * 10.764:.1f} sq ft) "
             "before saw kerf and waste.", fontsize=8.5, color=INK)
    y -= 0.04
    if cl.tubes:
        fig.text(0.04, y, "Port tubes (not cut from sheet):", fontsize=9, fontweight="bold", color=INK)
        for tb in cl.tubes:
            y -= 0.028
            fig.text(0.06, y, f"• {fmt_len(tb.inner_d, units)} inside diameter, {fmt_len(tb.outer_d, units)} outside "
                     f"diameter, {both(tb.length, units)} long, fitted flush with the outside of the "
                     f"{tb.board.lower()}.", fontsize=8.5, color=INK)
        y -= 0.04
    def bullets(items, color=INK):
        nonlocal y
        for n in items:
            txt = textwrap.fill("• " + n, 150, subsequent_indent="   ")
            y -= 0.024 * (txt.count("\n") + 1)
            fig.text(0.06, y, txt, fontsize=fs, color=color, va="bottom")
    if cl.warnings:
        fig.text(0.04, y, "Check before cutting", fontsize=9, fontweight="bold", color=BRAND)
        bullets(cl.warnings)
        y -= 0.04
    fig.text(0.04, y, "Notes", fontsize=9, fontweight="bold", color=INK)
    bullets(notes)
    pdf.savefig(fig)
    plt.close(fig)


def _assembled(pdf, size, project, cl, units, page_no):
    import matplotlib.pyplot as plt
    W, H, D = cl.outer
    t = cl.wall
    fig = _page(pdf, size, "Assembled box", "Front, side and top views with the overall sizes; the driver and port "
                "holes are dimensioned from the outside edges.", page_no, project)
    span = max(W, H, D)
    # front view
    ax = _draw_ax(fig, [0.04, 0.12, 0.30, 0.72])
    ax.set_xlim(-0.22 * span, W + 0.12 * span); ax.set_ylim(-0.2 * span, H + 0.14 * span)
    _rect(ax, 0, 0, W, H)
    front = next(b for b in cl.boards if b.role == "front")
    fu0, fv0 = t, front.lo[1]
    _rect(ax, t, front.lo[1], W - t, front.hi[1], fc=WOOD, ec=WOOD_EDGE, lw=0.5, ls=":")
    if front.lo[1] > t + 1e-4:      # opening below the baffle (slot port / mouth)
        _rect(ax, t, t, W - t, front.lo[1], fc="#3a3a40", ec=LINE, lw=0.6)
    if front.hi[1] < H - t - 1e-4:
        _rect(ax, t, front.hi[1], W - t, H - t, fc="#3a3a40", ec=LINE, lw=0.6)
    for c in front.cutouts:                 # slot ports and other openings in the baffle (see its panel page)
        _rect(ax, fu0 + c.u0, fv0 + c.v0, fu0 + c.u1, fv0 + c.v1, fc=CUT, ec=LINE, lw=0.9, z=4)
    for i, h in enumerate(sorted(front.holes, key=lambda h: h.v)):
        cx, cy = fu0 + h.u, fv0 + h.v
        _hole(ax, cx, cy, h.d)
        ax.text(cx + h.d / 2 * 0.75, cy + h.d / 2 * 0.75, f"Ø {fmt_len(h.d, units)}", fontsize=7, color=INK,
                bbox=dict(fc="white", ec="none", pad=0.3), zorder=8)
        dim_v(ax, 0, cy, W, W + (0.05 + 0.05 * i) * span, fmt_len(cy, units), fs=7)
    xs = []
    for h in front.holes:
        cx = fu0 + h.u
        if all(abs(cx - x) > 1e-3 for x in xs):
            dim_h(ax, 0, cx, H, H + (0.05 + 0.045 * len(xs)) * span, fmt_len(cx, units), fs=7)
            xs.append(cx)
    dim_h(ax, 0, W, 0, -0.08 * span, fmt_len(W, units))
    dim_v(ax, 0, H, 0, -0.08 * span, fmt_len(H, units))
    ax.set_title("FRONT", fontsize=9, color=DIM, loc="left")
    # side section
    ax = _draw_ax(fig, [0.36, 0.12, 0.30, 0.72])
    ax.set_xlim(-0.12 * span, D + 0.22 * span); ax.set_ylim(-0.2 * span, H + 0.14 * span)
    _side_section(ax, cl)
    dim_h(ax, 0, D, 0, -0.08 * span, fmt_len(D, units))
    dim_v(ax, 0, H, D, D + 0.08 * span, fmt_len(H, units))
    ax.text(D, H + 0.03 * span, "front ▸", ha="right", fontsize=7.5, color=DIM)
    ax.set_title("SIDE (cut through the middle)", fontsize=9, color=DIM, loc="left")
    # top view
    ax = _draw_ax(fig, [0.68, 0.48, 0.28, 0.36])
    ax.set_xlim(-0.2 * span, W + 0.12 * span); ax.set_ylim(-0.25 * span, D + 0.1 * span)
    _rect(ax, 0, 0, W, D)
    _rect(ax, t, 0, W - t, D, lw=0.5, ls=":")
    dim_h(ax, 0, W, 0, -0.1 * span, fmt_len(W, units))
    dim_v(ax, 0, D, 0, -0.08 * span, fmt_len(D, units))
    ax.text(W / 2, -0.03 * span, "front", ha="center", va="top", fontsize=7, color=DIM)
    ax.set_title("TOP", fontsize=9, color=DIM, loc="left")
    # 3D
    ax3 = fig.add_axes([0.68, 0.08, 0.28, 0.36])
    _draw_3d(ax3, cl)
    pdf.savefig(fig)
    plt.close(fig)


def _internal_layout(pdf, size, project, cl, units, page_no):
    import matplotlib.pyplot as plt
    inner = [b for b in cl.boards if b.role in ("internal", "chamber")]
    if not inner:
        return page_no
    W, H, D = cl.outer
    t = cl.wall
    fig = _page(pdf, size, "Internal layout", "Where every internal panel goes, measured from the inside faces of "
                "the box (side cut through the middle, front on the right).", page_no, project)
    span = max(H, D)
    ax = _draw_ax(fig, [0.03, 0.08, 0.44, 0.78])
    ax.set_xlim(-0.1 * span, D + 0.1 * span); ax.set_ylim(-0.08 * span, H + 0.08 * span)
    _side_section(ax, cl)
    # position dimensions of each internal panel from the inside bottom (left) and inside back (below)
    t_ = cl.wall
    for i, b in enumerate(sorted(inner, key=lambda b: b.lo[1])):
        dim_v(ax, t_, b.lo[1], b.lo[2], b.lo[2] - 0.012 * span, fmt_len(b.lo[1] - t_, units), fs=6.5) \
            if b.lo[1] - t_ > 0.02 else None
    ax.text(D, H + 0.03 * span, "front ▸", ha="right", fontsize=7.5, color=DIM)
    # placement table
    ax2 = fig.add_axes([0.5, 0.12, 0.47, 0.72]); ax2.axis("off")
    rows = []
    for b in sorted(inner, key=lambda b: (b.letter, -b.lo[1])):
        bottom = b.lo[1] - t
        back = b.lo[2] - t
        lie = {1: "flat", 2: "upright, faces front", 0: "upright, front-back"}[b.taxis]
        left = b.lo[0] - t
        rows.append([b.letter, b.name, lie, fmt_len(bottom, units), fmt_len(back, units), fmt_len(left, units)])
    tab = ax2.table(cellText=rows, colLabels=["Part", "Name", "Lies", "Bottom edge\nabove bottom",
                                              "Back edge\nfrom back", "Left edge\nfrom left side"],
                    loc="upper left", cellLoc="left", colLoc="left", colWidths=[0.06, 0.31, 0.18, 0.17, 0.12, 0.16])
    tab.auto_set_font_size(False); tab.set_fontsize(6.8 if len(rows[0]) > 5 else 7.5); tab.scale(1, 2.1)
    for (r, c), cell in tab.get_celld().items():
        cell.set_edgecolor("#d6d6da")
        if r == 0:
            cell.set_text_props(fontweight="bold", color="white"); cell.set_facecolor(INK)
        elif c == 0:
            cell.set_text_props(fontweight="bold", color=BRAND)
    note = ("Numbers on the drawing: height of each panel's bottom edge above the inside of the bottom. "
            "Internal panels span the full inside width, side to side.")
    if any(b.role == "chamber" for b in inner):
        note += (" A midrange chamber is a closed box of five parts glued airtight to the inside of the panel the "
                 "midrange sits in; the table gives each part's position.")
    fig.text(0.5, 0.1, note, fontsize=8, color=INK, wrap=True)
    pdf.savefig(fig)
    plt.close(fig)
    return page_no + 1


def _exploded(pdf, size, project, cl, units, page_no):
    import matplotlib.pyplot as plt
    fig = _page(pdf, size, "Exploded view", "Every part pulled apart, labeled with its part letter and finished "
                "size (length × width × thickness).", page_no, project)
    ax3 = fig.add_axes([0.04, 0.08, 0.56, 0.76])
    _draw_3d(ax3, cl, explode=0.9, labels=True, units=units)
    ax = fig.add_axes([0.64, 0.12, 0.33, 0.72]); ax.axis("off")
    y = 0.98
    for letter, g, qty, name in cl.groups:
        b = g[0]
        u, v = b.size
        ax.text(0, y, letter, fontsize=10, fontweight="bold", color="white",
                bbox=dict(fc=BRAND, ec="none", pad=0.3, boxstyle="round"), va="top")
        ax.text(0.09, y, f"{name}  ×{qty}", fontsize=9, fontweight="bold", color=INK, va="top")
        ax.text(0.09, y - 0.035, f"{fmt_len(max(u, v), units)} × {fmt_len(min(u, v), units)} × "
                f"{fmt_len(b.thickness, units)}", fontsize=8.5, color=DIM, va="top")
        y -= 0.085
    pdf.savefig(fig)
    plt.close(fig)


def _panel_page(pdf, size, project, cl, units, page_no, letter, g, qty, name):
    import matplotlib.pyplot as plt
    b = g[0]
    u, v = b.size
    edge = {1: ("FRONT EDGE", "bottom"), 0: ("FRONT EDGE", "right"), 2: (None, None)}[b.taxis]
    view = {2: "seen from the front", 0: "seen from the side, front edge on the right",
            1: "seen from above, front edge at the bottom"}[b.taxis]
    fig = _page(pdf, size, f"Part {letter}: {name}", f"Quantity {qty}  ·  {fmt_len(u, units)} × {fmt_len(v, units)} "
                f"× {fmt_len(b.thickness, units)} thick  ·  {view}", page_no, project)
    span = max(u, v)
    ax = _draw_ax(fig, [0.06, 0.1, 0.62, 0.74])
    ax.set_xlim(-0.24 * span, u + 0.2 * span); ax.set_ylim(-0.26 * span, v + 0.16 * span)
    _rect(ax, 0, 0, u, v, lw=1.2)
    dim_h(ax, 0, u, 0, -0.1 * span, fmt_len(u, units), fs=9)
    dim_v(ax, 0, v, 0, -0.1 * span, fmt_len(v, units), fs=9)
    us, vs = [], []
    for h in sorted(b.holes, key=lambda h: (h.v, h.u)):
        _hole(ax, h.u, h.v, h.d)
        ax.text(h.u + h.d * 0.38, h.v + h.d * 0.42, f"Ø {fmt_len(h.d, units)}", fontsize=8.5, color=INK, zorder=8,
                bbox=dict(fc="white", ec="none", pad=0.3))
        if all(abs(h.u - x) > 1e-3 for x in us):
            dim_h(ax, 0, h.u, v, v + (0.05 + 0.045 * len(us)) * span, fmt_len(h.u, units))
            us.append(h.u)
        if all(abs(h.v - y) > 1e-3 for y in vs):
            dim_v(ax, 0, h.v, u, u + (0.05 + 0.045 * len(vs)) * span, fmt_len(h.v, units))
            vs.append(h.v)
    for i, c in enumerate(b.cutouts):
        _rect(ax, c.u0, c.v0, c.u1, c.v1, fc=CUT, ec=LINE, lw=0.9, z=4)
        dim_h(ax, c.u0, c.u1, c.v0, c.v0 - 0.04 * span, fmt_len(c.u1 - c.u0, units))
        dim_v(ax, c.v0, c.v1, c.u1, c.u1 + 0.04 * span, fmt_len(c.v1 - c.v0, units))
    if edge[0]:
        if edge[1] == "bottom":
            ax.text(u / 2, -0.035 * span, edge[0], ha="center", va="top", fontsize=7.5, color=BRAND, fontweight="bold")
        else:
            ax.text(u + 0.02 * span, v / 2, edge[0], ha="left", va="center", fontsize=7.5, color=BRAND,
                    fontweight="bold", rotation=90)
    # notes
    ax2 = fig.add_axes([0.7, 0.12, 0.27, 0.72]); ax2.axis("off")
    ue, ve = {2: ("left", "bottom"), 1: ("left", "front"), 0: ("back", "bottom")}[b.taxis]
    lines = [f"Cut {qty} × from {fmt_len(b.thickness, units)} sheet.",
             f"Size: {both(u, units)} × {both(v, units)}."]
    for h in b.holes:
        if h.what == "driver cut-out":
            lines.append(f"Driver cut-out Ø {fmt_len(h.d, units)}, center {fmt_len(h.u, units)} from the {ue} edge "
                         f"and {fmt_len(h.v, units)} from the {ve} edge. {h.note}.")
        else:
            lines.append(f"{'Cavity neck' if h.what == 'cavity neck' else 'Port'} hole Ø {fmt_len(h.d, units)} ({h.note}), center {fmt_len(h.u, units)} from the {ue} "
                         f"edge and {fmt_len(h.v, units)} from the {ve} edge.")
    for c in b.cutouts:
        lines.append(f"Opening {fmt_len(c.u1 - c.u0, units)} × {fmt_len(c.v1 - c.v0, units)}, corner "
                     f"{fmt_len(c.u0, units)} from the {ue} edge and {fmt_len(c.v0, units)} from the {ve} edge.")
    lines += b.notes
    if b.holes:
        lines.append("Driver screw holes are not shown: mark them from the real driver.")
    if b.role in ("internal", "chamber"):
        lines.append("Position: see the Internal layout page.")
    import textwrap
    y = 0.98
    for ln in lines:
        wrapped = textwrap.fill(ln, 44)
        ax2.text(0, y, wrapped, fontsize=8.5, color=INK, va="top")
        y -= 0.04 * (wrapped.count("\n") + 1) + 0.025
    pdf.savefig(fig)
    plt.close(fig)


# ------------------------------------------------------------------ entry points
KIND_TITLE = {"sealed": "Sealed box", "ported": "Ported box (bass reflex)", "tl": "Quarter-wave / transmission line",
              "bandpass4": "4th-order bandpass", "paraflex": "Para-flex (two quarter-wave lines)"}


def _is_wizard(doc) -> bool:
    enc = doc.project.enclosure
    return enc.kind == "wizard" and bool(enc.params)


def _has_horn(doc) -> bool:
    return any(getattr(d, "horn", None) or getattr(d, "cover", None) for d in doc.project.drivers)


def plans_available(doc) -> tuple[bool, str]:
    if not _is_wizard(doc) and not _has_horn(doc):
        return False, ("Build plans can be made for boxes designed with the design wizard (and for horns and "
                       "slotted covers on any driver). This project uses imported CAD, whose panels SimCaste cannot split into boards "
                       "automatically.")
    return True, ""


def build_cutlist_for(doc, lib=None):
    from ..drivers import DriverLibrary
    from ..geometry.cutlist import build_cutlist
    lib = lib or DriverLibrary()
    drivers = [(inst, lib.get(inst.driver_id)) for inst in doc.project.drivers]
    return build_cutlist(doc.project.enclosure.params, drivers)


class _Pages:
    """PdfPages that can also save every page as a PNG (png_dir), for previews and checks."""

    def __init__(self, pdf, png_dir=None):
        self.pdf, self.png_dir, self.n = pdf, png_dir, 0

    def savefig(self, fig):
        self.pdf.savefig(fig)
        if self.png_dir:
            from pathlib import Path
            self.n += 1
            Path(self.png_dir).mkdir(parents=True, exist_ok=True)
            fig.savefig(Path(self.png_dir) / f"page_{self.n:02d}.png", dpi=110)


def write_plans(doc, path, units: str | None = None, lib=None, png_dir=None) -> str:
    """Write the build-plans PDF for a wizard project. Returns the path."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_pdf import PdfPages
    from .report import _style
    ok, why = plans_available(doc)
    if not ok:
        raise ValueError(why)
    _style()
    import matplotlib as mpl
    mpl.rcParams["axes.grid"] = False
    units = units or getattr(doc.project, "units", "mm") or "mm"
    size = (11.0, 8.5) if units == "in" else (11.69, 8.27)   # US Letter or A4, landscape
    project = doc.project.name or "SimCaste design"
    from .horn_plans import horn_pages, project_horns
    horns = project_horns(doc, lib)
    if not _is_wizard(doc):                                   # imported CAD with horns: just the horns
        with PdfPages(path) as raw:
            pdf = _Pages(raw, png_dir)
            page = 1
            for name, h in horns:
                page = horn_pages(pdf, size, project, h, name, units, page)
            meta = raw.infodict()
            meta["Title"] = f"{project}: horn and cover plans"
            meta["Author"] = "SimCaste by Subcaste Sound"
        _write_csvs(path, horns, units)
        return str(path)
    cl = build_cutlist_for(doc, lib)
    t = cl.wall
    notes = [f"Butt joints: the SIDES (C) are full height and depth; TOP and BOTTOM fit between the sides; FRONT and "
             f"BACK fit between the sides and between top and bottom. All boards {fmt_len(t, units)} thick.",
             "Internal panels span the full inside width and fit between the inside faces (see Internal layout).",
             "Glue every joint and seal it airtight: leaks change the tuning and add noise.",
             "Driver cut-outs are drawn; driver screw holes and a hole for the speaker wire are not (add them to suit "
             "your terminal).",
             "Damping material, bracing and feet are not part of these plans.",
             "Sizes come from the SimCaste design; the box's air volume matches the simulation when built as drawn."]
    with PdfPages(path) as raw:
        pdf = _Pages(raw, png_dir)
        _cover(pdf, size, project, cl, units, KIND_TITLE.get(cl.kind, cl.kind), notes)
        page = 2
        _assembled(pdf, size, project, cl, units, page)
        page += 1
        page = _internal_layout(pdf, size, project, cl, units, page)
        _exploded(pdf, size, project, cl, units, page)
        page += 1
        for letter, g, qty, name in cl.groups:
            _panel_page(pdf, size, project, cl, units, page, letter, g, qty, name)
            page += 1
        for name, h in horns:
            page = horn_pages(pdf, size, project, h, name, units, page)
        meta = raw.infodict()
        meta["Title"] = f"{project}: build plans"
        meta["Author"] = "SimCaste by Subcaste Sound"
    _write_csvs(path, horns, units)
    return str(path)


def _write_csvs(path, horns, units):
    """Each horn's full profile as a CSV and its body as an STL (mm) next to the PDF ("<pdf name> horn 1.csv"); each
    slotted cover as an STL ("<pdf name> cover 1.stl")."""
    from pathlib import Path
    from ..geometry import cover as covmod
    from ..geometry.horn import write_stl
    from .horn_plans import profile_csv
    p = Path(path)
    nh = nc = 0
    for _, h in horns:
        if getattr(h, "kind", "") == "cover":
            nc += 1
            covmod.write_stl(h, p.parent / f"{p.stem} cover {nc}.stl")
            continue
        nh += 1
        (p.parent / f"{p.stem} horn {nh}.csv").write_text(profile_csv(h, units), encoding="utf-8")
        write_stl(h, p.parent / f"{p.stem} horn {nh}.stl")
