# SPDX-License-Identifier: LGPL-2.1-or-later
"""Ready-to-run example models."""

import FreeCAD as App


def _plate(doc, name, x0, z0, label):
    bx = doc.addObject("Part::Box", name + "Box")
    bx.Length, bx.Width, bx.Height = 100, 40, 10
    bx.Placement.Base = App.Vector(x0, 0, z0)
    hole = doc.addObject("Part::Cylinder", name + "Hole")
    hole.Radius, hole.Height = 5.25, 10
    hole.Placement.Base = App.Vector(80 if x0 == 0 else x0 + 20, 20, z0)
    cut = doc.addObject("Part::Cut", name)
    cut.Base, cut.Tool = bx, hole
    cut.Label = label
    doc.recompute()
    if App.GuiUp:
        for o in (bx, hole):
            o.ViewObject.Visibility = False
    return cut


def _face(obj, test):
    for i, f in enumerate(obj.Shape.Faces):
        if test(f):
            return "Face%d" % (i + 1)
    raise ValueError(obj.Label)


def bolted_lap_joint(doc, mesh=True, size=4.0, preload=10000.0, load=1000.0, friction=0.2):
    """Two 100 x 40 x 10 mm steel plates overlapping by 40 mm, one M10 bolt
    (10 kN preload), frictional contact between the plates; plate A clamped at
    its end, plate B pulled with 1 kN."""
    import ObjectsFem
    import Part
    from . import bolt, meshing, solver

    an = ObjectsFem.makeAnalysis(doc, "Analysis")
    if App.GuiUp:
        import FemGui
        FemGui.setActiveAnalysis(an)
    a = _plate(doc, "PlateA", 0, 0, "Plate A")
    b = _plate(doc, "PlateB", 60, 10, "Plate B")
    mat = ObjectsFem.makeMaterialSolid(doc, "Steel")
    m = mat.Material
    m.update({"Name": "Steel", "YoungsModulus": "210000 MPa", "PoissonRatio": "0.3",
              "Density": "7850 kg/m^3"})
    mat.Material = m
    an.addObject(mat)

    fix = ObjectsFem.makeConstraintFixed(doc, "Clamp")
    fix.References = [(a, (_face(a, lambda f: abs(f.CenterOfMass.x) < 1e-6),))]
    an.addObject(fix)

    frc = ObjectsFem.makeConstraintForce(doc, "Pull")
    end_b = _face(b, lambda f: abs(f.CenterOfMass.x - 160) < 1e-6)
    frc.References = [(b, (end_b,))]
    frc.Force = "%g N" % load
    # direction: along an edge of plate B parallel to x
    edge = [i for i, e in enumerate(b.Shape.Edges)
            if isinstance(e.Curve, Part.Line) and abs(abs(e.Curve.Direction.x) - 1) < 1e-9][0]
    frc.Direction = (b, ["Edge%d" % (edge + 1)])
    an.addObject(frc)
    doc.recompute()
    if frc.DirectionVector.x < 0:
        frc.Reversed = not frc.Reversed

    holes = lambda o: tuple("Face%d" % (i + 1) for i, f in enumerate(o.Shape.Faces)
                            if isinstance(f.Surface, Part.Cylinder))
    bl = bolt.make(doc, "Bolt")
    bl.Label = "Bolt M10"
    # hole wall of plate A (axis) + faces under the head (plate B top) and the nut (plate A bottom)
    bl.References = [(a, holes(a) + (_face(a, lambda f: abs(f.CenterOfMass.z) < 1e-6),)),
                     (b, (_face(b, lambda f: abs(f.CenterOfMass.z - 20) < 1e-6),))]
    bl.Diameter = "10 mm"
    bl.Preload = "%g N" % preload
    an.addObject(bl)

    con = ObjectsFem.makeConstraintContact(doc, "Contact")
    con.Label = "Contact B on A"
    con.References = [(b, (_face(b, lambda f: abs(f.CenterOfMass.z - 10) < 1e-6),)),
                      (a, (_face(a, lambda f: abs(f.CenterOfMass.z - 10) < 1e-6),))]
    con.Slope = "1e6 MPa/mm"
    if friction > 0:
        con.Friction = True
        con.FrictionCoefficient = friction
        con.StickSlope = "1e4 MPa/mm"
    an.addObject(con)

    s = solver.make(doc)
    an.addObject(s)
    doc.recompute()
    if mesh:
        meshing.mesh_parts(doc, an, [a, b], size)
    return an
