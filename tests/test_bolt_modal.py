"""The bolted lap joint as a frequency analysis: contact becomes a tie, preload
is ignored, the solid bolt stays.  Checks that it runs and gives 6 modes."""
import common as C
import FreeCAD as App
from femmultibody import examples, results
doc = App.newDocument("boltmodal")
an = examples.bolted_lap_joint(doc, size=5.0)
s = [o for o in an.Group if o.Name.startswith("SolverMultibody")][0]
s.AnalysisType = "frequency"
s.EigenmodesCount = 6
s.WorkingDirectory = C.workdir("bolt_modal")
C.run(s)
res = results.summarize(s.WorkingDirectory)
print(res["text"])
f = res["frequencies"]
ok = len(f) == 6 and f[0] > 100 and all(b > a for a, b in zip(f, f[1:]))
ok &= any("treated as bonded" in w for w in res["info"]["warnings"])
ok &= any("preload is ignored" in w for w in res["info"]["warnings"])
print("RESULT", "PASS" if ok else "FAIL")
