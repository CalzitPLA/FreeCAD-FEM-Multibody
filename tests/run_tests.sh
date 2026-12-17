#!/bin/sh
# Headless tests of Multibody FEM.  Usage:  tests/run_tests.sh [FreeCADCmd command]
# Default: the FreeCAD Flatpak.  Results and solver files go to tests/out/.
cd "$(dirname "$0")"
FC=${1:-"flatpak run --command=FreeCADCmd org.freecad.FreeCAD"}
for t in test_tie.py test_contact.py test_detect.py test_modal.py "test_bolt.py 1" "test_bolt.py 2"; do
    echo "== $t"
    $FC $t 2>&1 | grep -E "^CHECK|^RESULT|Traceback|Error:" | sort -u
done
