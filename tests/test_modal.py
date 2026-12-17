"""First bending frequency of the tied two-part cantilever (200 x 20 x 10 mm)
against one part and beam theory (Euler-Bernoulli: 209 Hz)."""
import math
import common as C
from femmultibody import results

L, W, H, E, rho = 200.0, 20.0, 10.0, 210000.0, 7.85e-9


def build(name, two):
    doc, an = C.new_doc(name)
    if two:
        a = C.box(doc, "A", 100, W, H)
        b = C.box(doc, "B", 100, W, H, at=(100, 0, 0))
        C.mesh(doc, an, a, 4.0)
        C.mesh(doc, an, b, 3.2)
        C.tie(doc, an, (b, (C.face_at(b, lambda c: abs(c.x - 100) < 1e-6),)),
              (a, (C.face_at(a, lambda c: abs(c.x - 100) < 1e-6),)))
    else:
        a = C.box(doc, "Beam", L, W, H)
        C.mesh(doc, an, a, 4.0)
    C.material(doc, an)
    C.fixed(doc, an, [(a, (C.face_at(a, lambda c: abs(c.x) < 1e-6),))])
    wd = C.workdir(name)
    s = C.solver(doc, an, wd, "frequency")
    s.EigenmodesCount = 4
    C.run(s)
    return results.summarize(wd)


two = build("modal_tie", True)
one = build("modal_one", False)
print(two["text"])
I = W * H ** 3 / 12.0
f_beam = 1.875104 ** 2 / (2 * math.pi) * math.sqrt(E * I / (rho * W * H * L ** 4))
ok = C.check("f1 two tied parts vs one part", two["frequencies"][0], one["frequencies"][0], 0.01)
ok &= C.check("f1 vs Euler-Bernoulli", two["frequencies"][0], f_beam, 0.02)
print("RESULT", "PASS" if ok else "FAIL")
