# SPDX-License-Identifier: LGPL-2.1-or-later
"""Post-processing of a multibody CalculiX run: bolt forces, reactions, frequencies.

Pure Python (no FreeCAD needed) except ``to_spreadsheet``.
"""

import json
import math
import os
import re

_HDR = re.compile(r"^\s*(displacements|stresses|total force|forces)\b.*?for set (\S+) and time\s+(\S+)")


def parse_dat(path):
    """Return {(kind, set): {time: [rows]}} and the list of eigen frequencies."""
    blocks = {}
    freqs = []
    cur = None
    in_eig = False
    with open(path) as f:
        for line in f:
            m = _HDR.match(line)
            if m:
                kind, sset, t = m.group(1), m.group(2).upper(), float(m.group(3))
                cur = blocks.setdefault((kind, sset), {}).setdefault(t, [])
                del cur[:]           # keep only the last print at a given time
                in_eig = False
                continue
            if "E I G E N V A L U E   O U T P U T" in line:
                in_eig, cur = True, None
                del freqs[:]           # keep the last frequency step only
                continue
            if "P A R T I C I P A T I O N" in line or "E F F E C T I V E" in line:
                in_eig = False
                continue
            s = line.split()
            if not s:
                continue
            if in_eig:
                if len(s) == 5 and s[0].isdigit():
                    try:
                        freqs.append(float(s[3]))     # mode, eigenvalue, rad/t, cycles/t, imag
                    except ValueError:
                        pass
                continue
            if cur is not None:
                try:
                    cur.append([float(v) for v in s])
                except ValueError:
                    cur = None
    return blocks, freqs


def last_per_step(times):
    """The last printed time of every step (step k covers the time (k-1, k])."""
    best = {}
    for t in times:
        k = max(1, int(math.ceil(t - 1e-9)))
        if t >= best.get(k, -1.0):
            best[k] = t
    return [best[k] for k in sorted(best)]


def parse_sections(path):
    """*SECTION PRINT output: {(surface, time): {area, N, Q, T, M}}."""
    out = {}
    key = None
    with open(path) as f:
        lines = f.readlines()
    for i, line in enumerate(lines):
        m = re.match(r"^\s*statistics for surface set (\S+) and time\s+(\S+)", line)
        if m:
            key = (m.group(1).upper(), float(m.group(2)))
            continue
        if key and line.strip().startswith("area, normal force"):
            nxt = next((x for x in lines[i + 1:i + 4] if x.strip()), "")
            vals = [float(v) for v in nxt.split()]
            out[key] = {"area": vals[0], "N": vals[1], "Q": vals[2], "T": vals[3], "M": vals[4]}
            key = None
    return out


def bolt_forces(info, sections):
    """Bolt forces from the section cuts next to nut and head, last time of each step.

    axial    normal force (+ = tension), mean of the cuts
    shear    shear force (largest of the cuts)
    bending  bending moment (largest of the cuts)
    """
    out = []
    for b in info.get("bolts", []):
        cuts = b.get("cuts", [])
        times = sorted({t for (sname, t) in sections if sname in cuts})
        for t in last_per_step(times):
            vals = [sections[(c, t)] for c in cuts if (c, t) in sections]
            if not vals:
                continue
            axial = sum(v["N"] for v in vals) / len(vals)
            shear = max(v["Q"] for v in vals)
            bending = max(v["M"] for v in vals)
            torsion = max(abs(v["T"]) for v in vals)
            out.append({"bolt": b["label"], "time": t, "axial": axial, "shear": shear,
                        "bending": bending, "torsion": torsion, "preload": b["preload"],
                        "d": b["d"], "stress": axial / b["A"] + bending / b["W"]})
    return out


def reactions(info, blocks):
    out = []
    for entry in info.get("reactions", []):
        setname, label = entry[0], entry[1]
        dofs = entry[2] if len(entry) > 2 else [1, 2, 3]
        data = blocks.get(("total force", setname.upper()), {})
        for t in last_per_step(data):
            rows = data[t]
            if rows:
                v = [rows[0][k] if (k + 1) in dofs else None for k in range(3)]
                out.append({"constraint": label, "time": t, "fx": v[0], "fy": v[1], "fz": v[2]})
    return out


def summarize(workdir, jobname="multibody"):
    """Collect everything into a dict; also writes <jobname>_summary.txt."""
    info_path = os.path.join(workdir, jobname + ".json")
    dat_path = os.path.join(workdir, jobname + ".dat")
    with open(info_path) as f:
        info = json.load(f)
    blocks, freqs = parse_dat(dat_path) if os.path.isfile(dat_path) else ({}, [])
    sections = parse_sections(dat_path) if os.path.isfile(dat_path) else {}
    res = {"info": info, "bolts": bolt_forces(info, sections), "reactions": reactions(info, blocks),
           "frequencies": freqs}
    steps = info.get("steps", [])

    def step_name(t):
        k = int(round(t)) - 1 if t > 0 else 0
        return steps[k] if 0 <= k < len(steps) else "%g" % t
    lines = ["Multibody FEM summary (%s analysis)" % info.get("analysis_type", "?"), ""]
    lines.append("Parts:")
    for p in info["parts"]:
        lines.append("  %-24s %-10s %7d nodes %7d elements  material %s"
                     % (p["label"], p["type"], p["nodes"], p["elements"], p["material"]))
    if res["reactions"]:
        lines += ["", "Reaction forces (sum over each support), N:"]
        for r in res["reactions"]:
            f = lambda v: "%12.4g" % v if v is not None else "%12s" % "free"
            lines.append("  %-24s %-8s Fx %s  Fy %s  Fz %s"
                         % (r["constraint"], step_name(r["time"]), f(r["fx"]), f(r["fy"]), f(r["fz"])))
    if res["bolts"]:
        lines += ["", "Bolt forces at cuts next to nut and head, N and N mm:"]
        for b in res["bolts"]:
            lines.append("  %-16s %-8s axial %11.4g  shear %10.4g  bending %11.4g"
                         "  nominal stress %8.4g MPa" % (b["bolt"], step_name(b["time"]),
                                                          b["axial"], b["shear"], b["bending"],
                                                          b["stress"]))
    if freqs:
        lines += ["", "Natural frequencies, Hz:"]
        lines += ["  %3d  %10.4f" % (i + 1, fq) for i, fq in enumerate(freqs)]
    if info.get("warnings"):
        lines += ["", "Warnings:"] + ["  " + w for w in info["warnings"]]
    res["text"] = "\n".join(lines) + "\n"
    res["step_name"] = step_name
    with open(os.path.join(workdir, jobname + "_summary.txt"), "w") as f:
        f.write(res["text"])
    return res


def to_spreadsheet(doc, sheet, res):
    """Fill a Spreadsheet::Sheet with the summary tables."""
    sheet.clearAll()
    row = [1]
    step_name = res["step_name"]

    def put(*vals):
        for k, v in enumerate(vals):
            col = chr(ord("A") + k)
            if isinstance(v, float):
                sheet.set("%s%d" % (col, row[0]), "%.6g" % v)
            else:
                sheet.set("%s%d" % (col, row[0]), "'" + str(v) if v != "" else "")
        row[0] += 1
    put("Multibody FEM results", res["info"].get("analysis_type", ""))
    row[0] += 1
    put("Part", "Elements", "Nodes", "Element type", "Material")
    for p in res["info"]["parts"]:
        put(p["label"], float(p["elements"]), float(p["nodes"]), p["type"], p["material"])
    if res["reactions"]:
        row[0] += 1
        put("Support", "Step", "Fx (N)", "Fy (N)", "Fz (N)")
        for r in res["reactions"]:
            put(r["constraint"], step_name(r["time"]), *[x if x is not None else "free"
                                                        for x in (r["fx"], r["fy"], r["fz"])])
    if res["bolts"]:
        row[0] += 1
        put("Bolt", "Step", "Axial (N)", "Shear (N)", "Bending (N mm)",
            "Nominal stress (MPa)", "Preload (N)")
        for b in res["bolts"]:
            put(b["bolt"], step_name(b["time"]), b["axial"], b["shear"], b["bending"],
                b["stress"], b["preload"])
    if res["frequencies"]:
        row[0] += 1
        put("Mode", "Frequency (Hz)")
        for i, fq in enumerate(res["frequencies"]):
            put(float(i + 1), fq)
    if res["info"].get("warnings"):
        row[0] += 1
        put("Warnings")
        for w in res["info"]["warnings"]:
            put(w)
    doc.recompute()
