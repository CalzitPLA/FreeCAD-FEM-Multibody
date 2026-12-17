# SPDX-License-Identifier: LGPL-2.1-or-later
"""Collect a multibody (assembly) analysis: parts, materials, loads, connections.

A *part* is one FEM mesh object of the analysis.  Every mesh keeps its own
node and element numbering inside FreeCAD; when the model is collected the
numbers are shifted so that all parts fit into one solver input deck.

References of constraints point to sub-elements of the *shape objects* the
meshes were made from (``(PartObject, ("Face3",))``).  A reference is always
resolved against the mesh of that object only, so touching parts never pick
up each other's nodes.
"""

import os
import re

import FreeCAD as App

from femmesh import meshtools
from femtools import femutils


class ModelError(Exception):
    """A problem in the analysis the user has to fix."""


SOLID_TYPES = {"C3D4": 4, "C3D10": 10, "C3D8": 8, "C3D20": 20, "C3D6": 6, "C3D15": 15}

# FEM object types this module understands
FIXED = "Fem::ConstraintFixed"
DISPLACEMENT = "Fem::ConstraintDisplacement"
FORCE = "Fem::ConstraintForce"
PRESSURE = "Fem::ConstraintPressure"
SELFWEIGHT = "Fem::ConstraintSelfWeight"
CONTACT = "Fem::ConstraintContact"
TIE = "Fem::ConstraintTie"
BOLT = "Fem::ConstraintMultibodyBolt"
MATERIAL = "Fem::MaterialCommon"

HANDLED = {FIXED, DISPLACEMENT, FORCE, PRESSURE, SELFWEIGHT, CONTACT, TIE, BOLT, MATERIAL}
IGNORED_SILENTLY = {
    "Fem::FemPostPipeline", "App::TextDocument", "Fem::MeshResult", "Fem::ResultMechanical",
    "Spreadsheet::Sheet", "App::DocumentObjectGroup",
}


def type_of(obj):
    return femutils.type_of_obj(obj)


def is_active(obj):
    return not bool(getattr(obj, "Suppressed", False))


def clean_name(label, used):
    """A CalculiX-safe, unique upper-case name derived from a label."""
    base = re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_").upper() or "P"
    base = base[:30]
    name, k = base, 1
    while name in used:
        k += 1
        name = "%s_%d" % (base, k)
    used.add(name)
    return name


def is_part_mesh(obj):
    """True for FEM mesh objects that describe a part (not result meshes)."""
    if not obj.isDerivedFrom("Fem::FemMeshObject"):
        return False
    if type_of(obj) == "Fem::MeshResult":
        return False
    return getattr(obj, "Shape", None) is not None


class Part:
    """One meshed body of the assembly."""

    def __init__(self, mesh_obj, name):
        self.mesh = mesh_obj
        self.obj = mesh_obj.Shape
        self.label = self.obj.Label
        self.name = name
        self.femmesh = mesh_obj.FemMesh
        self.node_offset = 0
        self.elem_offset = 0
        self.nodes = {}      # local id -> (x, y, z)
        self.blocks = []     # [(ccx element type, [(local id, [local node ids])])]
        self.material = None
        self.elem_materials = None   # {material object: [local elem ids]} for multi-material parts

    # ------------------------------------------------------------------ mesh
    def read_mesh(self, workdir):
        """Read nodes and solid elements in CalculiX order.

        FreeCAD's own Abaqus writer knows the node ordering of every element
        type, so it is used and its output parsed back.
        """
        if self.femmesh.VolumeCount == 0:
            raise ModelError(
                "Mesh '%s' of part '%s' has no volume elements. Multibody analyses "
                "need solid meshes (shells and beams are not supported)."
                % (self.mesh.Label, self.label))
        path = os.path.join(workdir, "_mesh_%s.inp" % self.name)
        self.femmesh.writeABAQUS(path, 1, False)
        mode, nper, cur, buf = None, 0, None, []
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("**"):
                    continue
                if line.startswith("*"):
                    kw = line.upper().replace(" ", "")
                    if kw.startswith("*NODE"):
                        mode = "node"
                    elif kw.startswith("*ELEMENT"):
                        etype = re.search(r"TYPE=(\w+)", kw).group(1)
                        if etype not in SOLID_TYPES:
                            raise ModelError(
                                "Mesh '%s' contains %s elements; only solid elements are "
                                "supported in multibody analyses." % (self.mesh.Label, etype))
                        mode, nper, cur, buf = "elem", SOLID_TYPES[etype], [], []
                        self.blocks.append((etype, cur))
                    else:
                        mode = None
                    continue
                vals = [v for v in line.split(",") if v.strip()]
                if mode == "node":
                    self.nodes[int(vals[0])] = tuple(float(v) for v in vals[1:4])
                elif mode == "elem":
                    buf.extend(int(v) for v in vals)
                    while len(buf) >= nper + 1:
                        cur.append((buf[0], buf[1:nper + 1]))
                        buf = buf[nper + 1:]
        os.remove(path)

    @property
    def max_node(self):
        return max(self.nodes) if self.nodes else 0

    @property
    def max_elem(self):
        return max(e for _, blk in self.blocks for e, _ in blk) if self.blocks else 0

    @property
    def elem_type(self):
        return "/".join(sorted({t for t, _ in self.blocks}))

    @property
    def element_count(self):
        return sum(len(b) for _, b in self.blocks)

    def gnode(self, n):
        return n + self.node_offset

    def gelem(self, e):
        return e + self.elem_offset

    def coords(self, gn):
        return self.nodes[gn - self.node_offset]

    # ------------------------------------------------------------ references
    def subshape(self, sub):
        return meshtools.sub_shape_at_global_placement(self.obj, sub)

    def nodes_of(self, sub):
        """Global node ids on a sub-element (FaceN, EdgeN, VertexN, SolidN)."""
        shp = self.subshape(sub)
        fm = self.femmesh
        st = shp.ShapeType
        if st == "Face":
            ids = fm.getNodesByFace(shp)
        elif st == "Edge":
            ids = fm.getNodesByEdge(shp)
        elif st == "Vertex":
            ids = fm.getNodesByVertex(shp)
        elif st == "Solid":
            ids = fm.getNodesBySolid(shp)
        else:
            raise ModelError("Unsupported reference type %s (%s.%s)" % (st, self.label, sub))
        return [self.gnode(n) for n in ids]

    def faces_of(self, sub):
        """Element faces [(global element id, CalculiX face number)] on a face."""
        shp = self.subshape(sub)
        if shp.ShapeType != "Face":
            raise ModelError("%s.%s is not a face" % (self.label, sub))
        return [(self.gelem(e), f) for e, f in self.femmesh.getccxVolumesByFace(shp)]


class Material:
    def __init__(self, obj, name):
        self.obj = obj
        self.name = name
        m = obj.Material
        try:
            self.E = App.Units.Quantity(m["YoungsModulus"]).getValueAs("MPa").Value
            self.nu = float(m["PoissonRatio"])
        except KeyError as e:
            raise ModelError("Material '%s' has no %s." % (obj.Label, e.args[0]))
        self.rho = None
        if "Density" in m:
            self.rho = App.Units.Quantity(m["Density"]).getValueAs("t/mm^3").Value
        self.alpha = None
        if "ThermalExpansionCoefficient" in m:
            self.alpha = App.Units.Quantity(m["ThermalExpansionCoefficient"]).getValueAs("1/K").Value


class Model:
    """Everything the writers need, resolved and numbered."""

    def __init__(self, analysis, workdir):
        self.analysis = analysis
        self.workdir = workdir
        self.warnings = []
        self.parts = []
        self.materials = []
        self.constraints = {}     # type -> [objects]
        members = analysis.Group
        used = set()
        for o in members:
            if is_part_mesh(o) and is_active(o):
                self.parts.append(Part(o, clean_name(o.Shape.Label if o.Shape else o.Label, used)))
        if not self.parts:
            raise ModelError("The analysis contains no mesh. Mesh each part (Multibody > Mesh parts).")
        shape_objs = [p.obj for p in self.parts]
        dup = {o.Label for o in shape_objs if shape_objs.count(o) > 1}
        if dup:
            raise ModelError("Several meshes were made from the same object(s): %s. "
                             "Keep one mesh per part." % ", ".join(sorted(dup)))
        for o in members:
            t = type_of(o)
            if not is_active(o) or is_part_mesh(o) or o.isDerivedFrom("Fem::FemSolverObject"):
                continue
            if t == MATERIAL:
                self.materials.append(Material(o, clean_name("M_" + o.Label, used)))
            elif t in HANDLED:
                self.constraints.setdefault(t, []).append(o)
            elif t not in IGNORED_SILENTLY and not o.isDerivedFrom("Fem::FemResultObject"):
                self.warnings.append("'%s' (%s) is not supported by the multibody solver and is ignored."
                                     % (o.Label, t))
        # mesh data and numbering
        noff = eoff = 0
        for p in self.parts:
            p.read_mesh(workdir)
            p.node_offset, p.elem_offset = noff, eoff
            noff += p.max_node
            eoff += p.max_elem
        self.max_node = noff
        self.max_elem = eoff
        self._assign_materials()

    # ------------------------------------------------------------- helpers
    def of_type(self, t):
        return self.constraints.get(t, [])

    def part_of(self, obj, owner=None):
        for p in self.parts:
            if p.obj == obj:
                return p
        who = (" (referenced by '%s')" % owner.Label) if owner is not None else ""
        raise ModelError("'%s'%s has no mesh in the analysis. Mesh it, or remove the reference."
                         % (obj.Label, who))

    def refs(self, obj):
        """[(part, subname)] for all references of a constraint object."""
        out = []
        for o, subs in obj.References:
            p = self.part_of(o, obj)
            for s in subs:
                out.append((p, s))
        if not out:
            raise ModelError("'%s' has no references." % obj.Label)
        return out

    def _assign_materials(self):
        default = [m for m in self.materials if not m.obj.References]
        for p in self.parts:
            mats = [m for m in self.materials
                    if any(ref[0] == p.obj for ref in m.obj.References)]
            if not mats:
                if len(default) == 1:
                    p.material = default[0]
                    continue
                if len(default) > 1:
                    raise ModelError("Several materials without references; part '%s' cannot be "
                                     "assigned. Give materials references to parts." % p.label)
                raise ModelError("Part '%s' has no material. Add a solid material that references "
                                 "it (or one without references for all parts)." % p.label)
            if len(mats) == 1:
                p.material = mats[0]
                continue
            # several materials on the solids of one (compound) part
            p.elem_materials = self._elements_by_solids(p, mats)

    def _elements_by_solids(self, p, mats):
        """Element ids of a multi-solid part, per material (via FEM's meshtools)."""
        class _Ref:  # stand-in for a material that only references this part
            def __init__(self, m):
                self.Name = m.obj.Name
                self.References = [r for r in m.obj.References if r[0] == p.obj]
        table = meshtools.get_femelement_table(p.femmesh)
        objs = [{"Object": _Ref(m)} for m in mats]
        meshtools.get_femelement_sets(p.femmesh, table, objs)
        out = {}
        for m, fo in zip(mats, objs):
            out[m] = list(fo.get("FEMElements", []))
        missing = set(table) - set(e for v in out.values() for e in v)
        if missing:
            raise ModelError("%d elements of part '%s' are not covered by any material."
                             % (len(missing), p.label))
        return out
