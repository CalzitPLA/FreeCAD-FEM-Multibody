# SPDX-License-Identifier: LGPL-2.1-or-later
"""Write one CalculiX input deck for an assembly of separately meshed parts.

Supported members of the analysis (all are the standard FEM objects, except
the bolt):

* one FEM mesh per part, solid elements (C3D4/10, C3D8/20, C3D6/15)
* solid materials, assigned per part by reference (or one without references)
* Fixed, Displacement, Force, Pressure, SelfWeight
* Tie (bonded faces), Contact (frictionless or with friction)
* Multibody bolt (solid bolt tied to the parts, optional preload)

Bolt model
----------
A bolt is meshed as a solid (structured C3D8I/C3D6 mesh of nut, shank and
head, see solidbolt.py).  Normal bolts: the faces of head and nut are tied
(*TIE) to the flat faces they bear on, within the head diameter; the shank
passes through the holes without touching them.  The preload uses CalculiX'
own *PRE-TENSION SECTION across the middle of the shank: a force in the first
step, locked in the following steps.  Pin-type bolts (only hole walls
selected): the shank fills the holes and is tied to the hole walls.
Bolt forces come from *SECTION PRINT cuts through the shank next to head and
nut (normal force, shear force, torque, bending moment).
"""

import json
import math
import os

import FreeCAD as App

from . import model as mdl
from .model import ModelError

FLOAT = "{:.13G}"


def fmt(*vals):
    return ", ".join(FLOAT.format(v) if isinstance(v, float) else str(v) for v in vals)


def write_ids(f, ids, per_line=10):
    ids = list(ids)
    for i in range(0, len(ids), per_line):
        f.write(", ".join(str(n) for n in ids[i:i + per_line]) + ",\n")


def unit(v):
    n = math.sqrt(sum(c * c for c in v))
    if n < 1e-14:
        raise ModelError("Zero-length vector")
    return [c / n for c in v]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def perpendicular(n):
    """A unit vector normal to n."""
    e = min(([1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]), key=lambda v: abs(dot(v, n)))
    return unit(cross(n, e))


class Bolt:
    """Geometry and numbering of one bolt connector."""

    def __init__(self, obj, model, name):
        import Part
        self.obj = obj
        self.name = name
        cyl, circ, planes = [], [], []
        for part, sub in model.refs(obj):
            shp = part.subshape(sub)
            if shp.ShapeType == "Face" and isinstance(shp.Surface, Part.Cylinder):
                cyl.append((part, sub, shp))
            elif shp.ShapeType == "Face" and isinstance(shp.Surface, Part.Plane):
                planes.append((part, sub, shp))
            elif shp.ShapeType == "Edge" and isinstance(shp.Curve, Part.Circle):
                circ.append((part, sub, shp))
            else:
                raise ModelError("Bolt '%s': %s.%s is neither a hole wall (cylinder), a hole edge "
                                 "(circle) nor a flat bearing face." % (obj.Label, part.label, sub))
        # the bolt axis: from a hole wall or a hole edge
        if cyl:
            g = cyl[0][2].Surface
            a, c0 = g.Axis, g.Center
            hole_r = min(c[2].Surface.Radius for c in cyl)
        elif circ:
            g = circ[0][2].Curve
            a, c0 = g.Axis, g.Center
            hole_r = min(c[2].Curve.Radius for c in circ)
        else:
            raise ModelError("Bolt '%s': select the hole wall or the hole edge as well; it defines "
                             "the bolt axis." % obj.Label)
        self.n = unit([a.x, a.y, a.z])
        c0 = [c0.x, c0.y, c0.z]
        self.axis_point = c0
        self.hole_r = hole_r
        d = obj.Diameter.getValueAs("mm").Value
        if d <= 0:
            d = 2.0 * hole_r
        self.d = d
        head = obj.HeadDiameter.getValueAs("mm").Value if hasattr(obj, "HeadDiameter") else 0.0
        self.head = head if head > 0 else 1.8 * d
        pts = []
        if planes:
            # bearing faces under head and nut: couple the area within the head diameter
            self.style = "bearing"
            for part, sub, shp in planes:
                nrm = shp.normalAt(*shp.Surface.parameter(shp.CenterOfMass))
                nrm = [nrm.x, nrm.y, nrm.z]
                if abs(dot(nrm, self.n)) < 0.99:
                    raise ModelError("Bolt '%s': bearing face %s.%s is not perpendicular to the "
                                     "bolt axis." % (obj.Label, part.label, sub))
                p0 = shp.CenterOfMass
                tpar = dot([p0.x - c0[0], p0.y - c0[1], p0.z - c0[2]], nrm) / dot(self.n, nrm)
                pts.append((part, sub, [c + tpar * n for c, n in zip(c0, self.n)]))
        else:
            # pin style: the hole walls themselves are coupled
            self.style = "pin"
            if not cyl:
                raise ModelError("Bolt '%s': select the bearing faces (under head and nut) or the "
                                 "hole walls." % obj.Label)
            for part, sub, shp in cyl:
                com = shp.CenterOfMass
                tpar = dot([com.x - c0[0], com.y - c0[1], com.z - c0[2]], self.n)
                pts.append((part, sub, [c + tpar * n for c, n in zip(c0, self.n)]))
        pts.sort(key=lambda t: dot(t[2], self.n))
        # faces of one part at the same axial position (e.g. a hole split into
        # two half-cylinders) form one side of the bolt
        groups = []
        for part, sub, p in pts:
            g = groups[-1] if groups else None
            if g and g[0] is part and abs(dot(p, self.n) - dot(g[2], self.n)) < 1e-3:
                g[1].append(sub)
            else:
                groups.append([part, [sub], list(p)])
        radius = self.head / 2.0 if self.style == "bearing" else None
        self.points = [(g[0], g[1], g[2], radius) for g in groups]
        if len(self.points) < 2:
            raise ModelError("Bolt '%s' needs faces at two or more positions along its axis "
                             "(under the head and under the nut)." % obj.Label)
        for (p1, _, a1, _), (p2, _, b1, _) in zip(self.points, self.points[1:]):
            if dot([y - x for x, y in zip(a1, b1)], self.n) < 1e-6:
                raise ModelError("Bolt '%s': two faces lie at the same axial position (%s, %s)."
                                 % (obj.Label, p1.label, p2.label))
        span = dot(self.points[-1][2], self.n) - dot(self.points[0][2], self.n)
        if self.style == "pin":
            # axial extent of every side's hole walls (from the face vertices)
            self.side_ranges = []
            for part, subs, _, _ in self.points:
                ss = [dot([v.X - c0[0], v.Y - c0[1], v.Z - c0[2]], self.n)
                      for x in subs for v in part.subshape(x).Vertexes]
                self.side_ranges.append((min(ss), max(ss)))
            self.axial_range = (min(r[0] for r in self.side_ranges),
                                max(r[1] for r in self.side_ranges))
        elif len(self.points) > 2:
            model.warnings.append("Bolt '%s': only the outermost bearing faces are used (%s, %s)."
                                  % (obj.Label, self.points[0][0].label, self.points[-1][0].label))
            self.points = [self.points[0], self.points[-1]]
        self.t1 = perpendicular(self.n)
        self.t2 = cross(self.n, self.t1)
        self.length = span
        self.E = obj.YoungsModulus.getValueAs("MPa").Value
        self.nu = float(obj.PoissonRatio)
        self.rho = obj.Density.getValueAs("t/mm^3").Value
        self.preload = obj.Preload.getValueAs("N").Value
        if self.style == "pin" and self.preload > 0:
            model.warnings.append("Bolt '%s': a pin-type bolt (hole walls only) takes no preload; "
                                  "select the faces under head and nut for a preloaded bolt."
                                  % obj.Label)
            self.preload = 0.0

    def build(self, nstart, estart):
        """Generate the solid bolt mesh; returns the next free node/element ids."""
        from . import solidbolt
        self.mesh, self.surf, self.mesh_info, n, e = solidbolt.bolt_mesh(self, nstart, estart)
        self.pf = n
        return n + 1, e

    @property
    def area(self):
        return math.pi * self.d ** 2 / 4.0

    @property
    def section_modulus(self):
        return math.pi * self.d ** 3 / 32.0

    def info(self):
        return {
            "label": self.obj.Label, "name": self.name, "style": self.style, "d": self.d,
            "head": self.head, "E": self.E, "nu": self.nu, "preload": self.preload,
            "A": self.area, "W": self.section_modulus, "axis": self.n,
            "cuts": [("%s_%s" % (self.name, k)).upper() for k in ("cut0", "cut1") if k in self.surf],
            "pf": self.pf, "mesh": self.mesh_info,
            "sides": [(p.label, s, r) for p, s, _, r in self.points],
        }


class CcxWriter:
    def __init__(self, analysis, solver, workdir, jobname="multibody"):
        self.analysis = analysis
        self.solver = solver
        self.workdir = workdir
        self.jobname = jobname
        self.model = mdl.Model(analysis, workdir)
        self.info = {"parts": [], "bolts": [], "reactions": [], "warnings": []}

    @property
    def warnings(self):
        return self.model.warnings

    # ================================================================ main
    def write(self):
        m = self.model
        s = self.solver
        self.atype = s.AnalysisType
        if self.atype not in ("static", "frequency", "buckling"):
            raise ModelError("Analysis type '%s' is not supported by the multibody solver "
                             "(use static, frequency or buckling)." % self.atype)
        self.nlgeom = getattr(s, "GeometricalNonlinearity", "linear") == "nonlinear"
        self.contacts = m.of_type(mdl.CONTACT)
        self.ties = m.of_type(mdl.TIE)
        if self.contacts and self.atype != "static":
            m.warnings.append("Contact pairs are treated as bonded (tied) in a %s analysis."
                              % self.atype)
        used = {p.name for p in m.parts}
        self.bolts = []
        n, e = m.max_node + 1, m.max_elem + 1
        for b in m.of_type(mdl.BOLT):
            bolt = Bolt(b, m, mdl.clean_name("B_" + b.Label, used))
            n, e = bolt.build(n, e)
            self.bolts.append(bolt)
        if not (m.of_type(mdl.FIXED) or m.of_type(mdl.DISPLACEMENT)):
            m.warnings.append("No Fixed or Displacement constraint: the model may be free to move.")
        path = os.path.join(self.workdir, self.jobname + ".inp")
        with open(path, "w") as f:
            self._header(f)
            self._mesh(f)
            self._materials(f)
            self._sets(f)
            self._ties_contacts(f)
            self._bolts(f)
            self._steps(f)
        self.info["warnings"] = list(m.warnings)
        self.info["analysis_type"] = self.atype
        self.info["parts"] = [
            {"label": p.label, "name": p.name, "mesh": p.mesh.Label, "nodes": len(p.nodes),
             "elements": p.element_count, "type": p.elem_type,
             "material": p.material.obj.Label if p.material else "per solid"}
            for p in m.parts]
        self.info["bolts"] = [b.info() for b in self.bolts]
        with open(os.path.join(self.workdir, self.jobname + ".json"), "w") as f:
            json.dump(self.info, f, indent=1)
        return path

    # ============================================================ sections
    def _header(self, f):
        m = self.model
        f.write("** Multibody FEM (FreeCAD) -- one CalculiX deck for an assembly\n")
        f.write("** analysis: %s, type: %s\n" % (self.analysis.Label, self.solver.AnalysisType))
        for p in m.parts:
            f.write("** part %-12s %-30s mesh %-20s nodes %6d..%6d  elements %6d..%6d\n" % (
                p.name, p.label, p.mesh.Label, p.node_offset + 1, p.node_offset + p.max_node,
                p.elem_offset + 1, p.elem_offset + p.max_elem))
        f.write("*HEADING\nMultibody FEM: %s\n" % self.analysis.Label)

    def _mesh(self, f):
        m = self.model
        f.write("**\n** ===== nodes and elements, one block per part\n")
        for p in m.parts:
            f.write("*NODE, NSET=N_%s\n" % p.name)
            for nid in sorted(p.nodes):
                x, y, z = p.nodes[nid]
                f.write("%d, %s\n" % (nid + p.node_offset, fmt(x, y, z)))
        for p in m.parts:
            for etype, blk in p.blocks:
                f.write("*ELEMENT, TYPE=%s, ELSET=P_%s\n" % (etype, p.name))
                for eid, nodes in blk:
                    vals = [eid + p.elem_offset] + [n + p.node_offset for n in nodes]
                    # at most 16 entries per line
                    for i in range(0, len(vals), 15):
                        chunk = vals[i:i + 15]
                        end = ",\n" if i + 15 < len(vals) else "\n"
                        f.write(", ".join(str(v) for v in chunk) + end)
        if self.bolts:
            f.write("*NODE, NSET=MB_BOLTNODES\n")
            for b in self.bolts:
                for nid, xyz in sorted(b.mesh.nodes.items()):
                    f.write("%d, %s\n" % (nid, fmt(*[float(c) for c in xyz])))
            for b in self.bolts:
                for typ in ("C3D8I", "C3D6"):
                    els = [(e, ns) for e, t, ns in b.mesh.elements if t == typ]
                    if els:
                        f.write("*ELEMENT, TYPE=%s, ELSET=%s\n" % (typ, b.name))
                        for e, ns in els:
                            f.write("%d, %s\n" % (e, ", ".join(str(x) for x in ns)))
        f.write("*ELSET, ELSET=EALL\n")
        for p in m.parts:
            f.write("P_%s,\n" % p.name)
        for b in self.bolts:
            f.write("%s,\n" % b.name)

    def _materials(self, f):
        m = self.model
        need_rho = self.atype == "frequency" or bool(m.of_type(mdl.SELFWEIGHT))
        f.write("**\n** ===== materials and sections\n")
        for mat in m.materials:
            f.write("*MATERIAL, NAME=%s\n*ELASTIC\n%s\n" % (mat.name, fmt(mat.E, mat.nu)))
            if mat.rho is not None:
                f.write("*DENSITY\n%s\n" % fmt(mat.rho))
            elif need_rho:
                raise ModelError("Material '%s' has no density (needed for %s)." % (
                    mat.obj.Label, "gravity" if self.atype != "frequency" else "frequencies"))
        for p in m.parts:
            if p.material is not None:
                f.write("*SOLID SECTION, ELSET=P_%s, MATERIAL=%s\n" % (p.name, p.material.name))
            else:
                for mat_obj, elems in p.elem_materials.items():
                    es = "P_%s_%s" % (p.name, mat_obj.name)
                    f.write("*ELSET, ELSET=%s\n" % es)
                    write_ids(f, [p.gelem(e) for e in elems])
                    f.write("*SOLID SECTION, ELSET=%s, MATERIAL=%s\n" % (es, mat_obj.name))
        for b in self.bolts:
            f.write("*MATERIAL, NAME=%s\n*ELASTIC\n%s\n*DENSITY\n%s\n" % (
                "M" + b.name, fmt(b.E, b.nu), fmt(b.rho)))
            f.write("*SOLID SECTION, ELSET=%s, MATERIAL=%s\n" % (b.name, "M" + b.name))

    # ================================================================ sets
    def _sets(self, f):
        m = self.model
        f.write("**\n** ===== node sets and loads of the constraints\n")
        self.fixed_sets = []      # (setname, obj)
        self.disp_sets = []       # (setname, obj, [(dof, value)])
        self.spc_nodes = set()
        for o in m.of_type(mdl.FIXED):
            nodes = sorted({n for p, s in m.refs(o) for n in p.nodes_of(s)})
            name = "FIX_" + mdl.clean_name(o.Name, set())
            self._nset(f, name, nodes, o)
            self.fixed_sets.append((name, o))
            self.spc_nodes.update(nodes)
        for o in m.of_type(mdl.DISPLACEMENT):
            nodes = sorted({n for p, s in m.refs(o) for n in p.nodes_of(s)})
            name = "DISP_" + mdl.clean_name(o.Name, set())
            dofs = []
            for k, ax in enumerate("xyz"):
                if not getattr(o, ax + "Free"):
                    dofs.append((k + 1, getattr(o, ax + "Displacement").getValueAs("mm").Value))
            if not dofs:
                m.warnings.append("Displacement '%s' leaves all directions free; ignored." % o.Label)
                continue
            self._nset(f, name, nodes, o)
            self.disp_sets.append((name, o, dofs))
            self.spc_nodes.update(nodes)
        # concentrated forces: node -> [fx, fy, fz]
        self.cloads = {}
        for o in m.of_type(mdl.FORCE):
            self._force(o)
        self.dloads = []          # (elem, faceno, p) for pressure
        for o in m.of_type(mdl.PRESSURE):
            p_val = o.Pressure.getValueAs("MPa").Value * (-1.0 if o.Reversed else 1.0)
            for part, sub in m.refs(o):
                faces = part.faces_of(sub)
                if not faces:
                    raise ModelError("Pressure '%s': no element faces found on %s.%s."
                                     % (o.Label, part.label, sub))
                self.dloads += [(e, fn, p_val) for e, fn in faces]

    def _nset(self, f, name, nodes, obj):
        if not nodes:
            raise ModelError("'%s' found no mesh nodes on its references." % obj.Label)
        f.write("*NSET, NSET=%s\n" % name)
        write_ids(f, nodes)

    def _force(self, o):
        """Distribute a total force over the referenced vertices, edges or faces."""
        from femmesh import meshtools
        m = self.model
        F = o.Force.getValueAs("N").Value
        d = o.DirectionVector
        refs = m.refs(o)
        kinds = {p.subshape(s).ShapeType for p, s in refs}
        if len(kinds) != 1:
            raise ModelError("Force '%s' mixes %s; use one kind of geometry per force."
                             % (o.Label, ", ".join(sorted(kinds))))
        kind = kinds.pop()
        if kind == "Vertex":
            per = F / len(refs)
            for p, s in refs:
                nodes = p.nodes_of(s)
                if len(nodes) != 1:
                    raise ModelError("Force '%s': no mesh node at %s.%s." % (o.Label, p.label, s))
                self._add_load(nodes[0], per, d)
            return
        measure = (lambda sh: sh.Area) if kind == "Face" else (lambda sh: sh.Length)
        total = sum(measure(p.subshape(s)) for p, s in refs)

        class _Frc:   # stand-in so FEM's distribution routines see one part only
            def __init__(self, name, refs, force):
                self.Name = name
                self.References = refs
                self.Force = App.Units.Quantity("%.17g N" % force)

        by_part = {}
        for p, s in refs:
            by_part.setdefault(p, []).append(s)
        for p, subs in by_part.items():
            share = F * sum(measure(p.subshape(s)) for s in subs) / total
            stand = _Frc(o.Name, [(p.obj, tuple(subs))], share)
            fm = p.femmesh
            table = meshtools.get_femelement_table(fm)
            if kind == "Face":
                rows = meshtools.get_force_obj_face_nodeload_table(fm, table, fm.Nodes, stand)
            else:
                rows = meshtools.get_force_obj_edge_nodeload_table(fm, table, fm.Nodes, stand)
            for _, nodeloads in rows:
                for n, val in nodeloads.items():
                    self._add_load(p.gnode(n), float(val), d)

    def _add_load(self, node, val, d):
        v = self.cloads.setdefault(node, [0.0, 0.0, 0.0])
        v[0] += val * d.x
        v[1] += val * d.y
        v[2] += val * d.z

    # ======================================================= ties/contacts
    def _surface(self, f, name, part, sub, owner):
        faces = part.faces_of(sub)
        if not faces:
            raise ModelError("'%s': no element faces found on %s.%s (is the face meshed?)."
                             % (owner.Label, part.label, sub))
        f.write("*SURFACE, NAME=%s, TYPE=ELEMENT\n" % name)
        for e, fn in faces:
            f.write("%d, S%d\n" % (e, fn))
        return faces

    def _pair(self, o):
        refs = self.model.refs(o)
        if len(refs) != 2:
            raise ModelError("'%s' needs exactly two faces (first = slave/dependent, second = "
                             "master/independent); it has %d." % (o.Label, len(refs)))
        return refs

    def _ties_contacts(self, f):
        m = self.model
        self.tie_slave_nodes = set()
        self.contact_nodes = set()
        as_ties = list(self.ties) + (list(self.contacts) if self.atype != "static" else [])
        if not (as_ties or self.contacts):
            return
        f.write("**\n** ===== ties (bonded faces) and contacts\n")
        for o in as_ties:
            (ps, ss), (pm, sm) = self._pair(o)
            nm = mdl.clean_name(o.Name, set())
            self._surface(f, "TS_" + nm, ps, ss, o)
            self._surface(f, "TM_" + nm, pm, sm, o)
            self.tie_slave_nodes.update(ps.nodes_of(ss))
            tol = o.Tolerance.getValueAs("mm").Value if hasattr(o, "Tolerance") else 0.0
            if tol <= 0:
                tol = 0.25 * self._typical_size(ps, ss)
            adjust = getattr(o, "Adjust", True)
            if not isinstance(adjust, bool):    # contact objects have a length "Adjust"
                adjust = True
            f.write("*TIE, NAME=T_%s, POSITION TOLERANCE=%s%s\nTS_%s, TM_%s\n" % (
                nm, fmt(tol), "" if adjust else ", ADJUST=NO", nm, nm))
        if self.atype != "static":
            return
        for o in self.contacts:
            (ps, ss), (pm, sm) = self._pair(o)
            self.contact_nodes.update(ps.nodes_of(ss))
            self.contact_nodes.update(pm.nodes_of(sm))
            nm = mdl.clean_name(o.Name, set())
            self._surface(f, "CS_" + nm, ps, ss, o)
            self._surface(f, "CM_" + nm, pm, sm, o)
            adj = ""
            if o.Adjust.Value > 0:
                adj = ", ADJUST=%s" % fmt(o.Adjust.getValueAs("mm").Value)
            f.write("*CONTACT PAIR, INTERACTION=I_%s, TYPE=SURFACE TO SURFACE%s\nCS_%s, CM_%s\n"
                    % (nm, adj, nm, nm))
            f.write("*SURFACE INTERACTION, NAME=I_%s\n" % nm)
            beh = getattr(o, "SurfaceBehavior", "Linear")
            slope = o.Slope.getValueAs("MPa/mm").Value
            if beh == "Hard":
                f.write("*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=HARD\n")
            elif beh == "Tied":
                f.write("*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=TIED\n%s\n" % fmt(slope))
            else:
                f.write("*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=LINEAR\n%s\n" % fmt(slope))
            if o.Friction or beh == "Tied":
                mu = o.FrictionCoefficient if o.Friction else 0.0
                f.write("*FRICTION\n%s\n" % fmt(float(mu), o.StickSlope.getValueAs("MPa/mm").Value))

    def _typical_size(self, part, sub):
        fm = part.femmesh
        nodes = part.nodes
        faces = part.faces_of(sub)[:50]
        if not faces:
            return 1.0
        sizes = []
        for e, _ in faces:
            ns = fm.getElementNodes(e - part.elem_offset)[:4]
            pts = [nodes[n] for n in ns]
            sizes.append(max(math.dist(a, b) for a in pts for b in pts))
        return sum(sizes) / len(sizes)

    # =============================================================== bolts
    def _bolts(self, f):
        if not self.bolts:
            return
        f.write("**\n** ===== bolts: solid nut/shank/head, tied to the parts\n")
        for b in self.bolts:
            for key, faces in b.surf.items():
                f.write("*SURFACE, NAME=%s_%s, TYPE=ELEMENT\n" % (b.name, key.upper()))
                for e, face in faces:
                    f.write("%d, %s\n" % (e, face))
            for i, (part, subs, point, radius) in enumerate(b.points):
                plate = "%s_PL%d" % (b.name, i)
                f.write("*SURFACE, NAME=%s, TYPE=ELEMENT\n" % plate)
                n_faces = 0
                for sub in subs:
                    for e, fn in part.faces_of(sub):
                        f.write("%d, S%d\n" % (e, fn))
                        n_faces += 1
                if not n_faces:
                    raise ModelError("Bolt '%s': no mesh faces on %s.%s."
                                     % (b.obj.Label, part.label, "+".join(subs)))
                if b.style == "bearing":
                    master = "%s_BEAR%d" % (b.name, 0 if i == 0 else 1)
                    tol = 0.05 * b.d
                else:
                    master = "%s_PIN%d" % (b.name, i)
                    tol = 0.12 * b.hole_r
                f.write("*TIE, NAME=T%s_%d, POSITION TOLERANCE=%s, ADJUST=NO\n%s, %s\n"
                        % (b.name, i, fmt(tol), plate, master))
            if b.preload > 0 and self.atype == "static":
                f.write("*NODE, NSET=%s_PF\n%d, %s\n" % (b.name, b.pf, fmt(*[float(c) for c in b.points[0][2]])))
                f.write("*PRE-TENSION SECTION, SURFACE=%s_PRET, NODE=%d\n%s\n"
                        % (b.name, b.pf, fmt(*[float(c) for c in b.n])))

    @staticmethod
    def _eq(f, terms):
        f.write("%d\n" % len(terms))
        line = []
        for k, (n, dof, c) in enumerate(terms):
            line.append("%d, %d, %s" % (n, dof, FLOAT.format(c)))
            if len(line) == 4 or k == len(terms) - 1:   # max 12 entries per line
                f.write(", ".join(line) + "\n")
                line = []

    # =============================================================== steps
    def _step_head(self, f, nonlinear, title):
        s = self.solver
        f.write("**\n** ===== step: %s\n" % title)
        opts = ""
        if self.nlgeom:
            opts += ", NLGEOM"
        if nonlinear and s.IncrementsMaximum > 0:
            opts += ", INC=%d" % s.IncrementsMaximum
        f.write("*STEP%s\n" % opts)

    def _solver_opt(self):
        t = getattr(self.solver, "MatrixSolverType", "default")
        names = {"spooles": "SPOOLES", "iterativescaling": "ITERATIVE SCALING",
                 "iterativecholesky": "ITERATIVE CHOLESKY", "pastix": "PASTIX", "pardiso": "PARDISO"}
        return (", SOLVER=" + names[t]) if t in names else ""

    def _static(self, f, nonlinear):
        s = self.solver
        f.write("*STATIC%s\n" % self._solver_opt())
        if nonlinear:
            f.write("%s\n" % fmt(s.TimeInitialIncrement.getValueAs("s").Value,
                                 s.TimePeriod.getValueAs("s").Value,
                                 s.TimeMinimumIncrement.getValueAs("s").Value,
                                 s.TimeMaximumIncrement.getValueAs("s").Value))

    def _boundaries(self, f, zero_disp=False):
        if not (self.fixed_sets or self.disp_sets):
            return
        f.write("*BOUNDARY\n")
        for name, _ in self.fixed_sets:
            f.write("%s, 1, 3\n" % name)
        for name, _, dofs in self.disp_sets:
            for dof, val in dofs:
                f.write("%s, %d, %d, %s\n" % (name, dof, dof, fmt(0.0 if zero_disp else val)))

    def _loads(self, f):
        if self.cloads:
            f.write("*CLOAD\n")
            for n in sorted(self.cloads):
                for k, v in enumerate(self.cloads[n]):
                    if abs(v) > 0:
                        f.write("%d, %d, %s\n" % (n, k + 1, fmt(v)))
        if self.dloads:
            f.write("*DLOAD\n")
            for e, fn, p in self.dloads:
                f.write("%d, P%d, %s\n" % (e, fn, fmt(p)))
        for o in self.model.of_type(mdl.SELFWEIGHT):
            g = o.GravityAcceleration.getValueAs("mm/s^2").Value
            d = o.GravityDirection
            f.write("*DLOAD\nEALL, GRAV, %s\n" % fmt(g, d.x, d.y, d.z))

    def _output(self, f, step_kind):
        contact = self.contacts and self.atype == "static"
        # results of the last increment of every step only (CalculiX always stores
        # those), unless the user asks for every N-th increment
        n = int(getattr(self.solver, "OutputFrequency", 1) or 1)
        freq = ", FREQUENCY=%d" % (n if n > 1 else 100000) if step_kind == "static" else ""
        f.write("*NODE FILE%s\n%s\n" % (freq, "U" if step_kind == "frequency" else "U, RF"))
        f.write("*EL FILE\nS, E\n")
        if contact:
            f.write("*CONTACT FILE\nCDIS, CSTR\n")
        if step_kind != "frequency":
            for name, o in self.fixed_sets:
                f.write("*NODE PRINT, NSET=%s, TOTALS=ONLY\nRF\n" % name)
            for name, o, _ in self.disp_sets:
                f.write("*NODE PRINT, NSET=%s, TOTALS=ONLY\nRF\n" % name)
            self.info["reactions"] = [[n, o.Label, [1, 2, 3]] for n, o in self.fixed_sets] + \
                                     [[n, o.Label, [d for d, _ in dofs]] for n, o, dofs in self.disp_sets]
        for b in (self.bolts if step_kind == "static" else []):   # forces of mode shapes mean nothing
            for k, cut in enumerate(b.info()["cuts"]):
                f.write("*SECTION PRINT, SURFACE=%s, NAME=SP%s%d\nSOF, SOM\n" % (cut, b.name[-10:], k))

    def _steps(self, f):
        s = self.solver
        contact = bool(self.contacts) and self.atype == "static"
        preload = [b for b in self.bolts if b.preload > 0] if self.atype == "static" else []
        if self.atype != "static" and any(b.preload > 0 for b in self.bolts):
            self.model.warnings.append("Bolt preload is ignored in a %s analysis." % self.atype)
        nonlinear = self.nlgeom or contact or bool(preload) or \
            getattr(s, "MaterialNonlinearity", "linear") == "nonlinear"
        self.info["steps"] = []
        if preload:
            self._step_head(f, nonlinear, "bolt preload")
            self._static(f, nonlinear)
            self._boundaries(f, zero_disp=True)
            f.write("*CLOAD\n")
            for b in preload:
                f.write("%d, 1, %s\n" % (b.pf, fmt(b.preload)))
            self._output(f, "static")
            f.write("*END STEP\n")
            self.info["steps"].append("preload")
        self._step_head(f, nonlinear, "loads")
        if self.atype == "static":
            self._static(f, nonlinear)
        elif self.atype == "frequency":
            f.write("*FREQUENCY%s\n%s\n" % (self._solver_opt(), fmt(
                s.EigenmodesCount, s.EigenmodeLowLimit.getValueAs("Hz").Value,
                s.EigenmodeHighLimit.getValueAs("Hz").Value)))
        else:
            f.write("*BUCKLE%s\n%s\n" % (self._solver_opt(), fmt(
                s.BucklingFactors, float(getattr(s, "BucklingAccuracy", 0.01)))))
        if preload:
            f.write("*BOUNDARY, FIXED\n")
            for b in preload:
                f.write("%d, 1, 1\n" % b.pf)
        self._boundaries(f)
        if self.atype != "frequency":
            self._loads(f)
        self._output(f, self.atype)
        f.write("*END STEP\n")
        self.info["steps"].append(self.atype)
