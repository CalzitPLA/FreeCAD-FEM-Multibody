# SPDX-License-Identifier: LGPL-2.1-or-later
"""Structured solid mesh of a bolt (nut, shank, head) in its local frame.

    x = P0 + s n + r (cos(theta) t1 + sin(theta) t2)

Rings: centre, 0.5 r_s, r_s (shank radius), and for head and nut also
(r_s + R_h)/2 and R_h.  Core: C3D6 wedges, rings: C3D8I hexahedra.
Element faces (CalculiX numbering, nodes of station k first):
    C3D8: S1 bottom (s_k), S2 top (s_k+1), S4 outer cylinder
    C3D6: S1 bottom, S2 top
"""

import math

N_THETA = 12


def _area_factor(n):
    """Radius factor that gives a regular n-gon the area of the circle."""
    return math.sqrt(math.pi / (0.5 * n * math.sin(2 * math.pi / n)))


class SolidBoltMesh:
    def __init__(self, origin, n, t1, t2):
        self.o, self.n, self.t1, self.t2 = origin, n, t1, t2
        self.nodes = {}       # id -> (x, y, z)
        self.elements = []    # (id, type, [nodes])
        self.layers = []      # per layer: [(eid, type, ring)]
        self.stations = []

    def point(self, s, r, th):
        c, si = math.cos(th), math.sin(th)
        return tuple(self.o[k] + s * self.n[k] + r * (c * self.t1[k] + si * self.t2[k]) for k in range(3))

    def build(self, stations, radii_of_station, nstart, estart):
        """stations: axial positions; radii_of_station(k) -> list of ring radii
        (ring 0 = centre, excluded).  Layers between stations k, k+1 use the
        rings common to both stations."""
        nid = [nstart]
        eid = [estart]
        ids = {}
        th = [2 * math.pi * m / N_THETA for m in range(N_THETA)]

        def node(k, j, m):
            key = (k, j, 0 if j == 0 else m % N_THETA)
            if key not in ids:
                r = 0.0 if j == 0 else radii_of_station(k)[j - 1]
                ids[key] = nid[0]
                self.nodes[nid[0]] = self.point(stations[k], r, th[key[2]])
                nid[0] += 1
            return ids[key]

        self.stations = list(stations)
        for k in range(len(stations) - 1):
            nr = min(len(radii_of_station(k)), len(radii_of_station(k + 1)))
            layer = []
            for m in range(N_THETA):
                # core wedge
                b = [node(k, 0, m), node(k, 1, m), node(k, 1, m + 1)]
                t = [node(k + 1, 0, m), node(k + 1, 1, m), node(k + 1, 1, m + 1)]
                self.elements.append((eid[0], "C3D6", b + t))
                layer.append((eid[0], "C3D6", 0))
                eid[0] += 1
                for j in range(1, nr):
                    b = [node(k, j, m), node(k, j + 1, m), node(k, j + 1, m + 1), node(k, j, m + 1)]
                    t = [node(k + 1, j, m), node(k + 1, j + 1, m), node(k + 1, j + 1, m + 1),
                         node(k + 1, j, m + 1)]
                    self.elements.append((eid[0], "C3D8I", b + t))
                    layer.append((eid[0], "C3D8I", j))
                    eid[0] += 1
            self.layers.append(layer)
        return nid[0], eid[0]

    def faces(self, layer, face, rings=None):
        """[(eid, 'S1'|'S2'|'S4')] of one layer, optionally only some rings."""
        out = []
        for e, typ, ring in self.layers[layer]:
            if rings is not None and ring not in rings:
                continue
            if face == "S4" and typ != "C3D8I":
                continue
            out.append((e, face))
        return out


def bolt_mesh(bolt, nstart, estart):
    """Mesh a Bolt (ccxwriter.Bolt) and return the mesh plus named surfaces.

    bearing style: nut below side 0, shank side 0 .. side -1, head beyond the
    last side; the nut and head faces that bear on the parts are surfaces
    "bear0" and "bear1".  pin style: shank with the hole radius over the axial
    range of the hole walls; surface "pin<i>" covers side i.
    """
    d = bolt.d
    f = _area_factor(N_THETA)
    p_first, p_last = bolt.points[0][2], bolt.points[-1][2]
    L = math.dist(p_first, p_last)
    if bolt.style == "bearing":
        rs = d / 2.0 * f
        rh = max(bolt.head / 2.0, d / 2.0 * 1.2) * f
        hn, hh = 0.8 * d, 0.7 * d
        ns = min(max(2 * int(math.ceil(L / (1.5 * d))), 4), 16)
        shank = [L * i / ns for i in range(ns + 1)]
        stations = [-hn, -hn / 2.0] + shank + [L + hh / 2.0, L + hh]
        k0, k1 = 2, 2 + ns                      # station indices of s=0 and s=L
        shank_r = [0.5 * rs, rs]
        full_r = [0.5 * rs, rs, 0.5 * (rs + rh), rh]

        def radii(k):
            return full_r if (k <= k0 or k >= k1) else shank_r
        mesh = SolidBoltMesh(p_first, bolt.n, bolt.t1, bolt.t2)
        n, e = mesh.build(stations, radii, nstart, estart)
        surf = {
            "bear0": mesh.faces(k0 - 1, "S2", rings=(2, 3)),     # nut face at s = 0
            "bear1": mesh.faces(k1, "S1", rings=(2, 3)),         # head face at s = L
            "pret": mesh.faces(k0 + ns // 2 - 1, "S2", rings=(0, 1)),
            "cut0": mesh.faces(k0, "S2", rings=(0, 1)),          # first station inside
            "cut1": mesh.faces(k1 - 2, "S2", rings=(0, 1)),      # last station inside
        }
        info = {"shank_radius": rs, "head_radius": rh, "length": L, "layers": ns}
    else:
        rs = bolt.hole_r * f
        s_lo, s_hi = bolt.axial_range
        L = s_hi - s_lo
        ns = min(max(2 * int(math.ceil(L / (0.5 * d))), 4), 40)
        stations = [s_lo + L * i / ns for i in range(ns + 1)]
        origin = [c + 0.0 for c in bolt.axis_point]
        mesh = SolidBoltMesh(origin, bolt.n, bolt.t1, bolt.t2)
        n, e = mesh.build(stations, lambda k: [0.5 * rs, rs], nstart, estart)
        surf = {}
        mids = []
        inner = set()      # boundaries between neighbouring parts (shear planes)
        for (lo1, hi1), (lo2, hi2) in zip(bolt.side_ranges, bolt.side_ranges[1:]):
            inner.add(round(0.5 * (hi1 + lo2), 9))
        for i, (lo, hi) in enumerate(bolt.side_ranges):
            layers = [k for k in range(ns) if stations[k] >= lo - 1e-9 and stations[k + 1] <= hi + 1e-9]
            # leave the layer next to a shear plane untied: otherwise both parts are
            # tied to the same ring of shank nodes and the cut misses the force
            layers = [k for k in layers
                      if not any(abs(stations[k] - x) < 1e-6 or abs(stations[k + 1] - x) < 1e-6
                                 for x in inner)]
            if not layers:
                raise ValueError("bolt side %d is too thin for the shank layers" % i)
            surf["pin%d" % i] = [x for k in layers for x in mesh.faces(k, "S4", rings=(1,))]
            mids.append(0.5 * (lo + hi))
        # cut between the first two sides: station nearest to the middle
        target = 0.5 * (bolt.side_ranges[0][1] + bolt.side_ranges[1][0])
        kc = min(range(1, ns), key=lambda k: abs(stations[k] - target))
        surf["cut0"] = mesh.faces(kc - 1, "S2", rings=(0, 1))
        info = {"shank_radius": rs, "length": L, "layers": ns}
    return mesh, surf, info, n, e
