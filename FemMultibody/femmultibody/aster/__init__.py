# SPDX-License-Identifier: LGPL-2.1-or-later
"""FreeCAD -> Salome-Meca (SALOME geometry + mesh) -> code_aster pipeline.

Files of a study directory (all written by ``export.py``):

  study.json        parts, groups, materials, loads, connections, settings
  parts/<P>.brep    geometry of every part, global placement
  mesh_data.json    FreeCAD meshes (only for the "FreeCAD meshes" route)
  study.comm        code_aster command file (``comm.py``)
  study.export      run_aster job description
  mesh.med          the assembly mesh (SALOME: ``salome_mesh.py``,
                    or ``med_from_freecad.py`` from the FreeCAD meshes)
  result.rmed       code_aster results;  result.vtu  for FreeCAD;
  summary.json      reactions, bolt forces, frequencies
"""
