# SPDX-License-Identifier: LGPL-2.1-or-later
"""Build the assembly MED file from FreeCAD meshes.

Runs in the Python of code_aster (needs medcoupling):
    python med_from_freecad.py mesh_data.json mesh.med
mesh_data.json: {"nodes": [[x, y, z], ...] (node i+1),
                 "cells": {"3": [[type, [nodes]], ...], "2": [...], "1": [...]},
                 "cell_groups": {"3": {name: [cell idx]}, "2": {...}, "1": {...}},
                 "node_groups": {name: [node numbers]}}
Node order inside cells is FreeCAD's internal (SMDS) order, which is the MED order.
"""

import json
import sys

import medcoupling as mc

TYPES = {"tetra4": mc.NORM_TETRA4, "tetra10": mc.NORM_TETRA10, "hexa8": mc.NORM_HEXA8,
         "hexa20": mc.NORM_HEXA20, "penta6": mc.NORM_PENTA6, "penta15": mc.NORM_PENTA15,
         "pyra5": mc.NORM_PYRA5, "pyra13": mc.NORM_PYRA13, "tria3": mc.NORM_TRI3,
         "tria6": mc.NORM_TRI6, "quad4": mc.NORM_QUAD4, "quad8": mc.NORM_QUAD8,
         "seg2": mc.NORM_SEG2, "seg3": mc.NORM_SEG3}


def build(data, path, name="assembly"):
    coords = mc.DataArrayDouble([c for xyz in data["nodes"] for c in xyz], len(data["nodes"]), 3)
    coords.setInfoOnComponents(["X", "Y", "Z"])
    mfu = mc.MEDFileUMesh()
    mfu.setCoords(coords)
    meshes = {}
    for dim in ("3", "2", "1"):
        cells = data["cells"].get(dim, [])
        if not cells:
            continue
        m = mc.MEDCouplingUMesh(name, int(dim))
        m.setCoords(coords)
        m.allocateCells(len(cells))
        for typ, nodes in cells:
            m.insertNextCell(TYPES[typ], [n - 1 for n in nodes])
        m.finishInsertingCells()
        if dim == "3":
            vol = m.getMeasureField(False).getArray()
            neg = sum(1 for v in vol.toNumPyArray() if v < 0) if hasattr(vol, "toNumPyArray") else \
                sum(1 for i in range(vol.getNumberOfTuples()) if vol.getIJ(i, 0) < 0)
            if neg:
                print("med_from_freecad: %d of %d cells inverted, reorienting" % (neg, len(cells)))
                m.orientCorrectly3DCells() if hasattr(m, "orientCorrectly3DCells") else \
                    m.findAndCorrectBadOriented3DCells()
        # medcoupling stores cells sorted by geometric type; remember the permutation
        perm = m.sortCellsInMEDFileFrmt()
        meshes[dim] = (m, perm)
        mfu.setMeshAtLevel(int(dim) - 3, m)
    for dim, groups in data.get("cell_groups", {}).items():
        if dim not in meshes:
            continue
        m, perm = meshes[dim]
        arrs = []
        for gname, idx in sorted(groups.items()):
            new = [perm.getIJ(i, 0) for i in idx] if perm is not None else idx
            a = mc.DataArrayInt(sorted(new))
            a.setName(gname)
            arrs.append(a)
        if arrs:
            mfu.setGroupsAtLevel(int(dim) - 3, arrs)
    narrs = []
    for gname, nodes in sorted(data.get("node_groups", {}).items()):
        a = mc.DataArrayInt(sorted(n - 1 for n in nodes))
        a.setName(gname)
        narrs.append(a)
    if narrs:
        mfu.setGroupsAtLevel(1, narrs)
    mfu.setName(name)
    mfu.write(path, 2)


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        build(json.load(f), sys.argv[2])
    print("med_from_freecad: wrote", sys.argv[2])
