# SPDX-License-Identifier: LGPL-2.1-or-later
"""Run the pipeline stages of a study directory (standard library only).

    python3 runner.py STUDYDIR [--stage all|mesh|solve]
                      [--salome "salome"] [--run-aster "run_aster"]
                      [--aster-python PATH]

mesh   SALOME:  <salome> -t salome_mesh.py args:STUDYDIR       -> mesh.med
       or, if study.json says "mesher": "freecad":
                <aster-python> med_from_freecad.py mesh_data.json mesh.med
solve  <run-aster> study.export   -> result.rmed, study.mess, summary.json, result.vtu

--salome and --run-aster may be full command lines, e.g. a Salome-Meca
container launcher:  --salome "/opt/salome_meca/launcher" --run-aster
"/opt/salome_meca/launcher shell -- run_aster".
"""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import time


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg))
    sys.stdout.flush()


def run(cmd, cwd, logfile=None):
    log("$ " + " ".join(shlex.quote(c) for c in cmd))
    with subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace") as p:
        out = open(logfile, "w") if logfile else None
        for line in p.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            if out:
                out.write(line)
        if out:
            out.close()
        return p.wait()


def find_exe(cmd):
    parts = shlex.split(cmd)
    if not parts:
        return None
    exe = parts[0]
    if os.path.isabs(exe) and os.access(exe, os.X_OK):
        return parts
    found = shutil.which(exe)
    return [found] + parts[1:] if found else None


def mesh_stage(d, st, args):
    target = os.path.join(d, "mesh.med")
    if os.path.isfile(target):
        os.remove(target)
    if st.get("mesher") == "freecad":
        py = args.aster_python
        if not py:
            ra = find_exe(args.run_aster)
            if ra:
                cand = os.path.join(os.path.dirname(os.path.realpath(ra[0])), "python")
                py = cand if os.access(cand, os.X_OK) else None
        if not py:
            log("ERROR: no Python with medcoupling found (use --aster-python)")
            return 2
        rc = run([py, "-I", os.path.join(d, "med_from_freecad.py"),
                  os.path.join(d, "mesh_data.json"), target], d, os.path.join(d, "mesh.log"))
    else:
        cmd = find_exe(args.salome)
        if not cmd:
            log("ERROR: SALOME launcher '%s' not found. Install SALOME or Salome-Meca, or "
                "choose the FreeCAD meshes route." % args.salome)
            return 2
        rc = run(cmd + ["-t", os.path.join(d, "salome_mesh.py"), "args:" + d], d,
                 os.path.join(d, "mesh.log"))
    if rc == 0 and not os.path.isfile(target):
        log("ERROR: mesh stage finished but wrote no mesh.med (see mesh.log)")
        return 3
    return rc


def solve_stage(d, st, args):
    cmd = find_exe(args.run_aster)
    if not cmd:
        log("ERROR: run_aster '%s' not found" % args.run_aster)
        return 2
    for f in ("result.rmed", "summary.json", "result.vtu", "result_preload.vtu"):
        p = os.path.join(d, f)
        if os.path.isfile(p):
            os.remove(p)
    rc = run(cmd + [os.path.join(d, "study.export")], d, os.path.join(d, "aster.log"))
    mess = os.path.join(d, "study.mess")
    if os.path.isfile(mess):
        with open(mess, errors="replace") as f:
            txt = f.read()
        if "<F>" in txt or "<S>" in txt:
            i = max(txt.find("<F>"), txt.find("<S>"))
            log("code_aster reported an error:\n" + txt[max(0, i - 200):i + 1500])
            rc = rc or 4
    if rc == 0 and not os.path.isfile(os.path.join(d, "summary.json")):
        log("ERROR: code_aster finished without results (see study.mess)")
        rc = 5
    return rc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("studydir")
    ap.add_argument("--stage", default="all", choices=("all", "mesh", "solve"))
    ap.add_argument("--salome", default=os.environ.get("MB_SALOME", "salome"))
    ap.add_argument("--run-aster", default=os.environ.get("MB_RUN_ASTER", "run_aster"))
    ap.add_argument("--aster-python", default=os.environ.get("MB_ASTER_PYTHON", ""))
    args = ap.parse_args(argv)
    d = os.path.abspath(args.studydir)
    with open(os.path.join(d, "study.json")) as f:
        st = json.load(f)
    log("study %s: %s analysis, %d parts, mesher %s" % (st["name"], st["analysis_type"],
                                                         len(st["parts"]), st.get("mesher")))
    rc = 0
    if args.stage in ("all", "mesh"):
        log("stage 1/2: mesh")
        rc = mesh_stage(d, st, args)
        if rc:
            log("mesh stage failed (exit %d)" % rc)
            return rc
    if args.stage in ("all", "solve"):
        log("stage 2/2: code_aster")
        rc = solve_stage(d, st, args)
        if rc:
            log("solver stage failed (exit %d)" % rc)
            return rc
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
