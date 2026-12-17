"""Build and solve the bolted lap joint without the GUI:

    flatpak run --command=FreeCADCmd org.freecad.FreeCAD bolted_joint.py

Writes bolted_joint.FCStd and the solver files next to this script."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "FemMultibody"))

import FreeCAD as App  # noqa: E402
from femmultibody import examples  # noqa: E402
from femmultibody.tools import MultibodyTools  # noqa: E402

doc = App.newDocument("BoltedJoint")
an = examples.bolted_lap_joint(doc, size=4.0, preload=10000.0, load=1000.0, friction=0.2)
solver = [o for o in an.Group if o.Name.startswith("SolverMultibody")][0]
solver.WorkingDirectory = os.path.join(HERE, "bolted_joint_ccx")
os.makedirs(solver.WorkingDirectory, exist_ok=True)
tool = MultibodyTools(solver)
tool.run(blocking=True)          # write, solve (a few minutes), load results
print(tool.summary_text)
doc.saveAs(os.path.join(HERE, "bolted_joint.FCStd"))
