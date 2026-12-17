# SPDX-License-Identifier: LGPL-2.1-or-later
"""Mesh every part of an assembly with its own Gmsh mesh object."""

import os
import shutil

import FreeCAD as App


def part_objects(doc, selection=None):
    """Shape objects to mesh: the selection, or all visible top-level solids."""
    if selection:
        objs = [o for o in selection if hasattr(o, "Shape") and o.Shape.Solids]
    else:
        objs = [o for o in doc.Objects
                if hasattr(o, "Shape") and o.Shape.Solids and o.Visibility
                and not o.isDerivedFrom("Fem::FemMeshObject")
                and o.TypeId not in ("App::Part", "App::Link")
                and not any(p.isDerivedFrom("Part::Feature") for p in o.InList
                            if not p.isDerivedFrom("App::DocumentObjectGroup"))]
    return objs


def mesh_of(analysis, obj):
    for o in analysis.Group:
        if o.isDerivedFrom("Fem::FemMeshObject") and getattr(o, "Shape", None) == obj:
            return o
    return None


def mesh_parts(doc, analysis, objs, size, order="2nd", progress=None):
    """Create or update one Gmsh mesh per object and run Gmsh.
    Returns [(obj, mesh object, error text or '')]."""
    import ObjectsFem
    from femmesh.gmshtools import GmshTools
    out = []
    for o in objs:
        m = mesh_of(analysis, o)
        if m is None:
            m = ObjectsFem.makeMeshGmsh(doc, "Mesh_" + o.Name)
            m.Label = "Mesh " + o.Label
            m.Shape = o
            analysis.addObject(m)
        m.CharacteristicLengthMax = size
        m.ElementOrder = order
        m.SecondOrderLinear = False
        doc.recompute()
        tool = GmshTools(m)
        err = tool.create_mesh()
        wd = getattr(tool, "working_dir", "")
        if wd and os.path.basename(wd.rstrip("/")).startswith("fcfem_"):
            shutil.rmtree(wd, ignore_errors=True)
        if not err and m.FemMesh.VolumeCount == 0:
            err = "no volume elements"
        out.append((o, m, err or ""))
        if App.GuiUp and hasattr(m, "ViewObject"):
            m.ViewObject.Visibility = False
        if progress:
            progress(o, m, err)
    doc.recompute()
    return out


def suggested_size(objs):
    """About 8 elements across the thinnest bounding-box side of the smallest part."""
    sizes = []
    for o in objs:
        bb = o.Shape.BoundBox
        sizes.append(min(bb.XLength, bb.YLength, bb.ZLength))
    if not sizes:
        return 5.0
    s = min(sizes) / 3.0
    for nice in (0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 3, 4, 5, 8, 10, 15, 20, 25, 50, 100):
        if s <= nice:
            return float(nice)
    return float(round(s))
