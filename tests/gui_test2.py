"""GUI test 2: toolbar/menu of the FEM workbench, code_aster pipeline from its task
panel (FreeCAD meshes route; run_aster from the environment variable
MB_RUN_ASTER).  Run:  flatpak run --env=MB_RUN_ASTER=... org.freecad.FreeCAD gui_test2.py"""

import os
import sys
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

HERE = os.environ.get("MB_TESTS_DIR") or (os.path.dirname(os.path.abspath(__file__))
                                         if "__file__" in globals() else os.getcwd())
sys.path.insert(0, HERE)
OUT = os.path.join(HERE, "out", "gui2")
os.makedirs(OUT, exist_ok=True)
REPORT = []


def say(*a):
    REPORT.append(" ".join(str(x) for x in a))


def pump(sec=0.5):
    t = time.time()
    while time.time() - t < sec:
        QtGui.QApplication.processEvents()
        time.sleep(0.02)


def main():
    Gui.activateWorkbench("FemWorkbench")
    pump(2.0)
    mw = Gui.getMainWindow()
    bars = {tb.windowTitle(): tb for tb in mw.findChildren(QtGui.QToolBar)}
    say("Multibody toolbar:", "Multibody" in bars)
    if "Multibody" in bars:
        say("  actions:", [a.text() for a in bars["Multibody"].actions()])
    for m in mw.menuBar().actions():
        if m.menu() and any("multibody" in a.text().lower() or "code_aster" in a.text().lower()
                            for a in m.menu().actions()):
            say("menu", m.text(), [a.text() for a in m.menu().actions()][-8:])

    import common as C  # noqa: E402  (FreeCAD objects; meshing with Gmsh)
    doc, an = C.new_doc("TiedBeam")
    import FemGui
    FemGui.setActiveAnalysis(an)
    a = C.box(doc, "A", 100, 20, 10)
    b = C.box(doc, "B", 100, 20, 10, at=(100, 0, 0))
    C.mesh(doc, an, a, 4.0)
    C.mesh(doc, an, b, 3.2)
    C.material(doc, an)
    C.fixed(doc, an, [(a, (C.face_at(a, lambda c: abs(c.x) < 1e-6),))])
    C.force(doc, an, [(b, (C.face_at(b, lambda c: abs(c.x - 200) < 1e-6),))], 100.0, (0, 0, -1))
    C.tie(doc, an, (b, (C.face_at(b, lambda c: abs(c.x - 100) < 1e-6),)),
          (a, (C.face_at(a, lambda c: abs(c.x - 100) < 1e-6),)))
    Gui.runCommand("MB_SolverAster")
    pump(0.5)
    from femmultibody.aster.solver import AsterTaskPanel, TYPE
    s = [o for o in an.Group if getattr(getattr(o, "Proxy", None), "Type", "") == TYPE][0]
    s.Mesher = "FreeCAD meshes"
    s.RunAsterCommand = os.environ.get("MB_RUN_ASTER", "run_aster")
    s.WorkingDirectory = os.path.join(OUT, "aster")
    os.makedirs(s.WorkingDirectory, exist_ok=True)
    panel = AsterTaskPanel(s)
    Gui.Control.showDialog(panel)
    pump(0.5)
    t0 = time.time()
    panel.apply()
    while panel._thread.isRunning():
        pump(0.1)
    while panel.tool.process.state() != QtCore.QProcess.NotRunning and time.time() - t0 < 900:
        pump(0.2)
    pump(2.0)
    say("pipeline time %.1f s, exit %s" % (time.time() - t0, panel.tool.process.exitCode()))
    say("log tail:", panel.text_log.toPlainText()[-1200:])
    Gui.Control.closeDialog()
    pump(0.5)
    say("results:", [(o.Name, o.TypeId) for o in s.Results])
    for o in s.Results:
        if o.isDerivedFrom("Fem::FemPostPipeline"):
            for x in doc.Objects:
                if x.isDerivedFrom("Part::Feature") and x.ViewObject:
                    x.ViewObject.Visibility = False
            o.ViewObject.Visibility = True
            say("fields:", o.ViewObject.getEnumerationsOfProperty("Field"))
            try:
                o.ViewObject.Field = "von Mises Stress"
            except Exception as e:
                say("field:", e)
            doc.recompute()
            v = Gui.ActiveDocument.ActiveView
            v.viewIsometric()
            v.fitAll()
            pump(0.5)
            p = os.path.join(OUT, "aster_result.png")
            v.saveImage(p, 1400, 900, "White")
            say("screenshot", p)


try:
    main()
except Exception:
    say("EXCEPTION", traceback.format_exc())
finally:
    with open(os.path.join(OUT, "report.txt"), "w") as f:
        f.write("\n".join(REPORT) + "\n")
    try:
        if Gui.Control.activeDialog():
            Gui.Control.closeDialog()
        for name in list(App.listDocuments()):
            App.closeDocument(name)
    except Exception:
        pass
    QtCore.QTimer.singleShot(500, QtGui.QApplication.quit)
