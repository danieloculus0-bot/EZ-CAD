"""Targeted correction of verification failures.

Corrections change the smallest thing that resolves a measured failure and
never silently relax an explicit requirement:

* motion collision that begins part-way through travel → the collision angle
  becomes a physical stop; the joint limit is set just short of it (found by
  bisection), unless an explicit requirement fixes that limit;
* interference/clearance failure on a pair with a designer clearance parameter
  → raise that parameter one step and regenerate only dependent components;
* thin walls on a component that reads the wall parameter → raise the wall to
  the manufacturing minimum.

Every change is appended to ``design.history`` with before/after values and
the evidence that triggered it.
"""
from . import verify as V

STOP_MARGIN_DEG = 1.5


def _explicit_limit(design, cid):
    for r in design.requirements:
        if r['kind'] == 'explicit' and r.get('joint') == cid and r.get('limit') is not None:
            return True
    return False


def correct_motion(design, report, cache):
    changes = []
    for row in report['checks']:
        if not row['id'].startswith('motion:') or row['status'] != V.FAIL:
            continue
        driver = row['driver']
        motion = next(m for m in design.motions if f"motion:{m['name']}" == row['id'])
        first = row['frames'][0]
        if any(h['class'] == 'unintended interference' for h in first['interferences']):
            continue  # collides at rest: not a travel-limit problem
        if _explicit_limit(design, driver):
            continue
        j = design.get(driver)['joint']
        lo_end, hi_end = row['range']
        q, hits = V.find_first_collision(design, cache, driver, lo_end, hi_end, motion['hold'])
        if q is None:
            continue
        upward = hi_end >= lo_end
        field = 'max' if upward else 'min'
        new = round(q - STOP_MARGIN_DEG, 2) if upward else round(q + STOP_MARGIN_DEG, 2)
        changes.append({'type': 'joint_limit_from_geometry', 'component': driver, 'field': 'joint.' + field,
                        'before': j[field], 'after': new, 'first_contact_deg': round(q, 2),
                        'contact_with': sorted({h['a'] if h['b'] == driver else h['b'] for h in hits}),
                        'reason': 'Unintended collision part-way through travel is the physical stop; limit set '
                                  f'{STOP_MARGIN_DEG}° short of first contact (bisection to 0.25°).'})
        j[field] = new
        design.joint_overrides = getattr(design, 'joint_overrides', {})
        design.joint_overrides.setdefault(driver, {})[field] = new   # survives later regeneration
    return changes


def correct_parameters(design, report, regenerate):
    """Bump designer clearance/wall parameters implicated by failures."""
    changes = []
    bump = {}
    for row in report['checks']:
        if row['status'] != V.FAIL:
            continue
        if row['id'].endswith(':wall') and 'wall' in design.parameters:
            comp = row.get('component')
            if comp in design.dependencies and 'wall' in design.dependencies[comp]:
                bump['wall'] = max(design.parameters['wall']['value'], row['required_mm']) + 0.2
        if row['id'].startswith('fit:') and row.get('overlap_mm3', 0) > V.VOL_TOL:
            _, a, b = row['id'].split(':')
            fit = next((f for f in design.fits if {f['a'], f['b']} == {a, b}), None)
            name = fit.get('parameter') if fit else None
            if name in design.parameters:
                bump[name] = design.parameters[name]['value'] + 0.05
    for name, value in bump.items():
        p = design.parameters[name]
        if p['source'] == 'explicit':
            continue
        changes.append({'type': 'parameter', 'parameter': name, 'before': p['value'], 'after': round(value, 3),
                        'reason': 'Verification failure on a component that depends on this inferred parameter'})
        p['value'] = round(value, 3)
        p['rationale'] += f' (raised by correction to {value:.3f})'
    if changes:
        regenerate([c['parameter'] for c in changes])
    return changes


def correct(design, report, regenerate, cache=None):
    cache = cache or V.ShapeCache()
    changes = correct_motion(design, report, cache)
    changes += correct_parameters(design, report, regenerate)
    if changes:
        design.revision += 1
        for c in changes:
            c['revision'] = design.revision
        design.history.extend(changes)
    return changes
