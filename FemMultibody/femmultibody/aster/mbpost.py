# SPDX-License-Identifier: LGPL-2.1-or-later
"""Convert the code_aster MED result to VTU files that FreeCAD's result
pipeline reads.  Runs inside code_aster (or any Python with medcoupling).

Static results: result.vtu (last time) and, with a preload step,
result_preload.vtu.  Modal results: result.vtu with one displacement array per
mode ("Mode 1 Displacement", ...)."""

import os

import medcoupling as mc

NAMES = {"DEPL": ("Displacement", [0, 1, 2]),
         "SIEQ_NOEU": ("von Mises Stress", [0]),
         "SIGM_NOEU": ("Stress", [0, 1, 2, 3, 4, 5])}


def _short(field_name):
    for key in NAMES:
        if field_name.endswith(key):
            return key
    return None


def med_to_vtu(path, outdir, modal=False):
    mesh_name = mc.GetMeshNames(path)[0]
    fields = {}
    for fname in mc.GetAllFieldNames(path):
        key = _short(fname)
        if key is None:
            continue
        steps = mc.GetAllFieldIterations(path, fname)    # [(iteration, order, time), ...]
        fields[key] = (fname, steps)
    if "DEPL" not in fields:
        raise RuntimeError("no displacement field in %s" % path)
    fname, steps = fields["DEPL"]
    written = []

    base = []

    def read(key, step):
        name, comps = NAMES[key]
        fn, _ = fields[key]
        f = mc.ReadFieldNode(path, mesh_name, 0, fn, step[0], step[1])
        f = f.keepSelectedComponents(comps)
        f.setName(name)
        if base:
            f.setMesh(base[0])          # VTK output needs one shared mesh object
        else:
            base.append(f.getMesh())
        return f

    info = {"files": []}
    if modal:
        out = []
        for k, st in enumerate(steps):
            f = read("DEPL", st)
            f.setName("Mode %d Displacement (%.4g Hz)" % (k + 1, st[2]))
            out.append(f)
        p = os.path.join(outdir, "result.vtu")
        mc.MEDCouplingFieldDouble.WriteVTK(p, out, True)
        info["files"].append(p)
        return info
    targets = [(steps[-1], "result.vtu")]
    if len(steps) > 1:
        targets.append((steps[0], "result_preload.vtu"))
    for st, out_name in targets:
        out = [read(k, st) for k in ("DEPL", "SIEQ_NOEU", "SIGM_NOEU") if k in fields]
        p = os.path.join(outdir, out_name)
        mc.MEDCouplingFieldDouble.WriteVTK(p, out, True)
        info["files"].append(p)
        if out_name == "result.vtu":
            u = out[0].getArray()
            mag = u.magnitude()
            info["max_displacement"] = mag.getMaxValue()[0]
            info["displacement_min"] = [u.keepSelectedComponents([k]).getMinValue()[0] for k in range(3)]
            info["displacement_max"] = [u.keepSelectedComponents([k]).getMaxValue()[0] for k in range(3)]
            if "SIEQ_NOEU" in fields:
                info["max_von_mises"] = out[1].getArray().getMaxValue()[0]
    return info

if __name__ == "__main__":
    import sys
    print(med_to_vtu(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ".",
                     modal="--modal" in sys.argv))
