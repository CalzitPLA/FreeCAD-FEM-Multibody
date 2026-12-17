"""Cantilever 200 x 20 x 10 mm made of two parts tied at x = 100,
compared with the same beam as one part and with beam theory."""

import common as C

P, L, W, H, E = 100.0, 200.0, 20.0, 10.0, 210000.0
h = 4.0
ok = True

# --- two tied parts (B is the finer-meshed slave)
doc, an = C.new_doc("tie")
a = C.box(doc, "A", 100, W, H)
b = C.box(doc, "B", 100, W, H, at=(100, 0, 0))
C.mesh(doc, an, a, h)
C.mesh(doc, an, b, h * 0.8)
C.material(doc, an)
C.fixed(doc, an, [(a, (C.face_at(a, lambda c: abs(c.x) < 1e-6),))])
C.force(doc, an, [(b, (C.face_at(b, lambda c: abs(c.x - 200) < 1e-6),))], P, (0, 0, -1))
C.tie(doc, an, (b, (C.face_at(b, lambda c: abs(c.x - 100) < 1e-6),)),
      (a, (C.face_at(a, lambda c: abs(c.x - 100) < 1e-6),)))
wd = C.workdir("tie")
s = C.solver(doc, an, wd)
t = C.run(s)
u = C.frd_disp(wd)
tip_two = min(v[2] for v in u.values())
print(t.summary_text)

# --- one part
doc1, an1 = C.new_doc("one")
c = C.box(doc1, "Beam", L, W, H)
C.mesh(doc1, an1, c, h)
C.material(doc1, an1)
C.fixed(doc1, an1, [(c, (C.face_at(c, lambda q: abs(q.x) < 1e-6),))])
C.force(doc1, an1, [(c, (C.face_at(c, lambda q: abs(q.x - L) < 1e-6),))], P, (0, 0, -1))
wd1 = C.workdir("tie_single")
s1 = C.solver(doc1, an1, wd1)
C.run(s1)
tip_one = min(v[2] for v in C.frd_disp(wd1).values())

I = W * H ** 3 / 12.0
G = E / 2.6
beam = P * L ** 3 / (3 * E * I) + P * L / (5.0 / 6.0 * G * W * H)
ok &= C.check("tip, two tied parts vs one part", -tip_two, -tip_one, 0.02)
ok &= C.check("tip, two tied parts vs beam theory", -tip_two, beam, 0.03)

res = t.summary_text
ok &= "Fixed" in res
print("RESULT", "PASS" if ok else "FAIL")
