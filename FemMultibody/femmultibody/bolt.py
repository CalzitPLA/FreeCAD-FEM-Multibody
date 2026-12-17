# SPDX-License-Identifier: LGPL-2.1-or-later
"""Bolt connector: a beam with optional preload between two or more faces."""

import FreeCAD as App
from FreeCAD import Base

from femobjects import base_fempythonobject

_PropHelper = base_fempythonobject._PropHelper

TYPE = "Fem::ConstraintMultibodyBolt"


class ConstraintMultibodyBolt(base_fempythonobject.BaseFemPythonObject):
    """References:

    * a hole wall (cylindrical face) or hole edge (circle): defines the axis
    * the flat faces under the head and under the nut: coupled to the bolt
      within the head diameter (normal, preloaded bolt)
    * or, without flat faces, the hole walls themselves (pin-type connection)
    """

    Type = TYPE

    def __init__(self, obj):
        super().__init__(obj)
        for prop in self._get_properties():
            prop.add_to_object(obj)

    def _get_properties(self):
        g = "Bolt"
        return [
            _PropHelper(type="App::PropertyLength", name="Diameter", group=g,
                        doc="Shank diameter; 0 = diameter of the smallest selected hole",
                        value="0 mm"),
            _PropHelper(type="App::PropertyLength", name="HeadDiameter", group=g,
                        doc="Diameter of the bearing area under head and nut (washer); "
                            "0 = 1.8 x shank diameter", value="0 mm"),
            _PropHelper(type="App::PropertyForce", name="Preload", group=g,
                        doc="Axial preload applied in a first step, then locked; 0 = no preload",
                        value="0 N"),
            _PropHelper(type="App::PropertyPressure", name="YoungsModulus", group=g,
                        doc="Young's modulus of the bolt", value="210000 MPa"),
            _PropHelper(type="App::PropertyFloat", name="PoissonRatio", group=g,
                        doc="Poisson's ratio of the bolt", value=0.3),
            _PropHelper(type="App::PropertyDensity", name="Density", group=g,
                        doc="Density of the bolt (frequency analyses)", value="7850 kg/m^3"),
        ]

    def onDocumentRestored(self, obj):
        for prop in self._get_properties():
            try:
                obj.getPropertyByName(prop.name)
            except Base.PropertyError:
                prop.add_to_object(obj)


def make(doc, name="Bolt"):
    obj = doc.addObject("Fem::ConstraintPython", name)
    ConstraintMultibodyBolt(obj)
    if App.GuiUp:
        ViewProviderBolt(obj.ViewObject)
    return obj


if App.GuiUp:
    import os
    import FreeCADGui
    from PySide import QtGui
    from femviewprovider import view_base_femconstraint
    from femtaskpanels import base_femtaskpanel
    from femguiutils import selection_widgets

    ICONDIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "Resources", "icons")

    class ViewProviderBolt(view_base_femconstraint.VPBaseFemConstraint):
        def __init__(self, vobj):
            super().__init__(vobj)
            mat = vobj.ShapeAppearance[0]
            mat.DiffuseColor = (0.85, 0.45, 0.0, 0.0)
            vobj.ShapeAppearance = mat

        def getIcon(self):
            return os.path.join(ICONDIR, "MB_Bolt.svg")

        def attach(self, vobj):
            super().attach(vobj)
            vobj.loadSymbol(os.path.join(vobj.ResourceSymbolDir, "ConstraintTie.iv"))

        def setEdit(self, vobj, mode=0):
            return view_base_femconstraint.VPBaseFemConstraint.setEdit(self, vobj, mode, BoltTaskPanel)

    class BoltTaskPanel(base_femtaskpanel._BaseTaskPanel):
        """Face selection plus the bolt parameters."""

        def __init__(self, obj):
            super().__init__(obj)
            self.selectionWidget = selection_widgets.GeometryElementsSelection(
                obj.References, ["Face", "Edge"], False, False)
            w = QtGui.QWidget()
            w.setWindowTitle("Bolt")
            lay = QtGui.QFormLayout(w)
            ui = FreeCADGui.UiLoader()
            self.qs = {}
            for prop, label in (("Diameter", "Diameter (0 = from hole)"),
                                ("HeadDiameter", "Head diameter (0 = 1.8 d)"), ("Preload", "Preload"),
                                ("YoungsModulus", "Young's modulus"), ("Density", "Density")):
                box = ui.createWidget("Gui::QuantitySpinBox")
                box.setProperty("value", getattr(obj, prop))
                box.setProperty("minimum", 0.0)
                box.setProperty("maximum", 1e12)
                FreeCADGui.ExpressionBinding(box).bind(obj, prop)
                lay.addRow(label, box)
                self.qs[prop] = box
            self.nu = QtGui.QDoubleSpinBox()
            self.nu.setRange(0.0, 0.499)
            self.nu.setDecimals(3)
            self.nu.setSingleStep(0.01)
            self.nu.setValue(obj.PoissonRatio)
            lay.addRow("Poisson's ratio", self.nu)
            hint = QtGui.QLabel(
                "Select one hole wall or hole edge (defines the axis), plus the flat faces "
                "under the head and under the nut. Without flat faces the hole walls of "
                "all clamped parts are coupled instead (pin-type connection).")
            hint.setWordWrap(True)
            lay.addRow(hint)
            self.form = [self.selectionWidget, w]

        def accept(self):
            n = len(self.selectionWidget.references)
            if n == 0:
                QtGui.QMessageBox.warning(None, "Bolt", "Select the hole and the bearing faces.")
                return False
            for prop, box in self.qs.items():
                setattr(self.obj, prop, box.property("value"))
            self.obj.PoissonRatio = self.nu.value()
            self.obj.References = self.selectionWidget.references
            self.selectionWidget.finish_selection()
            return super().accept()

        def reject(self):
            self.selectionWidget.finish_selection()
            return super().reject()
