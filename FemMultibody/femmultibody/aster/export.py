# SPDX-License-Identifier: LGPL-2.1-or-later
"""FreeCAD side of the pipeline: write a study directory from an analysis.

The same analysis that the multibody CalculiX solver runs is described in a
solver-neutral ``study.json``: parts (geometry as BREP), the groups every
load, support and connection acts on (with a probe point so that SALOME can
find the same face again), materials and settings.  Optionally the FreeCAD
meshes are written as well (``mesh_data.json``) for the route without SALOME.
"""

import json
import math
import os
import shutil

import FreeCAD as App

from .. import model as mdl
from ..model import ModelError

STUDY = "study.json"


def _probe(shape):
    """A point that lies on the sub-shape (not only its centre of mass)."""
    st = shape.ShapeType
    if st == "Vertex":
        return shape.Point
    if st == "Edge":
        return shape.valueAt(0.5 * (shape.FirstParameter + shape.LastParameter))
    if st == "Face":
        com = shape.CenterOfMass
        u, v = shape.Surface.parameter(com)
        p = shape.Surface.value(u, v)
        if shape.isInside(p, 1e-6, True):
            return p
        # centre outside the face (e.g. a ring): use a mesh vertex of the face
        pts, tris = shape.tessellate(max(math.sqrt(shape.Area) / 10.0, 1e-3))
        if tris:
            i, j, k = tris[len(tris) // 2]
            q = (pts[i] + pts[j] + pts[k]) * (1.0 / 3.0)
            return shape.Surface.value(*shape.Surface.parameter(q))
        return com
    return shape.CenterOfMass if hasattr(shape, "CenterOfMass") else shape.BoundBox.Center


def _vec(v):
    return [float(v.x), float(v.y), float(v.z)]


class Exporter:
    def __init__(self, analysis, solver, studydir, mesher="salome"):
        self.analysis = analysis
        self.solver = solver
        self.dir = studydir
        self.mesher = mesher
        self.warnings = []
        self.groups = {}        # (part name, sub) -> group dict
        self.parts = []
        self.study = {}

    # --------------------------------------------------------------- parts
    def _collect_parts(self):
        meshes = [o for o in self.analysis.Group if mdl.is_part_mesh(o) and mdl.is_active(o)]
        if not meshes:
            raise ModelError("The analysis contains no mesh objects. Each part needs one "
                             "(the mesh size is reused by SALOME).")
        used = set()
        mats = [o for o in self.analysis.Group
                if mdl.type_of(o) == mdl.MATERIAL and mdl.is_active(o)]
        self.materials = []
        mused = set()
        for m in mats:
            mm = mdl.Material(m, mdl.clean_name("M_" + m.Label, mused))
            self.materials.append(mm)
        default = [m for m in self.materials if not m.obj.References]
        for k, m in enumerate(meshes):
            obj = m.Shape
            name = "P%d" % (k + 1)
            used.add(name)
            mat = [x for x in self.materials if any(r[0] == obj for r in x.obj.References)]
            if len(mat) > 1:
                raise ModelError("Part '%s' has several materials; the code_aster route needs "
                                 "one material per part." % obj.Label)
            if not mat:
                if len(default) != 1:
                    raise ModelError("Part '%s' has no material." % obj.Label)
                mat = default
            h = m.CharacteristicLengthMax.Value if hasattr(m, "CharacteristicLengthMax") else 0.0
            order = 2 if getattr(m, "ElementOrder", "2nd") == "2nd" else 1
            self.parts.append({"name": name, "label": obj.Label, "obj": obj, "mesh": m,
                               "material": mat[0].name, "size": h, "order": order})

    def _part_of(self, obj, owner):
        for p in self.parts:
            if p["obj"] == obj:
                return p
        raise ModelError("'%s' (used by '%s') is not a meshed part of the analysis."
                         % (obj.Label, owner.Label))

    def group(self, part, sub):
        """Group name for a sub-element; created on first use."""
        key = (part["name"], sub)
        if key not in self.groups:
            from femmesh import meshtools
            shp = meshtools.sub_shape_at_global_placement(part["obj"], sub)
            kind = shp.ShapeType.lower()
            prefix = {"face": "F", "edge": "E", "vertex": "V", "solid": "S"}[kind]
            name = "%s%d" % (prefix, len(self.groups) + 1)
            g = {"name": name, "part": part["name"], "sub": sub, "kind": kind,
                 "probe": _vec(_probe(shp)), "center": _vec(shp.CenterOfMass
                                                           if kind != "vertex" else shp.Point),
                 "measure": float(shp.Area if kind == "face" else
                                  shp.Length if kind == "edge" else 1.0)}
            self.groups[key] = g
        return self.groups[key]["name"]

    def refs(self, obj):
        out = []
        for o, subs in obj.References:
            p = self._part_of(o, obj)
            for s in subs:
                out.append((p, s))
        if not out:
            raise ModelError("'%s' has no references." % obj.Label)
        return out

    # ---------------------------------------------------------------- write
    def write(self):
        os.makedirs(self.dir, exist_ok=True)
        os.makedirs(os.path.join(self.dir, "parts"), exist_ok=True)
        self._collect_parts()
        s = self.solver
        atype = s.AnalysisType
        st = {
            "version": 1, "name": self.analysis.Label, "analysis_type": atype,
            "mesher": self.mesher, "units": "mm, N, MPa, t/mm3, s",
            "settings": {
                "nlgeom": getattr(s, "GeometricalNonlinearity", "linear") == "nonlinear",
                "modes": int(getattr(s, "EigenmodesCount", 10)),
                "increments": int(getattr(s, "LoadIncrements", 10)),
                "contact_algorithm": getattr(s, "ContactAlgorithm", "PENALISATION"),
            },
            "parts": [], "materials": [], "groups": [],
            "fixed": [], "displacements": [], "forces": [], "pressures": [],
            "gravity": None, "ties": [], "contacts": [], "bolts": [], "warnings": self.warnings,
        }
        for m in self.materials:
            st["materials"].append({"name": m.name, "label": m.obj.Label, "E": m.E, "nu": m.nu,
                                    "rho": m.rho})
        for p in self.parts:
            path = os.path.join("parts", p["name"] + ".brep")
            shp = p["obj"].Shape.copy()
            gp = p["obj"].getGlobalPlacement()
            if not gp.isSame(p["obj"].Placement, 1e-12):
                shp.Placement = gp * p["obj"].Placement.inverse() * shp.Placement
            shp.exportBrep(os.path.join(self.dir, path))
            bb = shp.BoundBox
            size = p["size"] if p["size"] > 0 else min(bb.XLength, bb.YLength, bb.ZLength) / 3
            st["parts"].append({"name": p["name"], "label": p["label"], "brep": path,
                                "size": size, "order": p["order"], "material": p["material"],
                                "volume": float(shp.Volume)})
        get = lambda t: [o for o in self.analysis.Group if mdl.type_of(o) == t and mdl.is_active(o)]
        for o in get(mdl.FIXED):
            st["fixed"].append({"label": o.Label,
                                "groups": [self.group(p, sub) for p, sub in self.refs(o)]})
        for o in get(mdl.DISPLACEMENT):
            dofs = {}
            for k, ax in enumerate("xyz"):
                if not getattr(o, ax + "Free"):
                    dofs["D" + ax.upper()] = getattr(o, ax + "Displacement").getValueAs("mm").Value
            if dofs:
                st["displacements"].append({"label": o.Label, "dofs": dofs,
                                            "groups": [self.group(p, sub) for p, sub in self.refs(o)]})
        for o in get(mdl.FORCE):
            refs = self.refs(o)
            gs = [self.group(p, sub) for p, sub in refs]
            kinds = {g["kind"] for g in self.groups.values() if g["name"] in gs}
            if len(kinds) != 1:
                raise ModelError("Force '%s' mixes vertices, edges and faces." % o.Label)
            d = o.DirectionVector
            F = o.Force.getValueAs("N").Value
            st["forces"].append({"label": o.Label, "groups": gs, "kind": kinds.pop(),
                                 "vector": [F * d.x, F * d.y, F * d.z],
                                 "measure": sum(g["measure"] for g in self.groups.values()
                                                if g["name"] in gs)})
        for o in get(mdl.PRESSURE):
            st["pressures"].append({"label": o.Label,
                                    "p": o.Pressure.getValueAs("MPa").Value * (-1 if o.Reversed else 1),
                                    "groups": [self.group(p, sub) for p, sub in self.refs(o)]})
        for o in get(mdl.SELFWEIGHT):
            d = o.GravityDirection
            st["gravity"] = {"g": o.GravityAcceleration.getValueAs("mm/s^2").Value,
                             "direction": [d.x, d.y, d.z]}
        for o in get(mdl.TIE):
            refs = self.refs(o)
            if len(refs) != 2:
                raise ModelError("Tie '%s' needs exactly two faces." % o.Label)
            (ps, ss), (pm, sm) = refs
            st["ties"].append({"label": o.Label, "slave": self.group(ps, ss), "slave_part": ps["name"],
                               "master": self.group(pm, sm), "master_part": pm["name"]})
        for o in get(mdl.CONTACT):
            refs = self.refs(o)
            if len(refs) != 2:
                raise ModelError("Contact '%s' needs exactly two faces." % o.Label)
            (ps, ss), (pm, sm) = refs
            st["contacts"].append({
                "label": o.Label, "slave": self.group(ps, ss), "slave_part": ps["name"],
                "master": self.group(pm, sm), "master_part": pm["name"],
                "friction": float(o.FrictionCoefficient) if o.Friction else 0.0,
                "penalty": o.Slope.getValueAs("MPa/mm").Value,
                "stick": o.StickSlope.getValueAs("MPa/mm").Value})
        for o in get(mdl.BOLT):
            st["bolts"].append(self._bolt(o, len(st["bolts"]) + 1))
        st["groups"] = sorted(self.groups.values(), key=lambda g: int(g["name"][1:]))
        if self.mesher == "freecad":
            self._mesh_data(st)
        with open(os.path.join(self.dir, STUDY), "w") as f:
            json.dump(st, f, indent=1)
        self.study = st
        return os.path.join(self.dir, STUDY)

    def _bolt(self, o, k):
        """Bolt sides and axis, using the CalculiX writer's geometry rules."""
        from ..ccxwriter import Bolt

        class _ModelShim:
            def __init__(self, ex):
                self.ex = ex
                self.warnings = ex.warnings
                self.shims = {}

            def refs(self, obj):
                out = []
                for p, sub in self.ex.refs(obj):
                    if p["name"] not in self.shims:          # one shim per part (identity
                        self.shims[p["name"]] = _PartShim(p)  # is used to group faces)
                    out.append((self.shims[p["name"]], sub))
                return out

        class _PartShim:
            def __init__(self, p):
                self.p = p
                self.label = p["label"]
                self.name = p["name"]

            def subshape(self, sub):
                from femmesh import meshtools
                return meshtools.sub_shape_at_global_placement(self.p["obj"], sub)

        b = Bolt(o, _ModelShim(self), "B%d" % k)
        sides = []
        for part, subs, point, radius in b.points:
            sides.append({"part": part.name, "point": [float(c) for c in point],
                          "radius": radius, "groups": [self.group(part.p, s) for s in subs]})
        return {"name": "B%d" % k, "label": o.Label, "d": b.d, "E": b.E, "nu": b.nu, "rho": b.rho,
                "style": b.style, "head": b.head,
                "preload": b.preload if self.solver.AnalysisType == "static" else 0.0,
                "axis": b.n, "t1": b.t1, "sides": sides}

    # ------------------------------------------------- FreeCAD mesh route
    def _mesh_data(self, st):
        """Nodes, cells and groups of all FreeCAD part meshes (for med_from_freecad)."""
        from femmesh import meshtools
        TYPES = {(3, 4): "tetra4", (3, 10): "tetra10", (3, 8): "hexa8", (3, 20): "hexa20",
                 (3, 6): "penta6", (3, 15): "penta15", (3, 5): "pyra5", (3, 13): "pyra13",
                 (2, 3): "tria3", (2, 6): "tria6", (2, 4): "quad4", (2, 8): "quad8",
                 (1, 2): "seg2", (1, 3): "seg3"}
        nodes, cells = [], {"3": [], "2": [], "1": []}
        cgroups = {"3": {}, "2": {}, "1": {}}
        ngroups = {}
        for p in self.parts:
            fm = p["mesh"].FemMesh
            nmap = {}
            for nid, v in sorted(fm.Nodes.items()):
                nodes.append([v.x, v.y, v.z])
                nmap[nid] = len(nodes)
            vol = []
            for e in fm.Volumes:
                ns = fm.getElementNodes(e)
                cells["3"].append([TYPES[(3, len(ns))], [nmap[n] for n in ns]])
                vol.append(len(cells["3"]) - 1)
            cgroups["3"][p["name"]] = vol
            for (pname, sub), g in self.groups.items():
                if pname != p["name"]:
                    continue
                shp = meshtools.sub_shape_at_global_placement(p["obj"], sub)
                if g["kind"] == "face":
                    ids = fm.getFacesByFace(shp)
                    idx = []
                    for e in ids:
                        ns = fm.getElementNodes(e)
                        cells["2"].append([TYPES[(2, len(ns))], [nmap[n] for n in ns]])
                        idx.append(len(cells["2"]) - 1)
                    if not idx:
                        raise ModelError("No mesh faces on %s.%s." % (p["label"], sub))
                    cgroups["2"][g["name"]] = idx
                    ngroups[g["name"]] = [nmap[n] for n in fm.getNodesByFace(shp)]
                elif g["kind"] == "edge":
                    idx = []
                    for e in fm.getEdgesByEdge(shp):
                        ns = fm.getElementNodes(e)
                        cells["1"].append([TYPES[(1, len(ns))], [nmap[n] for n in ns]])
                        idx.append(len(cells["1"]) - 1)
                    if idx:
                        cgroups["1"][g["name"]] = idx
                    ngroups[g["name"]] = [nmap[n] for n in fm.getNodesByEdge(shp)]
                else:
                    ngroups[g["name"]] = [nmap[n] for n in fm.getNodesByVertex(shp)]
        # bolts: one beam node per side, SEG2 cells between them
        for b in st["bolts"]:
            ids = []
            for k, side in enumerate(b["sides"]):
                nodes.append(list(side["point"]))
                ids.append(len(nodes))
                ngroups["%s_S%d" % (b["name"], k + 1)] = [len(nodes)]
            idx = []
            for n1, n2 in zip(ids, ids[1:]):
                cells["1"].append(["seg2", [n1, n2]])
                idx.append(len(cells["1"]) - 1)
            cgroups["1"][b["name"]] = idx
        data = {"nodes": nodes, "cells": cells, "cell_groups": cgroups, "node_groups": ngroups}
        with open(os.path.join(self.dir, "mesh_data.json"), "w") as f:
            json.dump(data, f)


def export(analysis, solver, studydir, mesher="salome"):
    """Write study.json (+ parts/*.brep, mesh_data.json) and the code_aster files."""
    from . import comm
    if os.path.isdir(studydir):
        for f in ("mesh.med", "result.rmed", "result.vtu", "summary.json", "study.mess"):
            p = os.path.join(studydir, f)
            if os.path.isfile(p):
                os.remove(p)
        shutil.rmtree(os.path.join(studydir, "parts"), ignore_errors=True)
    ex = Exporter(analysis, solver, studydir, mesher)
    path = ex.write()
    comm.write_all(studydir)
    for w in ex.warnings:
        App.Console.PrintWarning("Multibody/code_aster: %s\n" % w)
    return path
