"""1D box & line model: the inside of a wizard enclosure as a network of acoustic ducts (engines["line"]).

Chambers, ports, transmission lines and para-flex lines become chains of uniform duct pieces (plane waves along
each piece), joined at nodes. Each piece of length l has a series impedance and a shunt admittance per metre

    Z' = j w rho / S,          Y' = j w S / K  (+ P_lined / Zs  for a lined wall)

with the viscothermal boundary layer of the walls in rho and K (Kirchhoff's duct attenuation), or, in a filled
piece, the porous fill's complex rho_e and K_e (materials/damping, the same model the 3D FEM solver uses). A piece
is the exact two-port of a uniform lossy line (gamma = sqrt(Z' Y'), Zc = Z' / gamma); its nodal admittance is

    [ coth(gamma l)   -csch(gamma l) ] / Zc
    [-csch(gamma l)    coth(gamma l) ]

Ports and line mouths end in the radiation impedance of a baffled piston of the same area. Driver cones inject
volume velocity at the nodes behind (and, for drivers inside the box, in front of) them. One small dense solve per
frequency gives every node pressure, hence the load each cone sees from inside the box and the volume velocity
leaving every opening per unit cone velocity, plus pressure / air speed for the probes.

Cross-sections come from the real wizard geometry: at each piece the free span between the internal panels and
the walls is measured across the duct. The model is exact for plane waves; it ignores cross-modes, which start
around c / (2 x widest duct dimension) (valid_fmax).
"""
from __future__ import annotations

import numpy as np

from ..constants import C0, GAMMA, ETA, PRANDTL, RHO0

PIECE = 0.03          # m, longest duct piece (fill boundaries and probes resolve to this)


def _span(P, axis, lo, hi, boxes, along=None):
    """Free extent through point P along `axis` between the inner walls (lo, hi) and the internal panels.

    along: the duct's own direction. When given, a panel counts wherever it lies along the duct (so a line keeps
    its channel height where the path runs into a turn chamber)."""
    a, b = lo[axis], hi[axis]
    others = [i for i in range(3) if i != axis and i != along]
    for blo, bhi in boxes:
        if all(blo[i] - 1e-9 <= P[i] <= bhi[i] + 1e-9 for i in others):
            if bhi[axis] <= P[axis] + 1e-9:
                a = max(a, bhi[axis])
            elif blo[axis] >= P[axis] - 1e-9:
                b = min(b, blo[axis])
    return max(b - a, 1e-3)


class BoxNetwork:
    """The network of a wizard design for the given driver placements (source order)."""

    def __init__(self, project, placements):
        from ..geometry import wizard
        from ..materials import damping
        enc = project.enclosure
        if not (enc.kind == "wizard" and enc.params):
            raise ValueError("the 1D box model needs a wizard design")
        p = self.params = enc.params
        self.kind = p["type"]
        self.placements = placements
        w, h, d = p["inner"]
        t = p.get("wall", 0.019)
        fr = wizard.frame(p)
        self.lo, self.hi = np.array(fr["inner_min"], float), np.array(fr["inner_max"], float)
        self.boxes = wizard.internal_boxes(p)
        self.losses = bool(getattr(project.sweep, "boundary_losses", True))
        ds = damping.settings(project)
        self.fill = damping.fill_material(project)
        self.fill_extent = float(ds["fill_extent"])
        self.lining = damping.lining_spec(project)
        self.cabinet = damping.cabinet_beta(project)     # the panels' loss on unlined chamber / line walls
        self.nodes = []         # (3,) points
        self.pieces = []        # dict(a, b, l, S, P, filled, lined, dir, p0, p1)
        self.openings = []      # dict(name, node, area, center, normal, kind, ...)
        cx, cy = t + w / 2, t + h / 2
        self.pods = []          # midrange chambers: (air lo, hi, node ids)
        pod_out = [wizard.pod_boxes(ch)[0] for ch in (p.get("chambers") or [])]
        if pod_out and self.kind in ("sealed", "ported"):   # run the box's path clear of the chambers
            for fx, fy in ((0.5, 0.5), (0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75), (0.5, 0.15),
                           (0.5, 0.85), (0.15, 0.5), (0.85, 0.5)):
                x_, y_ = t + w * fx, t + h * fy
                if not any(lo_[0] <= x_ <= hi_[0] and lo_[1] <= y_ <= hi_[1] for lo_, hi_ in pod_out):
                    cx, cy = x_, y_
                    break
        if self.kind in ("sealed", "ported"):
            self._path([[cx, cy, t + d], [cx, cy, t]])
        elif self.kind == "bandpass4":
            bp = p["bandpass"]
            tp = bp.get("panel", t)
            dr = d * bp.get("rear_fraction", 0.4)
            self._path([[cx, cy, t + dr], [cx, cy, t]])                 # rear (sealed) chamber
            self._path([[cx, cy, t + dr + tp], [cx, cy, t + d]])        # front (ported) chamber
        elif self.kind == "tl":
            path = wizard._tl_path(p).copy()
            path[0, 2] = t + d                                          # the closed end is the front wall
            self._path(path)
        elif self.kind == "paraflex":
            G = wizard._pf_geom(p)
            self._path(G["htr"])
            self._path(G["ltr"])
        else:
            raise ValueError(f"no 1D model for '{self.kind}'")
        for ch in p.get("chambers") or []:   # a midrange chamber: its own closed duct, front (driver) to back
            _o, (lo_, hi_) = wizard.pod_boxes(ch)
            ax, side = int(ch["open"][0]), int(ch["open"][1])
            c0 = (lo_ + hi_) / 2
            a_, b_ = c0.copy(), c0.copy()
            a_[ax], b_[ax] = (hi_[ax], lo_[ax]) if side > 0 else (lo_[ax], hi_[ax])
            cr = [i for i in range(3) if i != ax]
            s1, s2 = hi_[cr[0]] - lo_[cr[0]], hi_[cr[1]] - lo_[cr[1]]
            L = float(abs(b_[ax] - a_[ax]))
            n = max(1, int(np.ceil(L / PIECE)))
            ids = [self._node(a_, merge=False)]
            for k in range(1, n + 1):
                ids.append(self._node(a_ + (b_ - a_) * k / n, merge=False))
                self.pieces.append(dict(a=ids[-2], b=ids[-1], l=L / n, S=s1 * s2, P=2 * (s1 + s2), s=(s1, s2),
                                        filled=self.fill is not None, lined=self.lining is not None, port=False))
            self.pods.append((lo_, hi_, ids))
        # ports: an explicit duct from the inside end to the opening
        for op in wizard.openings(p):
            if op["length"] is not None:
                a = self._nearest(np.asarray(op["inner"], float))
                r_eq = np.sqrt(op["area"] / np.pi)
                L = op["length"] + 0.61 * r_eq            # free inner end correction (the outer one is the radiation load)
                b = self._node(np.asarray(op["center"], float), merge=False)
                n = max(1, int(np.ceil(L / PIECE)))
                prev = a
                for k in range(1, n + 1):
                    nxt = b if k == n else self._node(np.asarray(op["inner"]) + (np.asarray(op["center"]) -
                                                                                  np.asarray(op["inner"])) * k / n,
                                                      merge=False)
                    self.pieces.append(dict(a=prev, b=nxt, l=L / n, S=op["area"], P=op["perimeter"], filled=False,
                                            lined=False, port=True))
                    prev = nxt
                self.openings.append({**op, "node": b})
            else:
                self.openings.append({**op, "node": self._nearest(np.asarray(op["center"], float))})
        # band-stop cavities (geometry/cavity.py): a neck piece from the line to a lumped volume
        from ..geometry import cavity
        self.cavities = []       # (node, volume)
        if self.kind in cavity.KINDS:
            for br in cavity.network_branches(p):
                a = self._nearest(np.asarray(br["point"], float))
                c = self._node(np.asarray(br["point"], float) + [0, 0, 1e-3], merge=False)
                S = np.pi * br["radius"] ** 2
                self.pieces.append(dict(a=a, b=c, l=br["length"], S=S, P=2 * np.pi * br["radius"], filled=False,
                                        lined=False, port=True))
                self.cavities.append((c, br["volume"]))
        # drivers: where each cone's back (and front, for drivers inside the box) meets the network
        self.inj = []            # per source: list of (node, sign) ; sign +1 = front side, -1 = back side
        self.exposed = []        # per source: True if its front radiates to the outside
        for pl in placements:
            if getattr(pl, "one_sided", False):
                self.inj.append([]); self.exposed.append(True)
                continue
            if self.kind == "paraflex":
                self.inj.append([(self._nearest(np.asarray(G["htr"][0], float)), +1),
                                 (self._nearest(np.asarray(G["ltr"][0], float)), -1)])
                self.exposed.append(False)
            elif self.kind == "bandpass4":
                self.inj.append([(self._nearest(np.array([cx, cy, t + dr + tp])), +1),
                                 (self._nearest(np.array([cx, cy, t + dr])), -1)])
                self.exposed.append(False)
            else:
                self.inj.append([(self._nearest(np.asarray(pl.back_center, float)), -1)])
                self.exposed.append(True)
        self.nn = len(self.nodes)
        self.X = np.array(self.nodes)

    # ------------------------------------------------------------ building
    def _node(self, x, merge=True):
        if merge:
            for i, y in enumerate(self.nodes):
                if np.linalg.norm(y - x) < 1e-4:
                    return i
        self.nodes.append(np.asarray(x, float))
        return len(self.nodes) - 1

    def _nearest(self, x):
        """The nearest node: inside a midrange chamber one of its own, elsewhere never one of a chamber's."""
        X = np.array(self.nodes)
        d = np.linalg.norm(X - x, axis=1)
        pods = getattr(self, "pods", [])
        if pods:
            tol = 0.03
            for lo_, hi_, ids in pods:
                if np.all(x >= lo_ - tol) and np.all(x <= hi_ + tol):
                    return int(ids[int(np.argmin(d[ids]))])
            mask = np.ones(len(X), bool)
            for _lo, _hi, ids in pods:
                mask[ids] = False
            d = np.where(mask, d, np.inf)
        return int(np.argmin(d))

    def _path(self, pts):
        from ..materials import damping
        pts = np.asarray(pts, float)
        prev = self._node(pts[0])
        for p0, p1 in zip(pts[:-1], pts[1:]):
            L = float(np.linalg.norm(p1 - p0))
            if L < 1e-6:
                continue
            ax = int(np.argmax(np.abs(p1 - p0)))
            n = max(1, int(np.ceil(L / PIECE)))
            for k in range(n):
                q0, q1 = p0 + (p1 - p0) * k / n, p0 + (p1 - p0) * (k + 1) / n
                mid = 0.5 * (q0 + q1)
                cross = [i for i in range(3) if i != ax]
                inside = np.all(mid >= self.lo - 1e-9) and np.all(mid <= self.hi + 1e-9)
                if inside:
                    along = ax if self.kind in ("tl", "paraflex") else None
                    s1 = _span(mid, cross[0], self.lo, self.hi, self.boxes, along)
                    s2 = _span(mid, cross[1], self.lo, self.hi, self.boxes, along)
                else:                      # through the wall to the outside face (a mouth): keep the last section
                    last = self.pieces[-1] if self.pieces else None
                    s1, s2 = (np.sqrt(last["S"]),) * 2 if last else (0.1, 0.1)
                    if last:
                        s1, s2 = last["s"]
                filled = bool(self.fill is not None and inside and
                              damping.fill_zone(self.params, mid[None], self.fill_extent)[0])
                nxt = self._node(q1)
                if nxt != prev and not any({pc["a"], pc["b"]} == {prev, nxt} for pc in self.pieces):
                    self.pieces.append(dict(a=prev, b=nxt, l=L / n, S=s1 * s2, P=2 * (s1 + s2), s=(s1, s2),
                                            filled=filled, lined=self.lining is not None and inside, port=False))
                prev = nxt

    # ------------------------------------------------------------ physics
    def valid_fmax(self) -> float:
        """Plane waves only: up to about the first cross-mode of the widest duct."""
        wmax = max(max(pc.get("s", (np.sqrt(pc["S"]),) * 2)) for pc in self.pieces)
        return float(C0 / (2 * wmax))

    def _line(self, pc, f):
        w = 2 * np.pi * f
        S, P = pc["S"], pc["P"]
        if pc["filled"]:
            rho, K = self.fill.rho_k(f)
            rho, K = complex(rho), complex(K)
            Zs_, Ys_ = 1j * w * rho / S, 1j * w * S / K
        else:
            a = b = 0.0
            if self.losses:
                dv = np.sqrt(2 * ETA / (RHO0 * w))
                dt = dv / np.sqrt(PRANDTL)
                a = (1 - 1j) * dv / 2 * P / S
                b = (GAMMA - 1) * (1 - 1j) * dt / 2 * P / S
            Zs_ = 1j * w * RHO0 * (1 + a) / S
            Ys_ = 1j * w * S * (1 + b) / (RHO0 * C0 ** 2)
        if pc["lined"]:
            from ..materials.damping import surface_impedance
            Ys_ = Ys_ + P / complex(surface_impedance(self.lining[0], self.lining[1], f))
        elif self.cabinet and not pc.get("port"):
            Ys_ = Ys_ + P * self.cabinet / (RHO0 * C0)
        g = np.sqrt(Zs_ * Ys_)
        if g.real < 0:
            g = -g
        Zc = Zs_ / g
        return g, Zc

    def _rad(self, op, f):
        from ..fem.analytic import radiation_impedance
        k = 2 * np.pi * f / C0
        a = np.sqrt(op["area"] / np.pi)
        return complex(radiation_impedance(a, k)) / (np.pi * a * a) ** 2      # acoustic, Pa.s/m^3

    def solve(self, f: float) -> dict:
        """Node pressures per unit cone velocity of each source: P (nn, ns); plus Za_int (ns, ns) and Q (nopen, ns)."""
        nn = self.nn
        Y = np.zeros((nn, nn), complex)
        self._lines = []
        for pc in self.pieces:
            g, Zc = self._line(pc, f)
            e = np.exp(-g * pc["l"])
            e2 = e * e
            coth = (1 + e2) / (1 - e2)
            csch = 2 * e / (1 - e2)
            a, b = pc["a"], pc["b"]
            Y[a, a] += coth / Zc; Y[b, b] += coth / Zc
            Y[a, b] -= csch / Zc; Y[b, a] -= csch / Zc
            self._lines.append((g, Zc))
        zr = []
        for op in self.openings:
            z = self._rad(op, f)
            zr.append(z)
            Y[op["node"], op["node"]] += 1.0 / z
        self._add_cavities(Y, f)
        ns = len(self.placements)
        Qi = np.zeros((nn, ns), complex)
        for j, (inj, pl) in enumerate(zip(self.inj, self.placements)):
            Sd = np.pi * pl.radius ** 2
            for node, sign in inj:
                Qi[node, j] += sign * Sd            # cone moving forward: pushes into the front, draws from the back
        Y[np.diag_indices(nn)] += 1e-14 * np.abs(Y).max()      # isolated closed ends stay well-posed
        P = np.linalg.solve(Y, Qi)
        Za = np.zeros((ns, ns), complex)
        w = 2 * np.pi * f
        for i, (inj, pl) in enumerate(zip(self.inj, self.placements)):
            Sd = np.pi * pl.radius ** 2
            for node, sign in inj:
                Za[i] += sign * Sd * P[node]       # force opposing the motion: front pressure minus back pressure
                # the cone's own near field in the duct (evanescent, not in the plane-wave model): an added air mass
                # rho Sd delta with Karal's (1953) discontinuity correction for a piston of radius a in a duct of
                # equivalent radius b:  delta = 0.85 a (1 - 1.25 a / b)
                b_eq = np.sqrt(self._area_at(node) / np.pi)
                delta = max(0.0, 0.85 * pl.radius * (1 - 1.25 * pl.radius / b_eq))
                Za[i, i] += 1j * w * RHO0 * Sd * delta
        Q = np.array([P[op["node"]] / z for op, z in zip(self.openings, zr)]) if self.openings else np.zeros((0, ns))
        return {"P": P, "Za": Za, "Q": Q}

    def plug_impedance(self, name: str, x, freqs):
        """A massless, springless membrane ("port plug") across port `name` at point x, moving outward: (Zpp (nf,),
        Zpc (nf, ns)). Zpp: the force A (p_out - p_in) on it per unit plug velocity with every cone held still;
        Zpc: the same force per unit velocity of each cone with the plug held still (the coupling through the box).

        The port's duct piece through x is cut at x into an inner and an outer part; the plug draws A u from the
        inner end and pushes A u into the outer one. Used by the large-signal model (post/ls_ports.py) for the port's
        nonlinear resistance."""
        op = next((o for o in self.openings if o["name"] == name and o.get("length") is not None), None)
        if op is None:
            raise ValueError(f"no port named '{name}' in the 1D model")
        x = np.asarray(x, float)
        best = (None, 0.0, np.inf)
        for i, pc in enumerate(self.pieces):
            if not pc.get("port"):
                continue
            a, b = self.X[pc["a"]], self.X[pc["b"]]
            d = b - a
            u = float(np.clip((x - a) @ d / float(d @ d), 0.02, 0.98))
            dist = float(np.linalg.norm(x - (a + u * d)))
            if dist < best[2]:
                best = (i, u, dist)
        i, u, _ = best
        A = float(op["area"])
        cut = self.pieces[i]
        m_in, m_out = self.nn, self.nn + 1
        pieces = [pc for k, pc in enumerate(self.pieces) if k != i]
        pieces += [dict(cut, b=m_in, l=cut["l"] * u), dict(cut, a=m_out, l=cut["l"] * (1 - u))]
        ns = len(self.placements)
        Zpp = np.zeros(len(freqs), complex)
        Zpc = np.zeros((len(freqs), ns), complex)
        for q, f in enumerate(np.asarray(freqs, float)):
            Y = self._assemble(f, pieces, self.nn + 2)
            Qi = np.zeros((self.nn + 2, ns + 1), complex)
            Qi[m_in, 0], Qi[m_out, 0] = -A, A
            for j, (inj, pl) in enumerate(zip(self.inj, self.placements)):
                for node, sign in inj:
                    Qi[node, j + 1] += sign * np.pi * pl.radius ** 2
            P = np.linalg.solve(Y, Qi)
            F = A * (P[m_out] - P[m_in])
            Zpp[q], Zpc[q] = F[0], F[1:]
        return Zpp, Zpc

    def _assemble(self, f, pieces, nn):
        """Nodal admittance matrix of the given pieces plus the openings' radiation loads."""
        Y = np.zeros((nn, nn), complex)
        for pc in pieces:
            g, Zc = self._line(pc, f)
            e = np.exp(-g * pc["l"])
            e2 = e * e
            coth = (1 + e2) / (1 - e2)
            csch = 2 * e / (1 - e2)
            a, b = pc["a"], pc["b"]
            Y[a, a] += coth / Zc; Y[b, b] += coth / Zc
            Y[a, b] -= csch / Zc; Y[b, a] -= csch / Zc
        for op in self.openings:
            Y[op["node"], op["node"]] += 1.0 / self._rad(op, f)
        self._add_cavities(Y, f)
        Y[np.diag_indices(nn)] += 1e-14 * np.abs(Y).max()
        return Y

    def _add_cavities(self, Y, f):
        """Each cavity's air as a lumped compliance j w V / (rho c^2) at the end of its neck."""
        for node, V in getattr(self, "cavities", []):
            Y[node, node] += 2j * np.pi * f * V / (RHO0 * C0 ** 2)

    def _area_at(self, node):
        """Cross-section of the duct pieces meeting at a node (the largest)."""
        S = [pc["S"] for pc in self.pieces if node in (pc["a"], pc["b"])]
        return max(S) if S else 0.01

    # ------------------------------------------------------------ probes
    def _locate(self, x):
        """(piece index, distance from its node a) of the duct point nearest x."""
        best = (None, 0.0, np.inf)
        for i, pc in enumerate(self.pieces):
            a, b = self.X[pc["a"]], self.X[pc["b"]]
            d = b - a
            L2 = float(d @ d)
            u = float(np.clip((x - a) @ d / L2, 0, 1)) if L2 > 0 else 0.0
            dist = float(np.linalg.norm(x - (a + u * d)))
            if dist < best[2]:
                best = (i, u * pc["l"], dist)
        return best[0], best[1]

    def field_at(self, sol, x):
        """(p, Q, unit direction of positive Q) at point x per source: p, Q (ns,)."""
        i, s = self._locate(np.asarray(x, float))
        pc = self.pieces[i]
        g, Zc = self._lines[i]
        pa, pb = sol["P"][pc["a"]], sol["P"][pc["b"]]
        e = np.exp(-g * pc["l"]); e2 = e * e
        coth, csch = (1 + e2) / (1 - e2), 2 * e / (1 - e2)
        Qa = (coth * pa - csch * pb) / Zc                     # into the piece at node a
        p = pa * np.cosh(g * s) - Zc * Qa * np.sinh(g * s)
        Q = Qa * np.cosh(g * s) - pa / Zc * np.sinh(g * s)
        d = self.X[pc["b"]] - self.X[pc["a"]]
        return p, Q, d / (np.linalg.norm(d) or 1.0), pc["S"]

    def probe_rows(self, probes_meta, sol, f, nrows):
        """Rows of the probe operator output (nrows, ns), laid out like fem/probes.build_probe_operator."""
        w = 2 * np.pi * f
        ns = len(self.placements)
        G = np.zeros((nrows, ns), complex)
        for pm in probes_meta:
            if not pm.get("valid"):
                continue
            r0 = pm["rows"][0]
            if pm["kind"] == "point":
                G[r0] = self.field_at(sol, pm["center"])[0]
            elif pm["kind"] == "disc":
                p, Q, dvec, S = self.field_at(sol, pm["center"])
                sgn = np.sign(np.dot(dvec, pm["normal"])) or 1.0
                G[r0] = p
                G[r0 + 1] = -1j * w * RHO0 * sgn * Q / S * pm["area"]
            elif pm["kind"] == "line":
                path = np.asarray(pm["path"], float)
                seg = np.linalg.norm(np.diff(path, axis=0), axis=1)
                s_nodes = np.r_[0, np.cumsum(seg)]
                s = np.asarray(pm["s"], float)
                pts = np.c_[[np.interp(s, s_nodes, path[:, k]) for k in range(3)]].T
                full = np.linspace(0, s_nodes[-1], max(int(pm.get("n", len(s))), 2))
                fp = np.c_[[np.interp(full, s_nodes, path[:, k]) for k in range(3)]].T
                tg = np.gradient(fp, axis=0)
                k_ = len(s)
                for q, x in enumerate(pts):
                    p, Q, dvec, S = self.field_at(sol, x)
                    j = int(np.argmin(np.abs(full - s[q])))
                    t_ = tg[j] / (np.linalg.norm(tg[j]) or 1.0)
                    sgn = np.sign(np.dot(dvec, t_)) or 1.0
                    G[r0 + q] = p
                    G[r0 + k_ + q] = -1j * w * RHO0 * sgn * Q / S
        return G
