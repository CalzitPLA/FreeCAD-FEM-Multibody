"""Contact detection: touching face pairs between parts, and a cantilever
connected only by the detected tie."""
import common as C
import FreeCAD as App
from femmultibody import detect, results

ok = True
doc, an = C.new_doc("detect")
a = C.box(doc, "A", 100, 20, 10)
b = C.box(doc, "B", 100, 20, 10, at=(100, 0, 0))
c = C.box(doc, "C", 40, 20, 5, at=(30, 0, 10))       # lies on top of A (partial overlap)
d = C.box(doc, "D", 20, 20, 20, at=(300, 0, 0))      # far away
pairs = detect.find_pairs([a, b, c, d], tol=0.01)
print("pairs:", [(p[0].Name, p[1], p[2].Name, p[3], round(p[4], 3)) for p in pairs])
names = sorted((p[0].Name, p[2].Name) for p in pairs)
ok &= names == [("A", "B"), ("A", "C")]
ok &= C.check("A-B touching area", [p for p in pairs if p[2].Name == "B"][0][4], 200.0, 0.02)
ok &= C.check("A-C touching area", [p for p in pairs if p[2].Name == "C"][0][4], 800.0, 0.02)

# cantilever A+B connected by the detected tie only
doc2, an2 = C.new_doc("detect_tie")
a = C.box(doc2, "A", 100, 20, 10)
b = C.box(doc2, "B", 100, 20, 10, at=(100, 0, 0))
C.mesh(doc2, an2, a, 4.0)
C.mesh(doc2, an2, b, 3.2)
C.material(doc2, an2)
C.fixed(doc2, an2, [(a, (C.face_at(a, lambda q: abs(q.x) < 1e-6),))])
C.force(doc2, an2, [(b, (C.face_at(b, lambda q: abs(q.x - 200) < 1e-6),))], 100.0, (0, 0, -1))
made = detect.connect(doc2, an2, detect.find_pairs([a, b], 0.01), "tie")
print("made:", [(m.Label, m.References) for m in made])
ok &= len(made) == 1 and made[0].References[0][0].Name == "B"     # B has the finer mesh: slave
again = detect.connect(doc2, an2, detect.find_pairs([a, b], 0.01), "tie")
ok &= len(again) == 0                                              # no duplicates
wd = C.workdir("detect_tie")
s = C.solver(doc2, an2, wd)
C.run(s)
tip = -min(v[2] for v in C.frd_disp(wd).values())
ok &= C.check("tip with detected tie", tip, 0.75761, 0.002)
print("RESULT", "PASS" if ok else "FAIL")
