# SPDX-License-Identifier: LGPL-2.1-or-later
"""Adds the Multibody commands to the FEM workbench: at the end of its Solve
toolbar and Solve menu (via a workbench manipulator, the FreeCAD 1.x way to
extend another workbench; manipulators cannot create new toolbars)."""


def _multibody_setup():
    import FreeCAD as App
    import FreeCADGui as Gui

    try:
        from femmultibody import commands
        commands.register()
    except Exception as e:  # never break FreeCAD start-up
        App.Console.PrintError("Multibody FEM: could not register commands: %s\n" % e)
        return

    def fem_active():
        # name() needs the C++ side of the workbench, which is not set while the
        # manipulator runs; the Python class name is
        try:
            return type(Gui.activeWorkbench()).__name__ == "FemWorkbench"
        except Exception:
            return False

    class MultibodyManipulator:
        def modifyToolBars(self):
            if not fem_active():
                return []
            return [{"append": c, "toolBar": "Solve"} for c in commands.TOOLBAR]

        def modifyMenuBar(self):
            if not fem_active():
                return []
            items = [c for c in commands.MENU if c != "Separator"]
            out = []
            prev = "FEM_SolverCalculiX"          # chain the items after CalculiX in "Solve"
            for c in items:
                out.append({"append": c, "menuItem": prev})
                prev = c
            return out

    Gui.MultibodyFemManipulator = MultibodyManipulator()
    Gui.addWorkbenchManipulator(Gui.MultibodyFemManipulator)


_multibody_setup()
