# SPDX-License-Identifier: LGPL-2.1-or-later
"""Solver object "code_aster (Salome-Meca)": export the analysis, mesh it in
SALOME (or reuse the FreeCAD meshes), solve with code_aster, load the results."""

import json
import os
import shlex
import sys

import FreeCAD as App
from FreeCAD import Base
from PySide.QtCore import QProcess

from femobjects import base_fempythonobject
from femtools.objecttools import ObjectTools

_PropHelper = base_fempythonobject._PropHelper

TYPE = "Fem::SolverMultibodyAster"
PREFS = "User parameter:BaseApp/Preferences/Mod/Fem/MultibodyAster"
MESHERS = ["SALOME", "FreeCAD meshes"]


def prefs():
    return App.ParamGet(PREFS)


class SolverMultibodyAster(base_fempythonobject.BaseFemPythonObject):
    Type = TYPE

    def __init__(self, obj):
        super().__init__(obj)
        for prop in self._get_properties():
            prop.add_to_object(obj)
        p = prefs()
        obj.SalomeCommand = p.GetString("SalomeCommand", "salome")
        obj.RunAsterCommand = p.GetString("RunAsterCommand", "run_aster")
        obj.AsterPython = p.GetString("AsterPython", "")

    def _get_properties(self):
        return [
            _PropHelper(type="App::PropertyEnumeration", name="AnalysisType", group="Analysis",
                        doc="Static (linear, or nonlinear with contact/preload) or frequency",
                        value=["static", "frequency"]),
            _PropHelper(type="App::PropertyEnumeration", name="GeometricalNonlinearity",
                        group="Analysis", doc="Large displacements (GROT_GDEP)",
                        value=["linear", "nonlinear"]),
            _PropHelper(type="App::PropertyIntegerConstraint", name="EigenmodesCount",
                        group="Analysis", doc="Number of modes", value=(10, 1, 500, 1)),
            _PropHelper(type="App::PropertyIntegerConstraint", name="LoadIncrements",
                        group="Analysis", doc="Load increments of a nonlinear step",
                        value=(10, 1, 1000, 1)),
            _PropHelper(type="App::PropertyEnumeration", name="Mesher", group="Pipeline",
                        doc="SALOME: mesh the parts in SALOME/Salome-Meca (NETGEN) using the sizes "
                            "of the FreeCAD mesh objects. FreeCAD meshes: use the FreeCAD meshes.",
                        value=MESHERS),
            _PropHelper(type="App::PropertyString", name="SalomeCommand", group="Pipeline",
                        doc="SALOME launcher (salome, or the Salome-Meca container launcher)",
                        value="salome"),
            _PropHelper(type="App::PropertyString", name="RunAsterCommand", group="Pipeline",
                        doc="run_aster command (full path, or e.g. '<launcher> shell -- run_aster')",
                        value="run_aster"),
            _PropHelper(type="App::PropertyString", name="AsterPython", group="Pipeline",
                        doc="Python with medcoupling for the FreeCAD-meshes route; empty = the "
                            "python next to run_aster", value=""),
        ]

    def onDocumentRestored(self, obj):
        for prop in self._get_properties():
            try:
                obj.getPropertyByName(prop.name)
            except Base.PropertyError:
                prop.add_to_object(obj)


def make(doc, name="SolverAster"):
    obj = doc.addObject("Fem::FemSolverObjectPython", name)
    SolverMultibodyAster(obj)
    obj.Label = "code_aster (Salome-Meca)"
    if App.GuiUp:
        ViewProviderAster(obj.ViewObject)
    return obj


def in_flatpak():
    return os.path.exists("/.flatpak-info")


class AsterTools(ObjectTools):
    """prepare: write the study; compute: run the pipeline on the host;
    update_properties: load result.vtu and summary.json."""

    name = "code_aster pipeline"

    def __init__(self, obj):
        super().__init__(obj)
        self.study = os.path.join(obj.WorkingDirectory, "study")
        self.model_file = os.path.join(self.study, "study.comm")
        self.summary_text = ""

    def prepare(self):
        from . import export
        mesher = "freecad" if self.obj.Mesher == "FreeCAD meshes" else "salome"
        export.export(self.analysis, self.obj, self.study, mesher)
        App.Console.PrintMessage("code_aster study written to %s\n" % self.study)

    def command(self):
        runner = os.path.join(self.study, "runner.py")
        args = ["-I", runner, self.study, "--salome", self.obj.SalomeCommand,
                "--run-aster", self.obj.RunAsterCommand]
        if self.obj.AsterPython:
            args += ["--aster-python", self.obj.AsterPython]
        if in_flatpak():          # run on the host, where SALOME and code_aster live
            return "flatpak-spawn", ["--host", "python3"] + args
        return "python3", args

    def compute(self):
        prog, args = self.command()
        App.Console.PrintMessage("$ %s %s\n" % (prog, " ".join(shlex.quote(a) for a in args)))
        self.process.setWorkingDirectory(self.study)
        self.process.start(prog, args)
        return self.process

    def update_properties(self):
        res = load_results(self.obj, self.analysis, self.study)
        self.summary_text = res.get("text", "")
        if self.summary_text:
            App.Console.PrintMessage(self.summary_text)

    def version(self):
        return "code_aster via %s; SALOME via %s" % (self.obj.RunAsterCommand, self.obj.SalomeCommand)


def summary_text(s):
    lines = ["code_aster summary (%s)" % s.get("analysis_type", "?")]
    f = s.get("fields", {})
    if "max_displacement" in f:
        lines.append("  max. displacement %.5g mm, max. von Mises %.5g MPa"
                     % (f["max_displacement"], f.get("max_von_mises", float("nan"))))
    f = lambda v: "%11.4g" % v if v is not None else "%11s" % "free"
    for r in s.get("reactions", []):
        lines.append("  reaction %-20s %-8s Fx %s  Fy %s  Fz %s"
                     % (r["constraint"], r["step"], f(r["fx"]), f(r["fy"]), f(r["fz"])))
    for b in s.get("bolts", []):
        lines.append("  bolt %-16s %-8s axial %10.4g  shear %10.4g  bending %10.4g  stress %8.4g MPa"
                     % (b["bolt"], b["step"], b["axial"], b["shear"], b["bending"], b["stress"]))
    for i, fq in enumerate(s.get("frequencies", [])):
        lines.append("  mode %2d  %10.4f Hz" % (i + 1, fq))
    return "\n".join(lines) + "\n"


def load_results(obj, analysis, study):
    """Result pipeline from result.vtu, summary as a spreadsheet."""
    doc = obj.Document
    out = {}
    vtu = os.path.join(study, "result.vtu")
    if os.path.isfile(vtu):
        pipe = None
        for r in obj.Results:
            if r.isDerivedFrom("Fem::FemPostPipeline"):
                pipe = r
        create = pipe is None
        if create:
            pipe = doc.addObject("Fem::FemPostPipeline", obj.Name + "Result")
            analysis.addObject(pipe)
            obj.Results = obj.Results + [pipe]
        pipe.read(vtu)
        if create and App.GuiUp:
            vo = pipe.ViewObject
            vo.DisplayMode = "Surface"
            fields = vo.getEnumerationsOfProperty("Field")
            for want in ("Displacement", "von Mises Stress"):
                if want in fields:
                    vo.Field = want
                    break
    else:
        App.Console.PrintError("code_aster: no result.vtu in %s\n" % study)
    sp = os.path.join(study, "summary.json")
    if os.path.isfile(sp):
        with open(sp) as f:
            s = json.load(f)
        out["summary"] = s
        out["text"] = summary_text(s)
        sheet = None
        for r in obj.Results:
            if r.isDerivedFrom("Spreadsheet::Sheet"):
                sheet = r
        if sheet is None:
            sheet = doc.addObject("Spreadsheet::Sheet", obj.Name + "Summary")
            sheet.Label = obj.Label + " summary"
            analysis.addObject(sheet)
            obj.Results = obj.Results + [sheet]
        sheet.clearAll()
        for i, line in enumerate(out["text"].splitlines()):
            sheet.set("A%d" % (i + 1), "'" + line)
    doc.recompute()
    return out


if App.GuiUp:
    import FreeCADGui
    from PySide import QtCore, QtGui
    from femtaskpanels import base_femlogtaskpanel
    from femviewprovider import view_base_femobject

    ICONDIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                           "Resources", "icons")

    class ViewProviderAster(view_base_femobject.VPBaseFemObject):
        def getIcon(self):
            return os.path.join(ICONDIR, "MB_Aster.svg")

        def setEdit(self, vobj, mode=0):
            FreeCADGui.Control.showDialog(AsterTaskPanel(vobj.Object))
            return True

        def unsetEdit(self, vobj, mode=0):
            FreeCADGui.Control.closeDialog()
            return True

        def doubleClicked(self, vobj):
            if FreeCADGui.Control.activeDialog():
                FreeCADGui.Control.closeDialog()
            vobj.Document.setEdit(vobj.Object.Name)
            return True

    class AsterTaskPanel(base_femlogtaskpanel._BaseLogTaskPanel):
        def __init__(self, obj):
            super().__init__(obj, AsterTools(obj))
            w = QtGui.QWidget()
            w.setWindowTitle("code_aster (Salome-Meca)")
            lay = QtGui.QVBoxLayout(w)
            form = QtGui.QFormLayout()
            self.cb_type = QtGui.QComboBox()
            self.cb_type.addItems(obj.getEnumerationsOfProperty("AnalysisType"))
            form.addRow("Analysis type", self.cb_type)
            self.cb_mesher = QtGui.QComboBox()
            self.cb_mesher.addItems(obj.getEnumerationsOfProperty("Mesher"))
            form.addRow("Mesh", self.cb_mesher)
            self.le_salome = QtGui.QLineEdit()
            form.addRow("SALOME launcher", self.le_salome)
            self.le_aster = QtGui.QLineEdit()
            form.addRow("run_aster", self.le_aster)
            lay.addLayout(form)
            row = QtGui.QHBoxLayout()
            self.pb_write = QtGui.QPushButton("Write study")
            self.pb_open = QtGui.QPushButton("Open study folder")
            self.pb_comm = QtGui.QPushButton("Edit .comm")
            for b in (self.pb_write, self.pb_comm, self.pb_open):
                row.addWidget(b)
            lay.addLayout(row)
            self.text_log = QtGui.QTextEdit()
            self.text_log.setReadOnly(True)
            self.text_log.setMinimumHeight(220)
            lay.addWidget(self.text_log)
            self.text_time = QtGui.QLabel("Time: 0.0 s")
            lay.addWidget(self.text_time)
            hint = QtGui.QLabel("Apply runs the whole pipeline: export, mesh (SALOME), code_aster, "
                                "results. The study folder can also be opened in Salome-Meca "
                                "(mesh: salome_mesh.py, commands: study.comm).")
            hint.setWordWrap(True)
            lay.addWidget(hint)
            self.form = w
            self.prepared = False
            self.get_object_params()
            self.setup_connections()
            self.pb_write.clicked.connect(self.write_only)
            self.pb_open.clicked.connect(self.open_folder)
            self.pb_comm.clicked.connect(self.edit_comm)

        def get_object_params(self):
            o = self.obj
            self.cb_type.setCurrentIndex(self.cb_type.findText(o.AnalysisType))
            self.cb_mesher.setCurrentIndex(self.cb_mesher.findText(o.Mesher))
            self.le_salome.setText(o.SalomeCommand)
            self.le_aster.setText(o.RunAsterCommand)

        def set_object_params(self):
            o = self.obj
            o.AnalysisType = self.cb_type.currentText()
            o.Mesher = self.cb_mesher.currentText()
            o.SalomeCommand = self.le_salome.text().strip() or "salome"
            o.RunAsterCommand = self.le_aster.text().strip() or "run_aster"
            p = prefs()
            p.SetString("SalomeCommand", o.SalomeCommand)
            p.SetString("RunAsterCommand", o.RunAsterCommand)

        def write_only(self):
            self.set_object_params()
            try:
                self.tool.prepare()
                self.write_log("Study written to %s\n" % self.tool.study,
                               QtGui.QColor("darkgreen"))
            except Exception as e:
                self.write_log("Export failed: %s\n" % e, QtGui.QColor("red"))

        def open_folder(self):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.tool.study))

        def edit_comm(self):
            if os.path.isfile(self.tool.model_file):
                QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.tool.model_file))

        def process_finished(self, code, status):
            super().process_finished(code, status)
            if self.tool.summary_text:
                self.write_log("\n" + self.tool.summary_text, QtGui.QColor("black"))
