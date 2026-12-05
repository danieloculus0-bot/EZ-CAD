"""Comparative design and realism analysis, and cosmetic refinement passes.

Two kinds of comparison, both measured on the real posed B-rep:

* rule-based engineering expectations declared by a composer (proportions,
  placements, presence of recognisable functional features);
* an optional silhouette comparison against a user-supplied reference image
  (intersection-over-union of normalised silhouettes from a named view).

Refinement only changes parameters a composer marks as *cosmetic*; every
functional check is re-run afterwards and a refinement that degrades
function is rolled back.
"""
import copy

import numpy as np

from .verify import PASS, FAIL, UNVERIFIED, NA, ShapeCache, build_assembly, check, mesh_of

VIEWS = {'front': (0, 2), 'side': (1, 2), 'top': (0, 1)}    # projected axes (looking along -Y, +X, -Z)


def _bb(shapes):
    import cadquery as cq
    return cq.Compound.makeCompound(list(shapes)).BoundingBox()


# ------------------------------------------------------------------ toilet rules

def toilet_rules(design, posed):
    rows = []
    base, tank, lever, cover = posed['base'], posed['tank'], posed['lever_handle'], posed['tank_cover']
    H = design.parameters['overall_height']['value']
    tb = tank.BoundingBox()
    lb = lever.BoundingBox()
    lx = (lb.xmin + lb.xmax) / 2
    lz = (lb.zmin + lb.zmax) / 2
    front = lb.ymin < tb.ymin
    left = lx < (tb.xmin + tb.xmax) / 2
    upper = (lz - tb.zmin) / tb.zlen
    rows.append(check('real:handle', 'Conventional flush handle placement (front face, left side, upper third of tank)',
                      PASS if front and left and upper > 0.6 else FAIL, on_front=front, left_side=left,
                      height_fraction=round(upper, 3), basis='rule: two-piece toilet convention'))
    rim_z = design.parameters['rim_height']['value']
    sc = design.parameters['scale']['value']
    import cadquery as cq
    y_cut = 8 * sc - 0.5                     # bowl/pedestal region only (excludes the tank deck behind it)

    def slab(z, t=0.6, y1=y_cut):
        return base.intersect(cq.Solid.makeBox(400, y1 + 200, t, cq.Vector(-200, -200, z)))
    # Rim opening (bowl mouth) measured from the section's inner loop.
    sec = base.intersect(cq.Solid.makeBox(400, 400, 0.01, cq.Vector(-200, -200, rim_z - 0.5)))
    holes = [w for f in sec.Faces() for w in f.innerWires()]
    mouth = max((w.BoundingBox() for w in holes), key=lambda b: b.xlen * b.ylen) if holes else None
    ratio = mouth.ylen / mouth.xlen if mouth else 0
    rows.append(check('real:elongated', 'Elongated bowl (rim opening length / width ≥ 1.12)', PASS if ratio >= 1.12 else FAIL,
                      ratio=round(ratio, 3), opening_mm=[round(mouth.xlen, 2), round(mouth.ylen, 2)] if mouth else None,
                      basis='rule: elongated bowls ≈ 1.15–1.25'))
    bowl = slab(rim_z - 2.0).BoundingBox()
    waist = slab(0.2 * rim_z).BoundingBox()
    rows.append(check('real:pedestal', 'Pedestal narrower than bowl (waisted profile)', PASS if waist.xlen < 0.8 * bowl.xlen else FAIL,
                      pedestal_width=round(waist.xlen, 2), bowl_width=round(bowl.xlen, 2)))
    foot = slab(0.2, 0.5).BoundingBox()
    ped0 = base.intersect(cq.Solid.makeBox(60, y_cut + 200, 0.4, cq.Vector(-30, -200, 2.4 * sc + 3.2))).BoundingBox()
    rows.append(check('real:flange', 'Floor flange wider than pedestal foot', PASS if foot.xlen > ped0.xlen + 4 else FAIL,
                      flange_width=round(foot.xlen, 2), pedestal_foot_width=round(ped0.xlen, 2)))
    caps = [k for k in posed if k.startswith('bolt_cap')]
    cx = sorted(posed[k].Center().x for k in caps)
    sym = len(cx) == 2 and abs(cx[0] + cx[1]) < 0.05
    rows.append(check('real:bolt_caps', 'Two symmetric mounting bolt caps', PASS if sym else FAIL, count=len(caps)))
    tw0 = tank.intersect(cq.Solid.makeBox(400, 400, 0.5, cq.Vector(-200, -200, tb.zmin + 0.5))).BoundingBox().xlen
    tw1 = tank.intersect(cq.Solid.makeBox(400, 400, 0.5, cq.Vector(-200, -200, tb.zmax - 1.0))).BoundingBox().xlen
    rows.append(check('real:taper', 'Tank tapers outward toward the top', PASS if tw1 > tw0 + 0.5 else FAIL,
                      bottom_width=round(tw0, 2), top_width=round(tw1, 2)))
    cb = cover.BoundingBox()
    rows.append(check('real:cover_overhang', 'Tank cover overhangs the tank', PASS if cb.xlen > tw1 and cb.ylen > tb.ylen else FAIL,
                      cover=[round(cb.xlen, 2), round(cb.ylen, 2)]))
    trap_z = 0.32 * rim_z
    with_trap = slab(trap_z).BoundingBox().xlen
    cav = [f for f in design.get('base')['document']['features'] if f.get('name') == 'Trapway contour']
    rows.append(check('real:trapway', 'External trapway contour on the pedestal sides',
                      PASS if cav and with_trap > waist.xlen + 1.0 else FAIL, width_at_trapway=round(with_trap, 2),
                      width_at_waist=round(waist.xlen, 2)))
    for cid, label in (('seat', 'Seat'), ('lid', 'Lid')):
        j = design.get(cid)['joint']
        rows.append(check(f'real:{cid}_articulation', f'{label} articulates about the rear hinge axis to ≈ vertical',
                          PASS if j['kind'] == 'revolute' and j['max'] >= 80 else FAIL, max_deg=j['max']))
    return rows


RULES = {'toilet': toilet_rules}

COSMETIC = {
    # rule id -> (parameter, function(current) -> proposed) ; only cosmetic parameters
    'real:elongated': ('bowl_length', lambda d: round(d.parameters['bowl_width']['value'] * 1.18, 2)),
}


# ------------------------------------------------------------------ reference silhouettes

def silhouette(shapes, view, size=256):
    from PIL import Image, ImageDraw
    a, b = VIEWS[view]
    tris = []
    for s in shapes:
        m = mesh_of(s, 0.1)
        tris.append(m.vertices[m.faces][:, :, [a, b]])
    t = np.concatenate(tris)
    lo, hi = t.reshape(-1, 2).min(0), t.reshape(-1, 2).max(0)
    scale = (size - 1) / max(hi - lo)
    img = Image.new('L', (size, size), 0)
    d = ImageDraw.Draw(img)
    for tri in t:
        p = (tri - lo) * scale
        d.polygon([(float(x), float(size - 1 - y)) for x, y in p], fill=255)
    return _normalise(np.array(img) > 127, size)


def _normalise(mask, size=256):
    from PIL import Image
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return np.zeros((size, size), bool)
    crop = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = crop.shape
    s = (size - 1) / max(h, w)
    im = Image.fromarray(crop.astype(np.uint8) * 255).resize((max(1, int(w * s)), max(1, int(h * s))))
    out = np.zeros((size, size), bool)
    arr = np.array(im) > 127
    out[size - arr.shape[0]:, (size - arr.shape[1]) // 2:(size - arr.shape[1]) // 2 + arr.shape[1]] = arr
    return out


def reference_mask(path, size=256):
    from PIL import Image
    im = np.array(Image.open(path).convert('L')).astype(float)
    border = np.concatenate([im[0], im[-1], im[:, 0], im[:, -1]])
    bg = np.median(border)
    mask = np.abs(im - bg) > 40
    return _normalise(mask, size)


def compare_reference(posed, ref_path, view, threshold=0.80, out_png=None):
    cad = silhouette(list(posed.values()), view)
    ref = reference_mask(ref_path)
    iou = float((cad & ref).sum() / max((cad | ref).sum(), 1))
    if out_png:
        from PIL import Image
        side = np.concatenate([cad, np.ones((cad.shape[0], 6), bool), ref, np.ones((cad.shape[0], 6), bool),
                               cad ^ ref], axis=1)
        Image.fromarray((~side).astype(np.uint8) * 255).save(out_png)
    return check(f'real:reference_{view}', f'Silhouette vs reference image ({view} view)', PASS if iou >= threshold else FAIL,
                 iou=round(iou, 4), threshold=threshold, comparison_image=out_png,
                 method='normalised silhouette intersection-over-union; side-by-side: CAD | reference | difference')


def analyse(design, references=None, cache=None, out_dir=None):
    cache = cache or ShapeCache()
    posed = build_assembly(design, cache).pose()
    rows = RULES.get(design.archetype, lambda d, p: [check('real:rules', 'Archetype realism rules', NA,
                                                           note='No rule set for this archetype')])(design, posed)
    if references:
        for i, ref in enumerate(references):
            png = f"{out_dir}/reference_{i + 1}_{ref.get('view', 'front')}.png" if out_dir else None
            rows.append(compare_reference(posed, ref['path'], ref.get('view', 'front'), ref.get('threshold', 0.8), png))
    else:
        rows.append(check('real:reference', 'Comparison against reference imagery', UNVERIFIED,
                          note='No reference image supplied'))
    return rows


def refine(design, references=None, passes=2, out_dir=None):
    """Cosmetic refinement passes. Functional verification must not degrade."""
    from . import engine
    log = []
    base_report = engine.run(design)
    base_fail = base_report['counts']['FAIL']
    for n in range(passes):
        rows = analyse(design, references, out_dir=out_dir)
        fails = [r for r in rows if r['status'] == FAIL and r['id'] in COSMETIC]
        entry = {'pass': n + 1, 'realism': {r['id']: r['status'] for r in rows}, 'changes': []}
        if not fails:
            log.append(entry)
            break
        snapshot = copy.deepcopy(design)
        for r in fails:
            name, fn = COSMETIC[r['id']]
            entry['changes'].append({'parameter': name, 'before': design.parameters[name]['value'], 'after': fn(design),
                                     'reason': r['check']})
            engine.set_parameter(design, name, fn(design), verify_after=False)
        rep = engine.run(design)
        if rep['counts']['FAIL'] > base_fail:
            design.__dict__.update(snapshot.__dict__)
            entry['rolled_back'] = 'refinement degraded functional verification'
        entry['functional_counts'] = rep['counts']
        log.append(entry)
    design.history.append({'type': 'refinement', 'passes': log, 'revision': design.revision})
    return log
