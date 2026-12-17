# SPDX-License-Identifier: LGPL-2.1-or-later
"""Run the multibody CalculiX solver: write, solve, load results."""

import os

from PySide.QtCore import QProcessEnvironment, QThread

import FreeCAD as App

from femsolver import settings
from femsolver.calculix import calculixtools

from . import ccxwriter, results

JOB = "multibody"


class MultibodyTools(calculixtools.CalculiXTools):
    """Same life cycle as FreeCAD's CalculiX tools (prepare, compute,
    update_properties); only the input writer and the post-processing differ."""

    name = "CalculiX (multibody)"

    def __init__(self, obj):
        super().__init__(obj)
        self.summary_text = ""
        self.warnings = []

    def prepare(self):
        self._clear_results()
        for f in (JOB + "_summary.txt",):
            p = os.path.join(self.obj.WorkingDirectory, f)
            if os.path.isfile(p):
                os.remove(p)
        w = ccxwriter.CcxWriter(self.analysis, self.obj, self.obj.WorkingDirectory, JOB)
        self.model_file = w.write()
        self.input_deck = JOB
        self.warnings = list(w.warnings)
        for msg in self.warnings:
            App.Console.PrintWarning("Multibody: %s\n" % msg)
        App.Console.PrintMessage("Multibody: input written to %s\n" % self.model_file)

    def compute(self):
        self._clear_results()
        ccx_bin = settings.get_binary("Calculix")
        env = QProcessEnvironment.systemEnvironment()
        num_cpu = self.fem_param.GetGroup("Ccx").GetInt("AnalysisNumCPUs", QThread.idealThreadCount())
        eq = str(max(1, int(getattr(self.obj, "EquationSolverThreads", 1))))
        env.insert("OMP_NUM_THREADS", str(num_cpu))
        env.insert("CCX_NPROC_EQUATION_SOLVER", eq)
        env.insert("PASTIX_MIXED_PRECISION", "1" if self.obj.PastixMixedPrecision else "0")
        self.process.setProcessEnvironment(env)
        self.process.setWorkingDirectory(self.obj.WorkingDirectory)
        self.process.start(ccx_bin, ["-i", os.path.join(self.obj.WorkingDirectory, self.input_deck)])
        return self.process

    def update_properties(self):
        wd = self.obj.WorkingDirectory
        frd = os.path.join(wd, self.input_deck + ".frd")
        if os.path.isfile(frd) and os.path.getsize(frd) > 0:
            super().update_properties()
            for r in self.obj.Results:          # show the final state
                if r.isDerivedFrom("Fem::FemPostPipeline") and hasattr(r, "Frame"):
                    frames = r.getEnumerationsOfProperty("Frame")
                    if frames:
                        r.Frame = frames[-1]
        else:
            App.Console.PrintError("Multibody: CalculiX wrote no results (%s).\n" % frd)
        try:
            res = results.summarize(wd, JOB)
        except Exception as e:      # results are still usable without the summary
            App.Console.PrintWarning("Multibody: summary failed: %s\n" % e)
            return
        self.summary_text = res["text"]
        App.Console.PrintMessage(res["text"])
        self._summary_sheet(res)
        self._mark_failed_run(res)

    def _summary_sheet(self, res):
        doc = self.obj.Document
        sheet = None
        for r in self.obj.Results:
            if r.isDerivedFrom("Spreadsheet::Sheet"):
                sheet = r
        if sheet is None:
            sheet = doc.addObject("Spreadsheet::Sheet", self.obj.Name + "Summary")
            sheet.Label = self.obj.Label + " summary"
            self.analysis.addObject(sheet)
            self.obj.Results = self.obj.Results + [sheet]
        results.to_spreadsheet(doc, sheet, res)

    def _mark_failed_run(self, res):
        sta = os.path.join(self.obj.WorkingDirectory, JOB + ".sta")
        log = ""
        if os.path.isfile(sta):
            with open(sta) as f:
                log = f.read()
        if "too many cutbacks" in log.lower():
            App.Console.PrintError("Multibody: CalculiX did not converge (too many cutbacks); "
                                   "the results are the last converged increment.\n")
