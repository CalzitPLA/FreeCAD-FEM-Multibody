# SPDX-License-Identifier: LGPL-2.1-or-later
"""Write the code_aster command file (study.comm) and job file (study.export)
from study.json.  Pure Python; the command file is plain code_aster syntax and
can be opened and edited in AsterStudy (Salome-Meca)."""

import json
import math
import os

PRE = "multibody"


def _t(names):
    """Python tuple literal of group names."""
    return "(" + ", ".join("'%s'" % n for n in names) + ("," if len(names) == 1 else "") + ")"


def _join(entries, indent="        "):
    """Join '_F(...)   # comment' entries, putting the comma before the comment."""
    out = []
    for e in entries:
        code, _, comment = e.partition("   #")
        out.append(indent + code.rstrip() + "," + (("   #" + comment) if comment else ""))
    return "\n".join(out)


def _g(st):
    return {g["name"]: g for g in st["groups"]}


def generate(st, studydir):
    G = _g(st)
    atype = st["analysis_type"]
    modal = atype == "frequency"
    contacts = [] if modal else st["contacts"]
    ties = list(st["ties"]) + ([dict(c) for c in st["contacts"]] if modal else [])
    bolts = st["bolts"]
    preload = [b for b in bolts if b["preload"] > 0 and not modal]
    nonlinear = bool(contacts or preload or st["settings"].get("nlgeom"))
    parts = [p["name"] for p in st["parts"]]
    L = []
    w = L.append
    w("# code_aster command file written by FreeCAD Multibody FEM from study.json")
    w("# analysis: %s (%s)   units: %s" % (st["name"], atype, st["units"]))
    w("# groups: " + ", ".join("%s=%s.%s" % (g["name"], next(p["label"] for p in st["parts"]
                                                           if p["name"] == g["part"]), g["sub"])
                              for g in st["groups"]))
    w("import json, math, os")
    w("STUDY_DIR = %r" % os.path.abspath(studydir))
    w("DEBUT(LANG='EN')")
    w("")
    w("mesh = LIRE_MAILLAGE(UNITE=20, FORMAT='MED')")
    skin = sorted({gname for p in st["pressures"] for gname in p["groups"]} |
                  {c["slave"] for c in contacts} | {c["master"] for c in contacts})
    if skin:
        w("mesh = MODI_MAILLAGE(reuse=mesh, MAILLAGE=mesh, ORIE_PEAU=_F(GROUP_MA_PEAU=%s))" % _t(skin))
    aff = ["_F(TOUT='OUI', PHENOMENE='MECANIQUE', MODELISATION='3D')"]
    if bolts:
        aff.append("_F(GROUP_MA=%s, PHENOMENE='MECANIQUE', MODELISATION='POU_D_T')"
                   % _t([b["name"] for b in bolts]))
    w("model = AFFE_MODELE(MAILLAGE=mesh, AFFE=(%s,))" % ", ".join(aff))
    w("")
    for m in st["materials"]:
        rho = ", RHO=%.6g" % m["rho"] if m.get("rho") else ""
        w("%s = DEFI_MATERIAU(ELAS=_F(E=%.6g, NU=%.6g%s))   # %s" % (m["name"], m["E"], m["nu"], rho, m["label"]))
    for b in bolts:
        # ALPHA: the preload is a thermal shrinkage of the bolt (temperature on the bolt only)
        w("MAT_%s = DEFI_MATERIAU(ELAS=_F(E=%.6g, NU=%.6g, RHO=%.6g, ALPHA=1.0e-5))   # bolt %s"
          % (b["name"], b["E"], b["nu"], b["rho"], b["label"]))
    aff = ["_F(GROUP_MA=%s, MATER=%s)" % (_t([p["name"] for p in st["parts"] if p["material"] == m["name"]]),
                                         m["name"])
           for m in st["materials"] if any(p["material"] == m["name"] for p in st["parts"])]
    aff += ["_F(GROUP_MA='%s', MATER=MAT_%s)" % (b["name"], b["name"]) for b in bolts]
    w("MAT_AFFE = [%s]" % ", ".join(aff))
    w("fieldmat = AFFE_MATERIAU(MAILLAGE=mesh, AFFE=MAT_AFFE)")
    cara = ""
    if bolts:
        w("cara = AFFE_CARA_ELEM(MODELE=model, POUTRE=(%s,))" % ", ".join(
            "_F(GROUP_MA='%s', SECTION='CERCLE', CARA='R', VALE=%.6g)" % (b["name"], b["d"] / 2.0)
            for b in bolts))
        cara = ", CARA_ELEM=cara"
    w("")

    # ---------------------------------------------------- supports, ties, bolts
    sup = []
    for f in st["fixed"]:
        sup.append(_ddl(G, f["groups"], {"DX": 0.0, "DY": 0.0, "DZ": 0.0}, "# " + f["label"]))
    fixed_disp = [d for d in st["displacements"] if all(abs(v) < 1e-30 for v in d["dofs"].values())]
    moving_disp = [d for d in st["displacements"] if d not in fixed_disp]
    for d in fixed_disp:
        sup.append(_ddl(G, d["groups"], d["dofs"], "# " + d["label"]))
    ties_txt = ["_F(GROUP_MA_MAIT='%s', GROUP_MA_ESCL='%s', TYPE_RACCORD='MASSIF')   # %s"
                % (t["master_part"], t["slave"], t["label"]) for t in ties]
    solids = []
    washers = []
    for b in bolts:
        for k, side in enumerate(b["sides"]):
            if side.get("radius"):
                # bearing area: face nodes within the head radius (sphere around the
                # point where the axis meets the face; RAYON +- PRECISION = 0 .. R)
                wname = "%s_W%d" % (b["name"], k + 1)
                r = side["radius"]
                washers.append("_F(NOM='%sS', OPTION='ENV_SPHERE', POINT=(%.8g, %.8g, %.8g), "
                               "RAYON=%.8g, PRECISION=%.8g)" % ((wname,) + tuple(side["point"]) +
                                                               (r / 2, r / 2)))
                face = side["groups"][0]
                if len(side["groups"]) > 1:
                    face = wname + "F"
                    washers.append("_F(NOM='%s', UNION=%s)" % (face, _t(side["groups"])))
                washers.append("_F(NOM='%s', INTERSEC=('%sS', '%s'))" % (wname, wname, face))
                grp = ["%s_S%d" % (b["name"], k + 1), wname]
            else:
                grp = ["%s_S%d" % (b["name"], k + 1)] + side["groups"]
            solids.append("_F(GROUP_NO=%s)   # bolt %s side %d: beam node + coupled nodes"
                          % (_t(grp), b["label"], k + 1))
    if washers:
        w("mesh = DEFI_GROUP(reuse=mesh, MAILLAGE=mesh, CREA_GROUP_NO=(%s,))" % ", ".join(washers))
    w("supports = AFFE_CHAR_MECA(MODELE=model,")
    if sup:
        w("    DDL_IMPO=(\n%s\n    )," % _join(sup))
    if ties_txt:
        w("    LIAISON_MAIL=(\n%s\n    )," % _join(ties_txt))
    if solids:
        w("    LIAISON_SOLIDE=(\n%s\n    )," % _join(solids))
    w(")")

    # ------------------------------------------------------------------ loads
    lines = []
    ff = [f for f in st["forces"] if f["kind"] == "face"]
    fe = [f for f in st["forces"] if f["kind"] == "edge"]
    fv = [f for f in st["forces"] if f["kind"] == "vertex"]
    if ff:
        lines.append("FORCE_FACE=(%s,)" % ", ".join(
            "_F(GROUP_MA=%s, FX=%.8g, FY=%.8g, FZ=%.8g)" % ((_t(f["groups"]),) + tuple(
                c / f["measure"] for c in f["vector"])) for f in ff))
    if fe:
        lines.append("FORCE_ARETE=(%s,)" % ", ".join(
            "_F(GROUP_MA=%s, FX=%.8g, FY=%.8g, FZ=%.8g)" % ((_t(f["groups"]),) + tuple(
                c / f["measure"] for c in f["vector"])) for f in fe))
    if fv:
        lines.append("FORCE_NODALE=(%s,)" % ", ".join(
            "_F(GROUP_NO=%s, FX=%.8g, FY=%.8g, FZ=%.8g)" % ((_t(f["groups"]),) + tuple(
                c / len(f["groups"]) for c in f["vector"])) for f in fv))
    if st["pressures"]:
        lines.append("PRES_REP=(%s,)" % ", ".join(
            "_F(GROUP_MA=%s, PRES=%.8g)" % (_t(p["groups"]), p["p"]) for p in st["pressures"]))
    if st["gravity"]:
        g = st["gravity"]
        lines.append("PESANTEUR=_F(GRAVITE=%.8g, DIRECTION=(%.8g, %.8g, %.8g))"
                     % ((g["g"],) + tuple(g["direction"])))
    has_loads = bool(lines) or bool(moving_disp)
    if lines:
        w("loads = AFFE_CHAR_MECA(MODELE=model,\n    %s,\n)" % ",\n    ".join(lines))
    if moving_disp:
        w("imposed = AFFE_CHAR_MECA(MODELE=model, DDL_IMPO=(%s,))" % ", ".join(
            _ddl(G, d["groups"], d["dofs"], "") for d in moving_disp))
    for b in preload:
        area = math.pi * b["d"] ** 2 / 4.0
        w("DT0_%s = %.10g   # temperature change giving %.6g N in a rigid joint (ALPHA 1e-5)"
          % (b["name"], -b["preload"] / (b["E"] * area * 1.0e-5), b["preload"]))
    w("")

    # ------------------------------------------------------------------ solve
    exc = ["_F(CHARGE=supports)"]
    if modal:
        _modal(w, st, cara)
    elif not nonlinear:
        if lines:
            exc.append("_F(CHARGE=loads)")
        if moving_disp:
            exc.append("_F(CHARGE=imposed)")
        w("res = MECA_STATIQUE(MODELE=model, CHAM_MATER=fieldmat%s, INST=1.0, EXCIT=(%s,))" % (cara, ", ".join(exc)))
        w("TIMES = [1.0]")
        w("STEP_NAMES = ['loads']")
    else:
        _nonlinear(w, st, contacts, preload, bolts, cara, lines, moving_disp)
    w("")
    _post(w, st, modal, bolts)
    w("FIN()")
    return "\n".join(L) + "\n"


def _ddl(G, groups, dofs, comment):
    ma = [g for g in groups if G[g]["kind"] in ("face", "edge")]
    no = [g for g in groups if G[g]["kind"] == "vertex"]
    sel = []
    if ma:
        sel.append("GROUP_MA=%s" % _t(ma))
    if no:
        sel.append("GROUP_NO=%s" % _t(no))
    vals = ", ".join("%s=%.8g" % (k, v) for k, v in sorted(dofs.items()))
    return "_F(%s, %s)%s" % (", ".join(sel), vals, ("   " + comment) if comment else "")


def _nonlinear(w, st, contacts, preload, bolts, cara, load_lines, moving_disp):
    nsteps = max(int(st["settings"].get("increments", 10)), 1)
    tend = 2.0 if preload else 1.0
    w("# time 0..1: %s; time 1..2: external loads" % ("bolt preload" if preload else "loads"))
    if preload:
        w("times = DEFI_LIST_REEL(DEBUT=0.0, INTERVALLE=(_F(JUSQU_A=1.0, NOMBRE=%d), "
          "_F(JUSQU_A=2.0, NOMBRE=%d)))" % (max(nsteps // 2, 2), nsteps))
        w("ramp_load = DEFI_FONCTION(NOM_PARA='INST', VALE=(0.0, 0.0, 1.0, 0.0, 2.0, 1.0))")
    else:
        w("times = DEFI_LIST_REEL(DEBUT=0.0, INTERVALLE=_F(JUSQU_A=1.0, NOMBRE=%d))" % nsteps)
        w("ramp_load = DEFI_FONCTION(NOM_PARA='INST', VALE=(0.0, 0.0, 1.0, 1.0))")
    w("steps = DEFI_LIST_INST(DEFI_LIST=_F(LIST_INST=times), ECHEC=_F(SUBD_NIVEAU=6))")
    cont = ""
    if contacts:
        fric = any(c["friction"] > 0 for c in contacts)
        zones = []
        for c in contacts:
            # Penalised normal contact and penalised friction with the stiffnesses of
            # the FreeCAD contact object (Slope, StickSlope), as in CalculiX.
            # Penalised friction combined with the default augmented-Lagrangian
            # normal contact (ALGO_CONT='STANDARD') limits sliding friction to
            # about a quarter of mu*N in code_aster 18.1 (friction block test);
            # Lagrangian friction gives singular friction multipliers.
            # CONTACT_INIT: touching faces start closed; TOLE_PROJ_EXT: slave
            # nodes beyond the master's edge stay unpaired.
            slope = c.get("penalty") or 1e6
            z = ("_F(GROUP_MA_MAIT='%s', GROUP_MA_ESCL='%s', CONTACT_INIT='OUI', TOLE_PROJ_EXT=0.05, "
                 "ALGO_CONT='PENALISATION', ADAPTATION='NON', COEF_PENA_CONT=%.6g"
                 % (c["master"], c["slave"], slope))
            if fric:
                stick = c.get("stick") or 1e4
                z += (", COULOMB=%.6g, ALGO_FROT='PENALISATION', COEF_PENA_FROT=%.6g"
                      % (c["friction"], stick))
            zones.append(z + ")   # %s" % c["label"])
        w("contact = DEFI_CONTACT(MODELE=model, FORMULATION='CONTINUE', FROTTEMENT='%s',%s"
          % ("COULOMB" if fric else "SANS", " RESI_FROT=1e-3," if fric else ""))
        w("    ZONE=(\n%s\n    ))" % _join(zones))
        cont = ", CONTACT=contact"
    deform = "GROT_GDEP" if st["settings"].get("nlgeom") else "PETIT"
    comp = "COMPORTEMENT=(_F(GROUP_MA=%s, RELATION='ELAS', DEFORMATION='%s')" % (
        _t([p["name"] for p in st["parts"]]), deform)
    if bolts:
        comp += ", _F(GROUP_MA=%s, RELATION='ELAS')" % _t([b["name"] for b in bolts])
    comp += ")"
    common = ("MODELE=model, CHAM_MATER=fm%s%s, %s, NEWTON=_F(REAC_ITER=1), "
              "CONVERGENCE=_F(ITER_GLOB_MAXI=40, RESI_GLOB_RELA=1e-6), SOLVEUR=_F(METHODE='MUMPS')"
              % (cara, cont, comp))
    w("")
    if preload:
        w("def material(dts):")
        w("    \"\"\"Field of materials with the bolt temperature: 0 at time 0, dt from time 1 on.\"\"\"")
        w("    t0 = CREA_CHAMP(TYPE_CHAM='NOEU_TEMP_R', OPERATION='AFFE', MAILLAGE=mesh,")
        w("                    AFFE=_F(TOUT='OUI', NOM_CMP='TEMP', VALE=0.0))")
        w("    affe = [_F(TOUT='OUI', NOM_CMP='TEMP', VALE=0.0)]")
        w("    affe += [_F(GROUP_MA=name, NOM_CMP='TEMP', VALE=dt) for name, dt in dts.items()]")
        w("    t1 = CREA_CHAMP(TYPE_CHAM='NOEU_TEMP_R', OPERATION='AFFE', MAILLAGE=mesh, AFFE=affe)")
        w("    evol = CREA_RESU(OPERATION='AFFE', TYPE_RESU='EVOL_THER', NOM_CHAM='TEMP', AFFE=(_F(CHAM_GD=t0, INST=0.0),")
        w("                     _F(CHAM_GD=t1, INST=1.0), _F(CHAM_GD=t1, INST=2.0)))")
        w("    return AFFE_MATERIAU(MAILLAGE=mesh, AFFE=MAT_AFFE, AFFE_VARC=_F(GROUP_MA=%s, NOM_VARC='TEMP',"
          % _t([b["name"] for b in preload]))
        w("                         EVOL=evol, VALE_REF=0.0))")
        w("")
    w("def solve(dts, t_end):")
    w("    fm = material(dts)" if preload else "    fm = fieldmat")
    w("    excit = [_F(CHARGE=supports)]")
    if load_lines:
        w("    excit.append(_F(CHARGE=loads, FONC_MULT=ramp_load))")
    if moving_disp:
        w("    excit.append(_F(CHARGE=imposed, FONC_MULT=ramp_load))")
    w("    return STAT_NON_LINE(%s, EXCIT=excit, INCREMENT=_F(LIST_INST=steps, INST_FIN=t_end))" % common)
    w("")
    if preload:
        w("def axial(res, group, inst):")
        w("    r = CALC_CHAMP(RESULTAT=res, GROUP_MA=group, CONTRAINTE='SIEF_ELNO', INST=inst)")
        w("    tab = CREA_TABLE(RESU=_F(RESULTAT=r, NOM_CHAM='SIEF_ELNO', NOM_CMP='N', GROUP_MA=group, INST=inst))")
        w("    vals = tab.EXTR_TABLE().values()['N']")
        w("    return sum(vals) / len(vals)")
        w("")
        w("# preload calibration: the joint is not rigid, so the temperature giving the")
        w("# wanted preload is found from trial solutions (linear scaling)")
        w("target = {%s}" % ", ".join("'%s': %.8g" % (b["name"], b["preload"]) for b in preload))
        w("eps = {%s}" % ", ".join("'%s': DT0_%s" % (b["name"], b["name"]) for b in preload))
        w("for it in range(4):")
        w("    trial = solve(eps, 1.0)")
        w("    done = True")
        w("    for name in eps:")
        w("        n = axial(trial, name, 1.0)")
        w("        print('preload calibration %d: %s N = %.6g N (target %.6g N)' % (it + 1, name, n, target[name]))")
        w("        if n * target[name] <= 0:          # wrong sign: flip the temperature")
        w("            eps[name] = -eps[name]")
        w("            done = False")
        w("        elif abs(n - target[name]) > 0.01 * abs(target[name]):")
        w("            eps[name] *= target[name] / n")
        w("            done = False")
        w("    if done:")
        w("        break")
        w("res = solve(eps, %.1f)" % tend)
        w("TIMES = [1.0, 2.0]")
        w("STEP_NAMES = ['preload', 'loads']")
    else:
        w("res = solve({}, 1.0)")
        w("TIMES = [1.0]")
        w("STEP_NAMES = ['loads']")


def _modal(w, st, cara):
    n = int(st["settings"].get("modes", 10))
    w("ASSEMBLAGE(MODELE=model, CHAM_MATER=fieldmat%s, CHARGE=supports, NUME_DDL=CO('numddl'),"
      % cara)
    w("    MATR_ASSE=(_F(MATRICE=CO('K'), OPTION='RIGI_MECA'), _F(MATRICE=CO('M'), OPTION='MASS_MECA')))")
    w("res = CALC_MODES(MATR_RIGI=K, MATR_MASS=M, OPTION='PLUS_PETITE', CALC_FREQ=_F(NMAX_FREQ=%d))" % n)
    w("res = NORM_MODE(reuse=res, MODE=res, NORME='TRAN')")


def _post(w, st, modal, bolts):
    supports = [(f["label"], f["groups"], ["DX", "DY", "DZ"]) for f in st["fixed"]] + \
               [(d["label"], d["groups"], sorted(d["dofs"])) for d in st["displacements"]]
    G = _g(st)
    w("# ------------------------------------------------------------------ results")
    if modal:
        w("res = CALC_CHAMP(reuse=res, RESULTAT=res, MODELE=model, CHAM_MATER=fieldmat%s, "
          "CONTRAINTE='SIGM_NOEU', CRITERES='SIEQ_NOEU')" % (", CARA_ELEM=cara" if bolts else ""))
        w("IMPR_RESU(FORMAT='MED', UNITE=80, RESU=_F(RESULTAT=res, NOM_CHAM=('DEPL', 'SIGM_NOEU', 'SIEQ_NOEU')))")
        w("tab = RECU_TABLE(CO=res, NOM_PARA='FREQ')")
        w("summary = {'analysis_type': 'frequency', 'frequencies': list(tab.EXTR_TABLE().values()['FREQ'])}")
    else:
        w("res = CALC_CHAMP(reuse=res, RESULTAT=res, CONTRAINTE='SIGM_NOEU', CRITERES='SIEQ_NOEU', FORCE='REAC_NODA')")
        if bolts:
            w("res = CALC_CHAMP(reuse=res, RESULTAT=res, GROUP_MA=%s, CONTRAINTE='SIEF_ELNO')"
              % _t([b["name"] for b in bolts]))
        w("IMPR_RESU(FORMAT='MED', UNITE=80, RESU=_F(RESULTAT=res, NOM_CHAM=('DEPL', 'SIGM_NOEU', 'SIEQ_NOEU'), INST=TIMES))")
        w("summary = {'analysis_type': 'static', 'steps': STEP_NAMES, 'reactions': [], 'bolts': []}")
        w("SUPPORTS = %r   # (label, groups, constrained components); groups are node groups too"
          % [(lab, gs, dofs) for lab, gs, dofs in supports])
        w("for t, step in zip(TIMES, STEP_NAMES):")
        w("    for label, groups, dofs in SUPPORTS:")
        w("        tab = POST_RELEVE_T(ACTION=_F(OPERATION='EXTRACTION', INTITULE='R', RESULTAT=res,")
        w("            NOM_CHAM='REAC_NODA', INST=t, RESULTANTE=('DX', 'DY', 'DZ'), GROUP_NO=tuple(groups)))")
        w("        v = tab.EXTR_TABLE().values()")
        w("        val = lambda c: v[c][0] if c in dofs else None   # free directions: no reaction")
        w("        summary['reactions'].append({'constraint': label, 'step': step,")
        w("            'fx': val('DX'), 'fy': val('DY'), 'fz': val('DZ')})")
        if bolts:
            w("BOLTS = %r" % [(b["name"], b["label"], b["d"], b["preload"]) for b in bolts])
            w("for t, step in zip(TIMES, STEP_NAMES):")
            w("    for name, label, d, pre in BOLTS:")
            w("        tab = CREA_TABLE(RESU=_F(RESULTAT=res, NOM_CHAM='SIEF_ELNO', GROUP_MA=name, INST=t,")
            w("                                 NOM_CMP=('N', 'VY', 'VZ', 'MT', 'MFY', 'MFZ')))")
            w("        v = tab.EXTR_TABLE().values()")
            w("        n = sum(v['N']) / len(v['N'])")
            w("        shear = max(math.hypot(a, b) for a, b in zip(v['VY'], v['VZ']))")
            w("        bend = max(math.hypot(a, b) for a, b in zip(v['MFY'], v['MFZ']))")
            w("        A, I = math.pi * d**2 / 4, math.pi * d**4 / 64")
            w("        summary['bolts'].append({'bolt': label, 'step': step, 'axial': n, 'shear': shear,")
            w("            'bending': bend, 'preload': pre, 'stress': n / A + bend * d / 2 / I})")
    w("")
    w("# results for FreeCAD: VTU files (medcoupling ships with code_aster)")
    w("DEFI_FICHIER(ACTION='LIBERER', UNITE=80)")
    w("try:")
    w("    import sys")
    w("    sys.path.insert(0, STUDY_DIR)")
    w("    import mbpost")
    w("    summary['fields'] = mbpost.med_to_vtu('fort.80', STUDY_DIR, modal=%r)" % modal)
    w("except Exception as e:")
    w("    print('VTU conversion failed:', e)")
    w("with open(os.path.join(STUDY_DIR, 'summary.json'), 'w') as f:")
    w("    json.dump(summary, f, indent=1)")


def export_file(studydir):
    d = os.path.abspath(studydir)
    return "\n".join([
        "P time_limit 86400",
        "P memory_limit 8192",
        "P ncpus 1",
        "P mpi_nbcpu 1",
        "F comm %s D 1" % os.path.join(d, "study.comm"),
        "F mmed %s D 20" % os.path.join(d, "mesh.med"),
        "F rmed %s R 80" % os.path.join(d, "result.rmed"),
        "F mess %s R 6" % os.path.join(d, "study.mess"),
    ]) + "\n"


def write_all(studydir):
    with open(os.path.join(studydir, "study.json")) as f:
        st = json.load(f)
    with open(os.path.join(studydir, "study.comm"), "w") as f:
        f.write(generate(st, studydir))
    with open(os.path.join(studydir, "study.export"), "w") as f:
        f.write(export_file(studydir))
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("mbpost.py", "salome_mesh.py", "med_from_freecad.py", "runner.py"):
        src = os.path.join(here, name)
        dst = os.path.join(studydir, name)
        if os.path.isfile(src) and not (os.path.exists(dst) and os.path.samefile(src, dst)):
            with open(src) as fi, open(dst, "w") as fo:
                fo.write(fi.read())


if __name__ == "__main__":
    import sys
    write_all(sys.argv[1])
