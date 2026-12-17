# SPDX-License-Identifier: LGPL-2.1-or-later
"""Find faces of different parts that touch, and connect them by Tie or Contact."""

import FreeCAD as App
import Part

from femmesh import meshtools


def global_shape(obj):
    s = obj.Shape.copy()
    gp = obj.getGlobalPlacement()
    if not gp.isSame(obj.Placement, 1e-12):
        s.Placement = gp * obj.Placement.inverse() * s.Placement
    return s


def _samples(face, n_target=120):
    """(point, area) samples covering a face, from its triangulation."""
    size = max((face.Area / n_target) ** 0.5, 1e-6)
    try:
        pts, tris = face.tessellate(size)
    except Exception:
        return [(face.CenterOfMass, face.Area)]
    out = []
    for i, j, k in tris:
        a, b, c = pts[i], pts[j], pts[k]
        area = 0.5 * (b - a).cross(c - a).Length
        if area > 0:
            out.append(((a + b + c) * (1.0 / 3.0), area))
    return out or [(face.CenterOfMass, face.Area)]


def touching_area(fa, fb, tol):
    """Area of fa lying within tol of fb (estimated by sampling)."""
    hit = 0.0
    for p, area in _samples(fa):
        bb = fb.BoundBox
        bb.enlarge(tol)
        if not bb.isInside(p):
            continue
        if fb.distToShape(Part.Vertex(p))[0] <= tol:
            hit += area
    return hit


def find_pairs(objs, tol=0.01, min_fraction=0.05, progress=None):
    """[(objA, 'FaceI', objB, 'FaceJ', overlap area)] for touching faces of
    different objects.  A pair counts if at least min_fraction of the smaller
    face lies within tol of the other face."""
    shapes = [(o, global_shape(o)) for o in objs]
    pairs = []
    for i, (a, sa) in enumerate(shapes):
        for b, sb in shapes[i + 1:]:
            bba = sa.BoundBox
            bba.enlarge(tol)
            if not bba.intersect(sb.BoundBox):
                continue
            for ia, fa in enumerate(sa.Faces):
                fba = fa.BoundBox
                fba.enlarge(tol)
                if not fba.intersect(sb.BoundBox):
                    continue
                for ib, fb in enumerate(sb.Faces):
                    if not fba.intersect(fb.BoundBox):
                        continue
                    if fa.distToShape(fb)[0] > tol:
                        continue
                    small, big = (fa, fb) if fa.Area <= fb.Area else (fb, fa)
                    area = touching_area(small, big, tol)
                    if area >= min_fraction * small.Area:
                        pairs.append((a, "Face%d" % (ia + 1), b, "Face%d" % (ib + 1), area))
            if progress:
                progress()
    return pairs


def existing_pairs(analysis):
    """Face pairs already connected by a Tie or Contact of the analysis."""
    done = set()
    for o in analysis.Group:
        if o.TypeId in ("Fem::ConstraintTie", "Fem::ConstraintContact") or \
                getattr(getattr(o, "Proxy", None), "Type", "") == "Fem::ConstraintTie":
            refs = [(r[0], s) for r in o.References for s in r[1]]
            if len(refs) == 2:
                done.add(frozenset(((refs[0][0].Name, refs[0][1]), (refs[1][0].Name, refs[1][1]))))
    return done


def mesh_size_of(analysis, obj):
    for o in analysis.Group:
        if o.isDerivedFrom("Fem::FemMeshObject") and getattr(o, "Shape", None) == obj:
            h = getattr(o, "CharacteristicLengthMax", None)
            if h is not None and h.Value > 0:
                return h.Value
    return None


def connect(doc, analysis, pairs, kind="tie", friction=0.0, slope=None):
    """Create one FEM Tie or Contact per face pair.  The slave (first
    reference) is the face of the part with the finer mesh, or the smaller face."""
    import ObjectsFem
    done = existing_pairs(analysis)
    made = []
    for a, fa, b, fb, area in pairs:
        if frozenset(((a.Name, fa), (b.Name, fb))) in done:
            continue
        ha, hb = mesh_size_of(analysis, a), mesh_size_of(analysis, b)
        if ha and hb and abs(ha - hb) > 1e-9:
            slave_is_a = ha < hb
        else:
            slave_is_a = global_shape(a).Faces[int(fa[4:]) - 1].Area <= \
                global_shape(b).Faces[int(fb[4:]) - 1].Area
        s, m = ((a, fa), (b, fb)) if slave_is_a else ((b, fb), (a, fa))
        if kind == "tie":
            c = ObjectsFem.makeConstraintTie(doc, "Tie")
            c.Label = "Tie %s-%s" % (s[0].Label, m[0].Label)
        else:
            c = ObjectsFem.makeConstraintContact(doc, "Contact")
            c.Label = "Contact %s-%s" % (s[0].Label, m[0].Label)
            if slope:
                c.Slope = "%g MPa/mm" % slope
            if friction > 0:
                c.Friction = True
                c.FrictionCoefficient = friction
        c.References = [(s[0], (s[1],)), (m[0], (m[1],))]
        analysis.addObject(c)
        made.append(c)
    doc.recompute()
    return made


def default_tolerance(objs):
    diag = max((global_shape(o).BoundBox.DiagonalLength for o in objs), default=1.0)
    return max(1e-4 * diag, 1e-3)


# keep a reference to the helper FEM uses, so reference resolution matches the writer
sub_shape = meshtools.sub_shape_at_global_placement
