"""Export a test model to a code_aster study directory (FreeCAD meshes route).
Usage: FreeCADCmd aster_export.py  (env MB_CASE = tie | bolt1 | bolt2 | modal | ...,
MB_MESHER = freecad (default) | salome, MB_SUFFIX = study folder suffix)"""
import os
import sys
import common as C
import FreeCAD as App
import Part
from femmultibody.aster import export

case = os.environ.get("MB_CASE", "tie")
doc, an = C.new_doc(case)
if case == "contact":
    # test_contact.py: block B pressed onto A (10 MPa), frictionless, B held sideways
    import ObjectsFem
    a = C.box(doc, "A", 60, 60, 10)
    b = C.box(doc, "B", 40, 40, 10, at=(10, 10, 10))
    C.mesh(doc, an, a, 5.0)
    C.mesh(doc, an, b, 4.0)
    C.material(doc, an)
    C.fixed(doc, an, [(a, (C.face_at(a, lambda c: abs(c.z) < 1e-6),))], "Bottom")
    d = ObjectsFem.makeConstraintDisplacement(doc, "Side")
    d.References = [(b, (C.face_at(b, lambda c: abs(c.x - 10) < 1e-6),))]
    d.xFree, d.yFree, d.zFree = False, False, True
    an.addObject(d)
    p = ObjectsFem.makeConstraintPressure(doc, "Press")
    p.References = [(b, (C.face_at(b, lambda c: abs(c.z - 20) < 1e-6),))]
    p.Pressure = "10 MPa"
    an.addObject(p)
    C.contact(doc, an, (b, (C.face_at(b, lambda c: abs(c.z - 10) < 1e-6),)),
              (a, (C.face_at(a, lambda c: abs(c.z - 10) < 1e-6),)))
    s = C.solver(doc, an, C.workdir(case + "_ccx"))
elif case in ("fric", "fricd"):
    # block B pressed onto block A (10 MPa = 16 kN), pulled sideways with 2 kN < mu N
    import ObjectsFem
    a = C.box(doc, "A", 60, 60, 10)
    b = C.box(doc, "B", 40, 40, 10, at=(10, 10, 10))
    C.mesh(doc, an, a, 5.0, os.environ.get("MB_ORDER", "2nd"))
    C.mesh(doc, an, b, 4.0, os.environ.get("MB_ORDER", "2nd"))
    C.material(doc, an)
    C.fixed(doc, an, [(a, (C.face_at(a, lambda c: abs(c.z) < 1e-6),))], "Bottom")
    p = ObjectsFem.makeConstraintPressure(doc, "Press")
    p.References = [(b, (C.face_at(b, lambda c: abs(c.z - 20) < 1e-6),))]
    p.Pressure = "10 MPa"
    an.addObject(p)
    if case == "fricd":       # displacement-controlled pull: reaction = friction force
        d = ObjectsFem.makeConstraintDisplacement(doc, "Pull")
        d.References = [(b, (C.face_at(b, lambda c: abs(c.x - 50) < 1e-6),))]
        d.xFree, d.yFree, d.zFree = False, False, True
        d.xDisplacement, d.yDisplacement = 0.05, 0.0
        an.addObject(d)
    else:
        C.force(doc, an, [(b, (C.face_at(b, lambda c: abs(c.x - 50) < 1e-6),))], 2000.0, (1, 0, 0), "Pull")
    C.contact(doc, an, (b, (C.face_at(b, lambda c: abs(c.z - 10) < 1e-6),)),
              (a, (C.face_at(a, lambda c: abs(c.z - 10) < 1e-6),)), mu=0.2)
    s = C.solver(doc, an, C.workdir(case + "_ccx"))
    if os.environ.get("MB_RUN_CCX"):
        C.run(s)
elif case in ("tie", "modal"):
    a = C.box(doc, "A", 100, 20, 10)
    b = C.box(doc, "B", 100, 20, 10, at=(100, 0, 0))
    C.mesh(doc, an, a, 4.0, os.environ.get("MB_ORDER", "2nd"))
    C.mesh(doc, an, b, 3.2)
    C.material(doc, an)
    C.fixed(doc, an, [(a, (C.face_at(a, lambda c: abs(c.x) < 1e-6),))])
    C.force(doc, an, [(b, (C.face_at(b, lambda c: abs(c.x - 200) < 1e-6),))], 100.0, (0, 0, -1))
    C.tie(doc, an, (b, (C.face_at(b, lambda c: abs(c.x - 100) < 1e-6),)),
          (a, (C.face_at(a, lambda c: abs(c.x - 100) < 1e-6),)))
    s = C.solver(doc, an, C.workdir(case + "_ccxdummy"), "frequency" if case == "modal" else "static")
else:
    def plate(name, x0, z0):
        bx = doc.addObject("Part::Box", name + "_box")
        bx.Length, bx.Width, bx.Height = 100, 40, 10
        bx.Placement.Base = App.Vector(x0, 0, z0)
        cy = doc.addObject("Part::Cylinder", name + "_hole")
        cy.Radius, cy.Height = 5.25, 10
        cy.Placement.Base = App.Vector(80, 20, z0)
        cut = doc.addObject("Part::Cut", name)
        cut.Base, cut.Tool = bx, cy
        doc.recompute()
        return cut
    a = plate("PlateA", 0, 0)
    b = plate("PlateB", 60, 10)
    C.mesh(doc, an, a, 4.0, os.environ.get("MB_ORDER", "2nd"))
    C.mesh(doc, an, b, 4.0, os.environ.get("MB_ORDER", "2nd"))
    C.material(doc, an)
    C.fixed(doc, an, [(a, (C.face_at(a, lambda c: abs(c.x) < 1e-6),))])
    C.force(doc, an, [(b, (C.face_at(b, lambda c: abs(c.x - 160) < 1e-6),))], 1000.0, (1, 0, 0))
    hole = lambda o: tuple("Face%d" % (i + 1) for i, f in enumerate(o.Shape.Faces)
                           if isinstance(f.Surface, Part.Cylinder))
    bolt = C.mbbolt.make(doc, "Bolt")
    bolt.References = [(a, hole(a)), (b, hole(b))]
    bolt.Diameter = "10 mm"
    if case == "bolt2":
        bolt.References = [(a, hole(a) + (C.face_at(a, lambda c: abs(c.z) < 1e-6),)),
                           (b, (C.face_at(b, lambda c: abs(c.z - 20) < 1e-6),))]
        bolt.Preload = "10000 N"
        C.contact(doc, an, (b, (C.face_at(b, lambda c: abs(c.z - 10) < 1e-6),)),
                  (a, (C.face_at(a, lambda c: abs(c.z - 10) < 1e-6),)), mu=0.2)
    an.addObject(bolt)
    doc.recompute()
    s = C.solver(doc, an, C.workdir(case + "_ccxdummy"))
study = C.workdir("aster_" + case + os.environ.get("MB_SUFFIX", ""))
print("study", export.export(an, s, study, mesher=os.environ.get("MB_MESHER", "freecad")))
