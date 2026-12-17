"""Bolted lap joint: two plates 100 x 40 x 10 mm overlapping by 40 mm, one M10
bolt through holes of 10.5 mm.

case 1  bolt only (no contact): the bolt carries the full 1 kN shear
case 2  preload 10 kN + frictional contact (mu 0.2): preload held, joint does
        not slip (1 kN < mu * 10 kN), bolt shear stays small
"""

import sys

import common as C
import FreeCAD as App
import Part

case = sys.argv[-1] if sys.argv[-1] in ("1", "2", "3") else "1"
F = 1000.0
F0 = 10000.0
ok = True


def plate(doc, name, x0, z0):
    bx = doc.addObject("Part::Box", name + "_box")
    bx.Length, bx.Width, bx.Height = 100, 40, 10
    bx.Placement.Base = App.Vector(x0, 0, z0)
    cy = doc.addObject("Part::Cylinder", name + "_hole")
    cy.Radius, cy.Height = 5.25, 10
    cy.Placement.Base = App.Vector(80, 20, z0)
    cut = doc.addObject("Part::Cut", name)
    cut.Base, cut.Tool = bx, cy
    doc.recompute()
    for o in (bx, cy):
        o.Visibility = False
    return cut


doc, an = C.new_doc("bolt" + case)
a = plate(doc, "PlateA", 0, 0)
b = plate(doc, "PlateB", 60, 10)
C.mesh(doc, an, a, 3.0 if case == "1" else 4.0)
C.mesh(doc, an, b, 3.0 if case == "1" else 4.0)
C.material(doc, an)
C.fixed(doc, an, [(a, (C.face_at(a, lambda c: abs(c.x) < 1e-6),))])
C.force(doc, an, [(b, (C.face_at(b, lambda c: abs(c.x - 160) < 1e-6),))], F, (1, 0, 0))
hole = lambda o: [("Face%d" % (i + 1)) for i, f in enumerate(o.Shape.Faces)
                  if isinstance(f.Surface, Part.Cylinder)]
bolt = C.mbbolt.make(doc, "Bolt")
bolt.References = [(a, tuple(hole(a))), (b, tuple(hole(b)))]
bolt.Diameter = "10 mm"
if case in ("2", "3"):
    # hole wall of A defines the axis; faces under head (A, z=0) and nut (B, z=20)
    bolt.References = [(a, tuple(hole(a)) + (C.face_at(a, lambda c: abs(c.z) < 1e-6),)),
                       (b, (C.face_at(b, lambda c: abs(c.z - 20) < 1e-6),))]
    bolt.Preload = "%g N" % F0
    C.contact(doc, an, (b, (C.face_at(b, lambda c: abs(c.z - 10) < 1e-6),)),
              (a, (C.face_at(a, lambda c: abs(c.z - 10) < 1e-6),)),
              mu=0.2 if case == "2" else 0.0)
an.addObject(bolt)
doc.recompute()
wd = C.workdir("bolt" + case)
s = C.solver(doc, an, wd)
t = C.run(s)
from femmultibody import results  # noqa: E402
res = results.summarize(wd)
print(res["text"])
bl = res["bolts"]
rx = [r for r in res["reactions"] if r["constraint"] == "Fixed"]
ok &= C.check("support reaction Fx (last step)", -rx[-1]["fx"], F, 0.01)
if case == "1":
    ok &= C.check("bolt shear = applied load", bl[-1]["shear"], F, 0.05)
    ok &= abs(bl[-1]["axial"]) < 0.2 * F
else:
    ok &= C.check("bolt axial force after preload step", bl[0]["axial"], F0, 0.01)
    ok &= C.check("bolt axial force after load step", bl[-1]["axial"], F0, 0.05)
    if case == "2":
        ok &= bl[-1]["shear"] < 0.3 * F
        print("bolt shear with friction: %.1f N (load %.0f N)" % (bl[-1]["shear"], F))
print([o.Name for o in doc.Objects if "Result" in o.Name or "Summary" in o.Name or "Output" in o.Name])
print("RESULT", "PASS" if ok else "FAIL")
