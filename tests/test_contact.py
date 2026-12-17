"""Block B (40x40x10) pressed onto block A (60x60x10) by 10 MPa; A fixed at its
bottom, B held laterally at one side face.  Total contact force = 16 kN."""
import common as C
import FreeCAD as App
from femmultibody import results

doc, an = C.new_doc("contact")
a = C.box(doc, "A", 60, 60, 10)
b = C.box(doc, "B", 40, 40, 10, at=(10, 10, 10))
C.mesh(doc, an, a, 5.0)
C.mesh(doc, an, b, 4.0)
C.material(doc, an)
C.fixed(doc, an, [(a, (C.face_at(a, lambda c: abs(c.z) < 1e-6),))], "Bottom")
import ObjectsFem
d = ObjectsFem.makeConstraintDisplacement(doc, "Side")
d.References = [(b, (C.face_at(b, lambda c: abs(c.x - 10) < 1e-6),))]
d.xFree, d.yFree, d.zFree = False, False, True
d.xDisplacement = d.yDisplacement = 0.0
an.addObject(d)
p = ObjectsFem.makeConstraintPressure(doc, "Press")
p.References = [(b, (C.face_at(b, lambda c: abs(c.z - 20) < 1e-6),))]
p.Pressure = "10 MPa"
an.addObject(p)
C.contact(doc, an, (b, (C.face_at(b, lambda c: abs(c.z - 10) < 1e-6),)),
          (a, (C.face_at(a, lambda c: abs(c.z - 10) < 1e-6),)))
wd = C.workdir("contact")
s = C.solver(doc, an, wd)
C.run(s)
res = results.summarize(wd)
print(res["text"])
r = {x["constraint"]: x for x in res["reactions"]}
ok = C.check("bottom reaction Fz = 16 kN", r["Bottom"]["fz"], 16000.0, 0.01)
print("RESULT", "PASS" if ok else "FAIL")
