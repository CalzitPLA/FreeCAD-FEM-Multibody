# SPDX-License-Identifier: LGPL-2.1-or-later
"""SALOME stage: geometry and mesh of every part, one MED file for code_aster.

Run inside SALOME or Salome-Meca (text mode, no GUI):

    salome -t salome_mesh.py args:/path/to/studydir

or load it with File > Load Script in the SALOME GUI after setting STUDY_DIR.
It reads study.json and parts/*.brep written by FreeCAD and writes mesh.med:

  * one tetrahedral NETGEN mesh per part (maximum size and order as in FreeCAD)
  * volume group per part (P1, P2, ...), face/edge/vertex groups F*, E*, V* for
    every face a load, support or connection acts on (found again with the
    probe point FreeCAD stored), as cell groups and node groups
  * bolts: a node per bolt side (B1_S1, ...) and SEG2 cells between them (B1)
"""

import json
import os
import sys

STUDY_DIR = None
for a in sys.argv[1:]:
    if a.startswith("args:"):
        a = a[5:]
    if os.path.isfile(os.path.join(a, "study.json")):
        STUDY_DIR = a
if STUDY_DIR is None:
    STUDY_DIR = os.environ.get("MB_STUDY_DIR", os.getcwd())

import salome  # noqa: E402

salome.salome_init()
import GEOM  # noqa: E402,F401
from salome.geom import geomBuilder  # noqa: E402
import SMESH  # noqa: E402
from salome.smesh import smeshBuilder  # noqa: E402

geompy = geomBuilder.New()
smesh = smeshBuilder.New()


def log(*a):
    print("salome_mesh:", *a)
    sys.stdout.flush()


def find_sub(shape, g):
    pt = geompy.MakeVertex(*g["probe"])
    kind = g["kind"]
    if kind == "face":
        return geompy.GetFaceNearPoint(shape, pt), geompy.ShapeType["FACE"], SMESH.FACE
    if kind == "edge":
        return geompy.GetEdgeNearPoint(shape, pt), geompy.ShapeType["EDGE"], SMESH.EDGE
    if kind == "vertex":
        subs = geompy.GetShapesNearPoint(shape, pt, geompy.ShapeType["VERTEX"], 1e-3)
        vs = geompy.SubShapeAll(subs, geompy.ShapeType["VERTEX"]) if subs else []
        if not vs:
            raise RuntimeError("vertex %s not found" % g["name"])
        return vs[0], geompy.ShapeType["VERTEX"], SMESH.NODE
    raise RuntimeError("unsupported group kind %s" % kind)


def check(g, sub):
    """Compare the found sub-shape with what FreeCAD stored."""
    if g["kind"] == "face":
        props = geompy.BasicProperties(sub)        # length, area, volume
        rel = abs(props[1] - g["measure"]) / max(g["measure"], 1e-12)
        if rel > 1e-3:
            raise RuntimeError("group %s: face area %.6g differs from FreeCAD's %.6g"
                               % (g["name"], props[1], g["measure"]))
    elif g["kind"] == "edge":
        props = geompy.BasicProperties(sub)
        rel = abs(props[0] - g["measure"]) / max(g["measure"], 1e-12)
        if rel > 1e-3:
            raise RuntimeError("group %s: edge length %.6g differs from FreeCAD's %.6g"
                               % (g["name"], props[0], g["measure"]))


def main():
    with open(os.path.join(STUDY_DIR, "study.json")) as f:
        st = json.load(f)
    meshes = []
    for p in st["parts"]:
        shape = geompy.ImportBREP(os.path.join(STUDY_DIR, p["brep"]))
        geompy.addToStudy(shape, p["name"])
        mesh = smesh.Mesh(shape, p["name"])
        algo = mesh.Tetrahedron(algo=smeshBuilder.NETGEN_1D2D3D)
        par = algo.Parameters()
        par.SetMaxSize(float(p["size"]))
        par.SetMinSize(float(p["size"]) / 20.0)
        par.SetSecondOrder(int(p["order"]) == 2)
        par.SetOptimize(1)
        par.SetFineness(2)                         # moderate
        mesh.GroupOnGeom(shape, p["name"], SMESH.VOLUME)
        for g in [g for g in st["groups"] if g["part"] == p["name"]]:
            sub, gtype, mtype = find_sub(shape, g)
            check(g, sub)
            grp = geompy.CreateGroup(shape, gtype)
            geompy.UnionList(grp, [sub])
            geompy.addToStudyInFather(shape, grp, g["name"])
            if mtype != SMESH.NODE:
                mesh.GroupOnGeom(grp, g["name"], mtype)
            mesh.GroupOnGeom(grp, g["name"], SMESH.NODE)
        log("meshing %s (%s), max size %g, order %d" % (p["name"], p["label"], p["size"], p["order"]))
        if not mesh.Compute():
            raise RuntimeError("meshing of %s failed" % p["label"])
        log("  %d nodes, %d volumes" % (mesh.NbNodes(), mesh.NbVolumes()))
        for grp in mesh.GetGroups():
            if grp.Size() == 0:
                raise RuntimeError("group %s of %s is empty" % (grp.GetName(), p["name"]))
        meshes.append(mesh)
    asm = smesh.Concatenate([m.GetMesh() for m in meshes], 0, 0, 1e-6, 1, "assembly")
    for b in st["bolts"]:
        ids = [asm.AddNode(*s["point"]) for s in b["sides"]]
        edges = [asm.AddEdge([n1, n2]) for n1, n2 in zip(ids, ids[1:])]
        g = asm.CreateEmptyGroup(SMESH.EDGE, b["name"])
        g.Add(edges)
        for k, nid in enumerate(ids):
            gn = asm.CreateEmptyGroup(SMESH.NODE, "%s_S%d" % (b["name"], k + 1))
            gn.Add([nid])
    out = os.path.join(STUDY_DIR, "mesh.med")
    try:
        asm.ExportMED(out, auto_groups=False)
    except TypeError:
        asm.ExportMED(out, 0)
    log("wrote", out, "-", asm.NbNodes(), "nodes,", asm.NbVolumes(), "volumes")


main()
