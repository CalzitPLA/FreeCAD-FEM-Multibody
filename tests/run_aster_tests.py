#!/usr/bin/env python3
"""code_aster route tests (FreeCAD meshes or SALOME -> MED -> code_aster).

    python3 run_aster_tests.py [--salome CMD] /path/to/run_aster [case ...]

Each case is exported with FreeCADCmd (aster_export.py), solved with
runner.py and checked against the reference values below (CalculiX results or
theory).  Cases: tie modal bolt1 contact fricd bolt2 (bolt2 takes ~7 min).
--salome CMD meshes the parts in SALOME instead (CMD = SALOME launcher, e.g. the
Salome-Meca container wrapper); the study folders then end in "_salome".
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FREECADCMD = os.environ.get("MB_FREECADCMD", "flatpak run --command=FreeCADCmd org.freecad.FreeCAD").split()


def export(case, mesher="freecad"):
    env = {"MB_CASE": case, "MB_MESHER": mesher, "MB_SUFFIX": "_salome" if mesher == "salome" else ""}
    cmd = list(FREECADCMD)
    if cmd[0] == "flatpak":           # flatpak run --env=... --command=FreeCADCmd app
        cmd[2:2] = ["--env=%s=%s" % kv for kv in env.items()]
    subprocess.run(cmd + ["aster_export.py"], cwd=HERE, env=dict(os.environ, **env),
                   stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True)
    return os.path.join(HERE, "out", "aster_" + case + env["MB_SUFFIX"])


def stage_pull(study):
    """fricd: press first (time 0..1), then pull by a prescribed displacement (1..2)."""
    p = os.path.join(study, "study.comm")
    s = open(p).read()
    rep = [("times = DEFI_LIST_REEL(DEBUT=0.0, INTERVALLE=_F(JUSQU_A=1.0, NOMBRE=10))",
            "times = DEFI_LIST_REEL(DEBUT=0.0, INTERVALLE=(_F(JUSQU_A=1.0, NOMBRE=5), "
            "_F(JUSQU_A=2.0, NOMBRE=10)))\nramp_p = DEFI_FONCTION(NOM_PARA='INST', "
            "VALE=(0.0, 0.0, 1.0, 1.0, 2.0, 1.0))"),
           ("ramp_load = DEFI_FONCTION(NOM_PARA='INST', VALE=(0.0, 0.0, 1.0, 1.0))",
            "ramp_load = DEFI_FONCTION(NOM_PARA='INST', VALE=(0.0, 0.0, 1.0, 0.0, 2.0, 1.0))"),
           ("    excit.append(_F(CHARGE=loads, FONC_MULT=ramp_load))",
            "    excit.append(_F(CHARGE=loads, FONC_MULT=ramp_p))"),
           ("res = solve({}, 1.0)\nTIMES = [1.0]\nSTEP_NAMES = ['loads']",
            "res = solve({}, 2.0)\nTIMES = [1.0, 2.0]\nSTEP_NAMES = ['press', 'pull']")]
    for a, b in rep:
        assert a in s, a[:50]
        s = s.replace(a, b)
    open(p, "w").write(s)


def solve(study, run_aster, salome=None):
    cmd = [sys.executable, "-I", "runner.py", ".", "--run-aster", run_aster]
    if salome:
        cmd += ["--salome", salome]
    r = subprocess.run(cmd, cwd=study, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(os.path.join(study, "summary.json")) as f:
        return r.returncode, json.load(f)


def check(name, value, expected, rtol=None, atol=None):
    tol = rtol * abs(expected) if rtol is not None else atol
    ok = abs(value - expected) <= tol
    print("CHECK %-48s %12.5g  expected %12.5g  (tol %g)  %s"
          % (name, value, expected, tol, "OK" if ok else "FAIL"))
    return ok


def main():
    argv = sys.argv[1:]
    salome = None
    if "--salome" in argv:
        i = argv.index("--salome")
        salome = argv[i + 1]
        del argv[i:i + 2]
    run_aster = argv[0]
    cases = argv[1:] or ["tie", "modal", "bolt1", "contact", "fricd", "bolt2"]
    allok = True
    for case in cases:
        print("== " + case)
        study = export(case, "salome" if salome else "freecad")
        if case == "modal":
            p = os.path.join(study, "study.comm")
            text = open(p).read()           # read first: open(p, "w") truncates
            open(p, "w").write(text.replace("NMAX_FREQ=10", "NMAX_FREQ=4"))
        if case == "fricd":
            stage_pull(study)
        rc, s = solve(study, run_aster, salome)
        ok = rc == 0
        reac = {(r["constraint"], r["step"]): r for r in s.get("reactions", [])}
        bolts = {b["step"]: b for b in s.get("bolts", [])}
        if case == "tie":
            ok &= check("tip deflection (CalculiX 0.75761 mm)", -s["fields"]["displacement_min"][2], 0.75761, 0.005)
            ok &= check("support reaction Fz", reac[("Fixed", "loads")]["fz"], 100.0, 0.001)
        elif case == "modal":
            ok &= check("f1 (CalculiX 209.52 Hz)", s["frequencies"][0], 209.52, 0.002)
        elif case == "bolt1":
            ok &= check("bolt shear = load", bolts["loads"]["shear"], 1000.0, 0.01)
        elif case == "contact":
            ok &= check("bottom reaction Fz", reac[("Bottom", "loads")]["fz"], 16000.0, 0.001)
        elif case == "fricd":
            ok &= check("sliding friction force = mu N", -reac[("Bottom", "pull")]["fx"], 3200.0, 0.01)
        elif case == "bolt2":
            ok &= check("bolt force after preload", bolts["preload"]["axial"], 10000.0, 0.01)
            ok &= check("bolt force after loading (CalculiX 9914 N)", bolts["loads"]["axial"], 9914.0, 0.03)
            ok &= check("bolt shear: friction carries the load (< 50 N)", bolts["loads"]["shear"], 0.0, atol=50.0)
            ok &= check("support reaction Fx", -reac[("Fixed", "loads")]["fx"], 1000.0, 0.001)
        print("RESULT", "PASS" if ok else "FAIL")
        allok &= ok
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
