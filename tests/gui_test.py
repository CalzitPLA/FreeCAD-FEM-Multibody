"""GUI smoke test: run inside FreeCAD (GUI), e.g. off-screen:
    flatpak run --env=QT_QPA_PLATFORM=offscreen org.freecad.FreeCAD gui_test.py
Writes tests/out/gui/report.txt and screenshots (tests folder: this file's folder,
or $MB_TESTS_DIR, or the current directory)."""

import os
import sys
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

HERE = os.environ.get("MB_TESTS_DIR") or (os.path.dirname(os.path.abspath(__file__))
                                         if "__file__" in globals() else os.getcwd())
OUT = os.path.join(HERE, "out", "gui")
os.makedirs(OUT, exist_ok=True)
REPORT = []


def say(*a):
    line = " ".join(str(x) for x in a)
    REPORT.append(line)
    App.Console.PrintMessage("GUITEST " + line + "\n")


def pump(sec=0.5):
    t = time.time()
    while time.time() - t < sec:
        QtGui.QApplication.processEvents()
        time.sleep(0.02)


def wait_process(proc, timeout=900):
    t = time.time()
    while proc.state() != QtCore.QProcess.NotRunning and time.time() - t < timeout:
        QtGui.QApplication.processEvents()
        time.sleep(0.05)
    pump(1.0)


def shot(name):
    try:
        v = Gui.ActiveDocument.ActiveView
        v.viewIsometric()
        v.fitAll()
        pump(0.5)
        p = os.path.join(OUT, name + ".png")
        v.saveImage(p, 1400, 900, "White")
        say("screenshot", p, os.path.getsize(p))
    except Exception as e:
        say("screenshot failed:", e)


def main():
    Gui.activateWorkbench("FemWorkbench")
    pump(2.0)
    mw = Gui.getMainWindow()
    bars = [tb.windowTitle() for tb in mw.findChildren(QtGui.QToolBar) if tb.isVisible()]
    say("toolbars:", bars)
    say("Multibody toolbar present:", "Multibody" in bars)
    cmds = [c for c in Gui.listCommands() if c.startswith("MB_")]
    say("commands:", sorted(cmds))
    menus = [a.text() for a in mw.menuBar().actions()]
    say("menus:", menus)

    # 1. example model via the command
    Gui.runCommand("MB_Example")
    pump(2.0)
    doc = App.ActiveDocument
    say("example document:", doc.Name, [o.Label for o in doc.Objects if o.TypeId.startswith("Fem")])
    shot("example_model")

    # 2. solver task panel opens like the CalculiX one
    from femmultibody import commands
    an = commands.active_analysis()
    s = commands.multibody_solver(an)
    Gui.ActiveDocument.setEdit(s.Name)
    pump(1.0)
    say("task dialog active:", bool(Gui.Control.activeDialog()))
    Gui.Control.closeDialog()
    pump(0.5)

    # 3. run it from the panel (as pressing Apply)
    from femmultibody.solver import MultibodyTaskPanel
    s.WorkingDirectory = os.path.join(OUT, "ccx")
    os.makedirs(s.WorkingDirectory, exist_ok=True)
    panel = MultibodyTaskPanel(s)
    Gui.Control.showDialog(panel)
    pump(0.5)
    t0 = time.time()
    panel.apply()
    while panel._thread.isRunning():
        pump(0.1)
    wait_process(panel.tool.process)
    say("solve time %.1f s, exit %s" % (time.time() - t0, panel.tool.process.exitCode()))
    say("log tail:", panel.text_log.toPlainText()[-1500:])
    Gui.Control.closeDialog()
    pump(0.5)
    res = [o for o in s.Results]
    say("results:", [(o.Name, o.TypeId) for o in res])
    for o in res:
        if o.isDerivedFrom("Fem::FemPostPipeline"):
            for x in doc.Objects:
                if x.isDerivedFrom("Part::Feature") and x.ViewObject:
                    x.ViewObject.Visibility = False
            o.ViewObject.Visibility = True
            try:
                o.ViewObject.Field = "von Mises Stress"
            except Exception as e:
                say("field:", e)
            doc.recompute()
            shot("example_result")
    doc.saveAs(os.path.join(OUT, "BoltedJoint.FCStd"))
    say("saved")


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
            App.closeDocument(name)          # no save prompts
    except Exception:
        pass
    QtCore.QTimer.singleShot(500, QtGui.QApplication.quit)
