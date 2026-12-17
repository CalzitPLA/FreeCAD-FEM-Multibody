# SPDX-License-Identifier: LGPL-2.1-or-later
"""Solver object "Multibody CalculiX": the CalculiX solver of FreeCAD 1.1,
extended to analyses with several separately meshed parts."""

import FreeCAD as App
from FreeCAD import Base

from femobjects import base_fempythonobject
from femobjects.solver_calculix import SolverCalculiX

_PropHelper = base_fempythonobject._PropHelper

TYPE = "Fem::SolverMultibodyCcx"
ANALYSIS_TYPES = ["static", "frequency", "buckling"]


class SolverMultibodyCcx(SolverCalculiX):
    Type = TYPE

    def __init__(self, obj):
        super().__init__(obj)
        for prop in self._own_properties():
            prop.add_to_object(obj)
        obj.AnalysisType = ANALYSIS_TYPES
        obj.AnalysisType = "static"
        obj.TimeInitialIncrement = "0.1 s"
        obj.TimeMinimumIncrement = "1e-6 s"

    @staticmethod
    def _own_properties():
        return [
            _PropHelper(
                type="App::PropertyIntegerConstraint", name="EquationSolverThreads",
                group="Solver",
                doc="Threads for the equation solver (CCX_NPROC_EQUATION_SOLVER). 1 is the "
                    "safe default: with SPOOLES, several threads gave silently wrong results "
                    "in tests with CalculiX 2.23.",
                value=(1, 1, 256, 1)),
        ]

    def onDocumentRestored(self, obj):
        current = obj.AnalysisType
        super().onDocumentRestored(obj)
        for prop in self._own_properties():
            try:
                obj.getPropertyByName(prop.name)
            except Base.PropertyError:
                prop.add_to_object(obj)
        obj.AnalysisType = ANALYSIS_TYPES
        obj.AnalysisType = current if current in ANALYSIS_TYPES else "static"


def make(doc, name="SolverMultibody"):
    obj = doc.addObject("Fem::FemSolverObjectPython", name)
    SolverMultibodyCcx(obj)
    if App.GuiUp:
        ViewProviderSolverMultibody(obj.ViewObject)
    return obj


if App.GuiUp:
    import os
    import FreeCADGui
    from femviewprovider import view_solver_calculix
    from femtaskpanels import task_solver_calculix, base_femlogtaskpanel

    ICONDIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Resources", "icons")

    class ViewProviderSolverMultibody(view_solver_calculix.VPSolverCalculiX):
        def getIcon(self):
            return os.path.join(ICONDIR, "MB_Solver.svg")

        def setEdit(self, vobj, mode=0):
            FreeCADGui.Control.showDialog(MultibodyTaskPanel(vobj.Object))
            return True

    class MultibodyTaskPanel(task_solver_calculix._TaskPanel):
        """The CalculiX solver panel, driven by the multibody tools."""

        def __init__(self, obj):
            from . import tools
            base_femlogtaskpanel._BaseLogTaskPanel.__init__(self, obj, tools.MultibodyTools(obj))
            self.form = FreeCADGui.PySideUic.loadUi(
                App.getHomePath() + "Mod/Fem/Resources/ui/SolverCalculiX.ui")
            self.form.setWindowTitle("Multibody CalculiX")
            self.text_log = self.form.te_output
            self.text_time = self.form.l_time
            self.prepared = False
            self.run_complete = False
            self.setup_connections()

        def process_finished(self, code, status):
            super().process_finished(code, status)
            from PySide import QtGui
            from femtools.femutils import getOutputWinColor
            summary = getattr(self.tool, "summary_text", "")
            if summary:
                self.write_log("\n" + summary, QtGui.QColor(getOutputWinColor("Text")))
