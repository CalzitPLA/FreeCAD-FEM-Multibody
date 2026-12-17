# SPDX-License-Identifier: LGPL-2.1-or-later
"""GUI commands of the Multibody toolbar (added to the FEM workbench)."""

import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

ICONDIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Resources", "icons")


def icon(name):
    return os.path.join(ICONDIR, name + ".svg")


def active_analysis(create=False):
    import FemGui
    an = FemGui.getActiveAnalysis()
    if an is None and create and App.ActiveDocument:
        import ObjectsFem
        an = ObjectsFem.makeAnalysis(App.ActiveDocument, "Analysis")
        FemGui.setActiveAnalysis(an)
    return an


def multibody_solver(analysis):
    """The selected multibody solver of the analysis, else the first one."""
    from .solver import TYPE
    from .aster.solver import TYPE as ATYPE
    types = (TYPE, ATYPE)
    sel = [o for o in selected_objects() if getattr(getattr(o, "Proxy", None), "Type", "") in types]
    if sel and sel[0] in analysis.Group:
        return sel[0]
    for o in analysis.Group:
        if getattr(getattr(o, "Proxy", None), "Type", "") in types:
            return o
    return None


def selected_objects():
    return [s.Object for s in Gui.Selection.getSelectionEx()]


class _Base:
    def IsActive(self):
        return App.ActiveDocument is not None


class SolverCommand(_Base):
    def GetResources(self):
        return {"Pixmap": icon("MB_Solver"), "MenuText": "Multibody solver (CalculiX)",
                "ToolTip": "Add the CalculiX solver for assemblies of separately meshed parts "
                           "to the active analysis (creates an analysis if there is none)."}

    def Activated(self):
        from . import solver
        doc = App.ActiveDocument
        an = active_analysis(create=True)
        doc.openTransaction("Multibody solver")
        s = solver.make(doc)
        an.addObject(s)
        doc.commitTransaction()
        doc.recompute()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(s)


class AsterSolverCommand(_Base):
    def GetResources(self):
        return {"Pixmap": icon("MB_Aster"), "MenuText": "code_aster solver (Salome-Meca)",
                "ToolTip": "Add a solver that exports the analysis, meshes the parts in SALOME "
                           "(Salome-Meca) and solves with code_aster."}

    def Activated(self):
        from .aster import solver
        doc = App.ActiveDocument
        an = active_analysis(create=True)
        doc.openTransaction("code_aster solver")
        s = solver.make(doc)
        an.addObject(s)
        doc.commitTransaction()
        doc.recompute()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(s)


class MeshPartsCommand(_Base):
    def GetResources(self):
        return {"Pixmap": icon("MB_Mesh"), "MenuText": "Mesh parts",
                "ToolTip": "Give every selected part (or every visible solid) its own Gmsh mesh "
                           "in the active analysis."}

    def Activated(self):
        from . import meshing
        doc = App.ActiveDocument
        an = active_analysis(create=True)
        objs = meshing.part_objects(doc, selected_objects())
        if not objs:
            QtGui.QMessageBox.information(None, "Mesh parts", "No solid parts found.")
            return
        d = QtGui.QDialog(Gui.getMainWindow())
        d.setWindowTitle("Mesh parts")
        lay = QtGui.QFormLayout(d)
        lay.addRow(QtGui.QLabel("Parts: " + ", ".join(o.Label for o in objs)))
        size = QtGui.QDoubleSpinBox()
        size.setRange(0.001, 1e6)
        size.setDecimals(3)
        size.setSuffix(" mm")
        size.setValue(meshing.suggested_size(objs))
        lay.addRow("Maximum element size", size)
        order = QtGui.QComboBox()
        order.addItems(["2nd", "1st"])
        lay.addRow("Element order", order)
        bb = QtGui.QDialogButtonBox(QtGui.QDialogButtonBox.Ok | QtGui.QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        lay.addRow(bb)
        if d.exec_() != QtGui.QDialog.Accepted:
            return
        QtGui.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        doc.openTransaction("Mesh parts")
        try:
            def report(o, m, err):
                App.Console.PrintMessage("Mesh %s: %s\n" % (o.Label, err or "%d nodes, %d volumes"
                                         % (m.FemMesh.NodeCount, m.FemMesh.VolumeCount)))
                QtGui.QApplication.processEvents()
            res = meshing.mesh_parts(doc, an, objs, size.value(), order.currentText(), report)
        finally:
            doc.commitTransaction()
            QtGui.QApplication.restoreOverrideCursor()
        bad = [(o.Label, e) for o, m, e in res if e]
        if bad:
            QtGui.QMessageBox.warning(None, "Mesh parts", "\n".join("%s: %s" % b for b in bad))


class DetectCommand(_Base):
    def GetResources(self):
        return {"Pixmap": icon("MB_Detect"), "MenuText": "Connect touching parts",
                "ToolTip": "Find faces of different parts that touch and connect each pair with "
                           "a Tie (bonded) or a Contact."}

    def Activated(self):
        from . import detect, meshing
        doc = App.ActiveDocument
        an = active_analysis(create=False)
        if an is None:
            QtGui.QMessageBox.information(None, "Connect parts", "Activate an analysis first.")
            return
        objs = [o for o in selected_objects() if hasattr(o, "Shape") and o.Shape.Solids]
        if len(objs) < 2:
            objs = [m.Shape for m in an.Group
                    if m.isDerivedFrom("Fem::FemMeshObject") and getattr(m, "Shape", None)]
        if len(objs) < 2:
            objs = meshing.part_objects(doc)
        if len(objs) < 2:
            QtGui.QMessageBox.information(None, "Connect parts", "Need at least two parts.")
            return
        d = QtGui.QDialog(Gui.getMainWindow())
        d.setWindowTitle("Connect touching parts")
        lay = QtGui.QFormLayout(d)
        lay.addRow(QtGui.QLabel("Parts: " + ", ".join(o.Label for o in objs)))
        kind = QtGui.QComboBox()
        kind.addItems(["Tie (bonded, linear)", "Contact (frictionless)", "Contact with friction"])
        lay.addRow("Connection", kind)
        mu = QtGui.QDoubleSpinBox()
        mu.setRange(0.0, 2.0)
        mu.setSingleStep(0.05)
        mu.setValue(0.2)
        lay.addRow("Friction coefficient", mu)
        tol = QtGui.QDoubleSpinBox()
        tol.setRange(1e-6, 1e3)
        tol.setDecimals(4)
        tol.setSuffix(" mm")
        tol.setValue(detect.default_tolerance(objs))
        lay.addRow("Gap tolerance", tol)
        bb = QtGui.QDialogButtonBox(QtGui.QDialogButtonBox.Ok | QtGui.QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        lay.addRow(bb)
        if d.exec_() != QtGui.QDialog.Accepted:
            return
        QtGui.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            pairs = detect.find_pairs(objs, tol.value(), progress=QtGui.QApplication.processEvents)
            doc.openTransaction("Connect parts")
            k = kind.currentIndex()
            made = detect.connect(doc, an, pairs, "tie" if k == 0 else "contact",
                                  friction=mu.value() if k == 2 else 0.0)
            doc.commitTransaction()
        finally:
            QtGui.QApplication.restoreOverrideCursor()
        App.Console.PrintMessage("Multibody: %d touching face pairs, %d connections created.\n"
                                 % (len(pairs), len(made)))
        QtGui.QMessageBox.information(None, "Connect parts", "%d touching face pairs found, "
                                      "%d new connections created." % (len(pairs), len(made)))


class BoltCommand(_Base):
    def GetResources(self):
        return {"Pixmap": icon("MB_Bolt"), "MenuText": "Bolt",
                "ToolTip": "Bolt connector with optional preload. Select a hole wall or hole edge "
                           "and the flat faces under head and nut first (or only the hole walls "
                           "for a pin-type connection)."}

    def Activated(self):
        from . import bolt
        doc = App.ActiveDocument
        an = active_analysis(create=True)
        refs = []
        for s in Gui.Selection.getSelectionEx():
            faces = tuple(n for n in s.SubElementNames if n.startswith(("Face", "Edge")))
            if faces:
                refs.append((s.Object, faces))
        doc.openTransaction("Bolt")
        b = bolt.make(doc)
        b.References = refs
        an.addObject(b)
        doc.commitTransaction()
        doc.recompute()
        Gui.Selection.clearSelection()
        Gui.ActiveDocument.setEdit(b.Name)


class RunCommand(_Base):
    def GetResources(self):
        return {"Pixmap": icon("MB_Run"), "MenuText": "Run multibody solver",
                "ToolTip": "Run the selected multibody solver (CalculiX or code_aster) of the "
                           "active analysis: write the input, solve, load the results."}

    def IsActive(self):
        an = App.ActiveDocument and active_analysis()
        return bool(an and multibody_solver(an))

    def Activated(self):
        from .solver import MultibodyTaskPanel, TYPE
        from .aster.solver import AsterTaskPanel
        s = multibody_solver(active_analysis())
        if Gui.Control.activeDialog():
            Gui.Control.closeDialog()
        cls = MultibodyTaskPanel if s.Proxy.Type == TYPE else AsterTaskPanel
        panel = cls(s)
        Gui.Control.showDialog(panel)
        panel.apply()          # same as pressing Apply: write, solve, load results


class ExampleCommand(_Base):
    def GetResources(self):
        return {"Pixmap": icon("MB_Workbench"), "MenuText": "Example: bolted lap joint",
                "ToolTip": "Build a ready-to-run example: two plates, one preloaded bolt, "
                           "frictional contact."}

    def IsActive(self):
        return True

    def Activated(self):
        from . import examples
        doc = App.newDocument("BoltedJoint")
        examples.bolted_lap_joint(doc)
        Gui.SendMsgToActiveView("ViewFit")
        Gui.ActiveDocument.ActiveView.viewIsometric()


COMMANDS = {
    "MB_Solver": SolverCommand(),
    "MB_SolverAster": AsterSolverCommand(),
    "MB_MeshParts": MeshPartsCommand(),
    "MB_Detect": DetectCommand(),
    "MB_Bolt": BoltCommand(),
    "MB_Run": RunCommand(),
    "MB_Example": ExampleCommand(),
}
TOOLBAR = ["MB_MeshParts", "MB_Detect", "MB_Bolt", "MB_Solver", "MB_SolverAster", "MB_Run"]
MENU = ["MB_MeshParts", "MB_Detect", "MB_Bolt", "Separator", "MB_Solver", "MB_SolverAster",
        "MB_Run", "Separator", "MB_Example"]


def register():
    for name, cmd in COMMANDS.items():
        Gui.addCommand(name, cmd)
