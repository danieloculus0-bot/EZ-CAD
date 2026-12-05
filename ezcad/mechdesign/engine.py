"""End-to-end mechanical design pipeline.

interpret → requirements → parameters (explicit / inferred) → components →
native documents → verification → targeted correction → re-verification.
"""
import copy
import time

from . import manufacturing as mfg
from .composers import REGISTRY
from .correct import correct
from .design import Design, Params
from .interpreter import interpret
from .verify import ShapeCache, verify


def context_for(spec):
    mat_key, mat = mfg.material(spec['material'])
    ctx = {'process': spec['process'], 'material': mat_key, 'material_data': mat,
           'material_explicit': any(k == 'material' for k, _, _ in spec['explicit'])}
    if spec['process'] == 'fdm':
        prn = mfg.printer(spec.get('printer'), spec.get('custom_printer'))
        ctx['printer'] = prn
        ctx['rules'] = mfg.fdm_rules(prn, mat_key)
    elif spec['process'] == 'cnc':
        ctx['rules'] = mfg.cnc_rules(mat_key)
    else:
        ctx['rules'] = mfg.sheet_rules(spec.get('sheet_thickness_mm', 1.5))
    if spec['process'] != 'fdm' and mat['process'] == 'fdm':
        raise ValueError(f"{mat_key} is a printing material but the requested process is {spec['process']}")
    return ctx


def new_design(spec, name=None):
    composer = REGISTRY[spec['archetype']]
    d = Design(name or getattr(composer, 'TITLE', spec['archetype'].replace('_', ' ').title()), spec['units'], context_for(spec))
    d.spec = spec
    d.archetype = spec['archetype']
    for key, value, src in spec['explicit']:
        d.require(f'S-{key}', f'{key} = {value}', 'explicit', source_text=src)
    for key, value, why in spec['inferred']:
        d.require(f'S-{key}', f'{key} = {value}', 'inferred', rationale=why)
    for key, why in spec['uncertain']:
        d.require(f'U-{key}', why, 'uncertain')
    for rid, feat, label in getattr(composer, 'REQUIREMENTS', []):
        if feat in spec['features']:
            d.require(rid, label, 'explicit', source_text=spec['features'][feat])
        elif feat.startswith('overall_') and spec.get(feat + '_mm'):
            d.require(rid, f"{label}: {spec[feat + '_mm']:g} mm", 'explicit', source_text=spec.get(feat + '_text'))
        else:
            d.require(rid, label + ' (included as a conventional feature of this object)', 'inferred')
    composer.defaults(d, spec)
    d.joint_overrides = {}
    return d


def build_components(design):
    composer = REGISTRY[design.archetype]
    scratch = Design(design.name, design.units, design.context)
    scratch.parameters = design.parameters
    scratch.requirements = design.requirements
    P = Params(design.parameters)
    composer.build(scratch, P)
    for cid, fields in getattr(design, 'joint_overrides', {}).items():
        for c in scratch.components:
            if c['id'] == cid:
                c['joint'].update(dict([fields]) if isinstance(fields, tuple) else fields)
    return scratch, {k: set(v) for k, v in P.reads.items()}


def regenerate(design, changed=None):
    """Rebuild components. With ``changed`` parameter names, only components
    whose native documents actually change are replaced; every other
    component keeps its exact, byte-identical document. Changes reached via
    a shared intermediate value (not a direct parameter read) are reported
    as ``untracked_changes``."""
    scratch, reads = build_components(design)
    report = {'regenerated': [], 'unchanged': [], 'untracked_changes': []}
    if changed is None or not design.components:
        design.components = scratch.components
        report['regenerated'] = [c['id'] for c in scratch.components]
    else:
        old = {c['id']: c for c in design.components}
        new = []
        for c in scratch.components:
            tracked = bool(reads.get(c['id'], set()) & set(changed))
            keep = old.get(c['id'])
            if keep is None or (tracked and keep['sha256'] != c['sha256']):
                new.append(c)
                report['regenerated'].append(c['id'])
            elif keep['sha256'] != c['sha256']:
                # Depends on the edit through a shared intermediate value: replace it, and say so.
                new.append(c)
                report['regenerated'].append(c['id'])
                report['untracked_changes'].append(c['id'])
            else:
                new.append(keep)                 # byte-identical document: untouched
                report['unchanged'].append(c['id'])
        design.components = new
    for attr in ('fits', 'calcs', 'compliant', 'motions', 'probes', 'dimension_checks'):
        setattr(design, attr, getattr(scratch, attr))
    design.dependencies = {k: sorted(v) for k, v in reads.items()}
    design.dependencies.update({k: v for k, v in scratch.dependencies.items() if k not in reads})
    composer = REGISTRY[design.archetype]
    if hasattr(composer, 'settle'):
        report['settled'] = composer.settle(design, ShapeCache())
    return report


def run(design, max_passes=3, motion=True, progress=None):
    t0 = time.time()
    cache = ShapeCache()
    report = verify(design, motion=motion, progress=progress)
    passes = [{'revision': design.revision, 'counts': report['counts']}]
    for _ in range(max_passes):
        def regen(names):
            regenerate(design, names)
        changes = correct(design, report, regen, cache)
        if not changes:
            break
        before = report['counts']['FAIL']
        report = verify(design, motion=motion, progress=progress)
        passes.append({'revision': design.revision, 'counts': report['counts'], 'changes': changes})
        if report['counts']['FAIL'] >= before and not any(c['type'] == 'joint_limit_from_geometry' for c in changes):
            passes[-1]['note'] = 'Correction did not reduce failures; stopping (remaining failures reported)'
            break
    report['passes'] = passes
    report['total_seconds'] = round(time.time() - t0, 1)
    return report


def generate(text, options=None, verify_motion=True, progress=None):
    spec = interpret(text, options)
    design = new_design(spec, (options or {}).get('name'))
    regenerate(design)
    report = run(design, motion=verify_motion, progress=progress)
    return design, report


def set_parameter(design, name, value, verify_after=True):
    """Edit an inferred or explicit design parameter; regenerate dependents only."""
    if name not in design.parameters:
        raise KeyError('Unknown parameter ' + name)
    row = design.parameters[name]
    lo, hi = row.get('min'), row.get('max')
    value = float(value)
    if (lo is not None and value < lo) or (hi is not None and value > hi):
        raise ValueError(f'{name} must be within [{lo}, {hi}]')
    before = row['value']
    row['value'] = value
    if row['source'] == 'inferred':
        row['source'] = 'user-edited'
    design.revision += 1
    changed = [name]
    composer = REGISTRY[design.archetype]
    if hasattr(composer, 'propagate'):
        changed += composer.propagate(design, changed)
    regen = regenerate(design, changed)
    design.history.append({'type': 'user_parameter_edit', 'parameter': name, 'before': before, 'after': value,
                           'revision': design.revision, 'regenerated': regen['regenerated'], 'unchanged': regen['unchanged']})
    out = {'regeneration': regen}
    if verify_after:
        out['report'] = run(design)
    return out
