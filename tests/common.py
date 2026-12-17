"""Helpers for the headless tests (run with FreeCADCmd)."""

import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(os.path.dirname(HERE), "FemMultibody")
if ADDON not in sys.path:
    sys.path.insert(0, ADDON)

import FreeCAD as App  # noqa: E402
import ObjectsFem  # noqa: E402
from femmesh.gmshtools import GmshTools  # noqa: E402

from femmultibody import solver as mbsolver, bolt as mbbolt  # noqa: E402

STEEL = {"Name": "Steel", "YoungsModulus": "210000 MPa", "PoissonRatio": "0.3",
         "Density": "7850 kg/m^3"}

OUT = os.path.join(HERE, "out")


def workdir(name):
    d = os.path.join(OUT, name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    return d


def new_doc(name):
    doc = App.newDocument(name)
    an = ObjectsFem.makeAnalysis(doc, "Analysis")
    return doc, an


def box(doc, name, L, W, H, at=(0, 0, 0)):
    b = doc.addObject("Part::Box", name)
    b.Length, b.Width, b.Height = L, W, H
    b.Placement.Base = App.Vector(*at)
    doc.recompute()
    return b


def mesh(doc, an, obj, h, order="2nd"):
    m = ObjectsFem.makeMeshGmsh(doc, "Mesh_" + obj.Name)
    m.Shape = obj
    m.CharacteristicLengthMax = h
    m.ElementOrder = order
    m.SecondOrderLinear = False
    an.addObject(m)
    doc.recompute()
    g = GmshTools(m)
    err = g.create_mesh()
    wd = getattr(g, "working_dir", "")
    if wd and os.path.basename(wd).startswith("fcfem_"):
        shutil.rmtree(wd, ignore_errors=True)
    if err:
        print("gmsh:", err)
    return m


def material(doc, an, refs=None, props=STEEL, name="Steel"):
    m = ObjectsFem.makeMaterialSolid(doc, name)
    d = m.Material
    d.update(props)
    m.Material = d
    if refs:
        m.References = refs
    an.addObject(m)
    return m


def face_at(obj, test):
    """Name of the first face of obj whose centre satisfies test(Vector)."""
    for i, f in enumerate(obj.Shape.Faces):
        if test(f.CenterOfMass):
            return "Face%d" % (i + 1)
    raise ValueError("no face found on %s" % obj.Label)


def faces_at(obj, test):
    return ["Face%d" % (i + 1) for i, f in enumerate(obj.Shape.Faces) if test(f.CenterOfMass)]


def fixed(doc, an, refs, name="Fixed"):
    c = ObjectsFem.makeConstraintFixed(doc, name)
    c.References = refs
    an.addObject(c)
    return c


def force(doc, an, refs, newton, direction, name="Force"):
    c = ObjectsFem.makeConstraintForce(doc, name)
    c.References = refs
    c.Force = "%g N" % newton
    an.addObject(c)
    doc.recompute()
    # FreeCAD derives the direction from a reference; set it via a helper line
    import Part
    d = App.Vector(*direction)
    line = doc.addObject("Part::Feature", name + "_dir")
    line.Shape = Part.makeLine(App.Vector(0, 0, 0), d)
    c.Direction = (line, ["Edge1"])
    doc.recompute()
    if c.DirectionVector.dot(d) < 0:
        c.Reversed = not c.Reversed
        doc.recompute()
    assert c.DirectionVector.dot(d) > 0.999, c.DirectionVector
    return c


def tie(doc, an, slave, master, name="Tie", tol=0.0):
    c = ObjectsFem.makeConstraintTie(doc, name)
    c.References = [slave, master]
    if tol:
        c.Tolerance = "%g mm" % tol
    an.addObject(c)
    return c


def contact(doc, an, slave, master, name="Contact", slope=1e6, mu=0.0, stick=1e4):
    c = ObjectsFem.makeConstraintContact(doc, name)
    c.References = [slave, master]
    c.Slope = "%g MPa/mm" % slope
    if mu > 0:
        c.Friction = True
        c.FrictionCoefficient = mu
        c.StickSlope = "%g MPa/mm" % stick
    an.addObject(c)
    return c


def solver(doc, an, wd, atype="static"):
    s = mbsolver.make(doc)
    s.WorkingDirectory = wd
    s.AnalysisType = atype
    an.addObject(s)
    doc.recompute()
    return s


def run(s):
    from femmultibody.tools import MultibodyTools
    t = MultibodyTools(s)
    t.run(blocking=True)
    return t


def frd_disp(wd, job="multibody"):
    """Last displacement block of the frd: {node: (ux, uy, uz)}."""
    path = os.path.join(wd, job + ".frd")
    blocks, cur = [], None
    with open(path) as f:
        for line in f:
            if line.startswith("    1PSTEP"):
                cur = None
            if line.startswith(" -4  DISP"):
                cur = {}
                blocks.append(cur)
                continue
            if cur is not None:
                if line.startswith(" -1"):
                    s = line[3:]
                    n = int(s[:10])
                    vals = [float(s[10 + 12 * k:22 + 12 * k]) for k in range(3)]
                    cur[n] = vals
                elif line.startswith(" -3"):
                    cur = None
    return blocks[-1] if blocks else {}


def check(name, value, expected, rtol):
    ok = abs(value - expected) <= rtol * abs(expected)
    print("CHECK %-45s %12.5g  expected %12.5g  (tol %3.0f%%)  %s"
          % (name, value, expected, 100 * rtol, "OK" if ok else "FAIL"))
    return ok
