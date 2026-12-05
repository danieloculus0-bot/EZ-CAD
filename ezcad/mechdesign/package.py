"""Downloadable design package: native documents, STEP/STL/3MF, views, BOM,
assembly instructions and inspection reports. Every image is rendered from
the posed B-rep; every file is regenerated from native feature history.
"""
import copy
import csv
import hashlib
import io
import json
import math
import os
import zipfile
from pathlib import Path

import numpy as np

from ..drawing_bom import assembly_bom, bom_csv
from ..threemf import write_3mf
from . import render as R
from .verify import ShapeCache, build_assembly, orient, mesh_of


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _safe(name):
    return ''.join(ch if ch.isalnum() or ch in ' ._-' else '_' for ch in name).strip().replace(' ', '_')


def pack_plates(items, build, gap=5.0):
    """Shelf packing of oriented footprints (w, d) onto build plates."""
    W, D = build[0], build[1]
    plates, cur, x, y, row = [], [], gap, gap, 0.0
    for cid, (w, d) in sorted(items.items(), key=lambda kv: -kv[1][1]):
        if w + 2 * gap > W and d + 2 * gap <= W and w + 2 * gap <= D:
            w, d = d, w
            items[cid] = (w, d)
        if x + w + gap > W:
            x, y, row = gap, y + row + gap, 0.0
        if y + d + gap > D:
            plates.append(cur)
            cur, x, y, row = [], gap, gap, 0.0
        cur.append((cid, x + w / 2, y + d / 2, w != items[cid][0]))
        x += w + gap
        row = max(row, d)
    if cur:
        plates.append(cur)
    return plates


def instructions(design):
    lines = [f'# Assembly instructions: {design.name}', '',
             f"Material: {design.context['material']} · Process: {design.context['process'].upper()}"
             + (f" · Printer: {design.context['printer']['name']}" if design.context.get('printer') else ''), '']
    order, seen = [], set()
    while len(order) < len(design.components):
        for c in design.components:
            if c['id'] not in seen and (not c['parent'] or c['parent'] in seen):
                order.append(c)
                seen.add(c['id'])
    fits = {(f['a'], f['b']): f for f in design.fits}
    snaps = {cid for calc in design.calcs if 'snap' in calc['id'] for cid in calc['components']}
    lines.append('## Parts')
    for c in order:
        lines.append(f"- **{c['name']}** (`{c['id']}`): {c['role']}")
    lines += ['', '## Sequence']
    step = 1
    for c in order:
        if not c['parent']:
            lines.append(f"{step}. Place **{c['name']}** on the work surface; it is the grounded part.")
            step += 1
            continue
        parent = design.get(c['parent'])['name']
        f = fits.get((c['id'], c['parent'])) or next((v for (a, b), v in fits.items() if a == c['id']), None)
        how = 'Fit'
        if f and f['kind'] == 'press':
            how = f"Press (radial interference {f['nominal_radial_mm']:.2f} mm)"
        elif f and f['kind'] == 'slip':
            how = f"Slip-fit ({f['nominal_radial_mm']:.2f} mm clearance per side)"
        elif f and f['kind'] == 'clearance':
            how = f"Slide on ({f['nominal_radial_mm']:.2f} mm running clearance)"
        if c['id'] in snaps:
            how += '; push until the snap engages'
        joint = c['joint']
        motion = ''
        if joint.get('kind') == 'revolute':
            motion = f" It rotates {joint['min']:g}–{joint['max']:g}° about its hinge axis."
        elif joint.get('kind') == 'slider':
            motion = f" It slides {joint['min']:g}–{joint['max']:g} mm."
        lines.append(f"{step}. **{c['name']}** → {parent}: {how}.{motion}")
        step += 1
    lines += ['', '## Notes',
              '- Hinge pins and press fits: insert after the parts they pass through are positioned.',
              '- Snap and spring dimensions come from beam calculations on nominal material data; test-fit one before printing a batch.']
    return '\n'.join(lines) + '\n'


def report_markdown(design, report):
    c = report['counts']
    out = [f'# Verification report: {design.name} (revision {design.revision})', '',
           f"PASS {c['PASS']} · FAIL {c['FAIL']} · UNVERIFIED {c['UNVERIFIED']} · NOT APPLICABLE {c['NOT APPLICABLE']}",
           f"Wall-clock: {report.get('total_seconds', report.get('seconds'))} s", '',
           '## Requirements', '', '| ID | Kind | Requirement |', '|---|---|---|']
    for r in design.requirements:
        out.append(f"| {r['id']} | {r['kind']} | {r['text']} |")
    out += ['', '## Design parameters', '', '| Name | Value | Unit | Source | Rationale |', '|---|---|---|---|---|']
    for k, p in design.parameters.items():
        v = p['value']
        out.append(f"| {k} | {v:.4g} | {p['unit']} | {p['source']} | {p['rationale']} |" if isinstance(v, (int, float))
                   else f"| {k} | {v} | {p['unit']} | {p['source']} | {p['rationale']} |")
    out += ['', '## Checks', '', '| Status | Check | Evidence |', '|---|---|---|']
    for r in report['checks']:
        ev = {k: v for k, v in r.items() if k not in ('id', 'check', 'status', 'frames', 'detail', 'rules')}
        txt = json.dumps(ev, default=str)
        out.append(f"| {r['status']} | {r['check']} | `{txt[:220]}{'…' if len(txt) > 220 else ''}` |")
    if design.history:
        out += ['', '## Change history', '']
        for h in design.history:
            out.append(f"- rev {h.get('revision')}: {json.dumps(h, default=str)}")
    for p in report.get('passes', []):
        out.append(f"- pass at revision {p['revision']}: {p['counts']}")
    return '\n'.join(out) + '\n'


def export_package(design, report, out_dir, views=True, zip_name=None):
    import cadquery as cq
    out = Path(out_dir)
    for sub in ('native', 'step', 'stl', '3mf', 'images', 'reports'):
        (out / sub).mkdir(parents=True, exist_ok=True)
    cache = ShapeCache()
    manifest = {'design': design.name, 'revision': design.revision, 'files': []}

    def add(path, kind):
        manifest['files'].append({'path': str(Path(path).relative_to(out)), 'kind': kind, 'sha256': _sha(path),
                                  'bytes': Path(path).stat().st_size})

    # Native documents.
    for c in design.components:
        p = out / 'native' / f"{c['id']}.ezpt"
        p.write_text(json.dumps(c['document'], indent=1))
        add(p, 'EZpt native part')
    asm_doc = design.assembly_document()
    p = out / 'native' / f"{_safe(design.name)}.ezasm"
    p.write_text(json.dumps(asm_doc, indent=1))
    add(p, 'EZasm native assembly')
    p = out / 'reports' / 'design.json'
    p.write_text(json.dumps(design.summary(), indent=1, default=str))
    add(p, 'Design record (requirements, parameters, provenance, history)')
    # Exact solids.
    asm = build_assembly(design, cache)
    posed = asm.pose()
    a = cq.Assembly(name=_safe(design.name))
    for c in design.components:
        s = cache(c['document'])
        p = out / 'step' / f"{c['id']}.step"
        cq.exporters.export(cq.Workplane().add(s), str(p), exportType='STEP')
        add(p, 'STEP solid')
        a.add(posed[c['id']], name=c['id'])
    p = out / 'step' / f"{_safe(design.name)}_assembly.step"
    a.save(str(p), exportType='STEP')
    add(p, 'STEP assembly')
    # Printable meshes in print orientation, plates.
    orients = report.get('print_orientations', {})
    footprints, oriented = {}, {}
    if design.context.get('process') == 'fdm':
        for c in design.components:
            if c['print'].get('printed') is False:
                continue
            o = orients.get(c['id'])
            rot = tuple(o['rotation_deg']) if o else (0, 0, 0)
            s = orient(cache(c['document']), rot)
            oriented[c['id']] = s
            bb = s.BoundingBox()
            footprints[c['id']] = (bb.xlen, bb.ylen)
            p = out / 'stl' / f"{c['id']}.stl"
            cq.exporters.export(cq.Workplane().add(s), str(p), exportType='STL', tolerance=0.01, angularTolerance=0.1)
            add(p, 'STL (print orientation)')
        prn = design.context['printer']
        plates = pack_plates(dict(footprints), prn['build_mm'])
        manifest['plates'] = []
        for i, plate in enumerate(plates, 1):
            meshes, names = [], []
            for cid, cx, cy, swapped in plate:
                s = oriented[cid]
                if swapped:
                    s = s.rotate((0, 0, 0), (0, 0, 1), 90)
                bb = s.BoundingBox()
                s = s.translate((cx - bb.center.x, cy - bb.center.y, -bb.zmin))
                m = mesh_of(s, 0.01)
                meshes.append((np.asarray(m.vertices), np.asarray(m.faces)))
                names.append(cid)
            p = out / '3mf' / f'plate_{i}.3mf'
            write_3mf(meshes, str(p), names=names, title=f'{design.name} plate {i}')
            add(p, f"3MF print plate ({prn['name']})")
            manifest['plates'].append({'plate': i, 'parts': [x[0] for x in plate]})
    # BOM.
    bom = assembly_bom(asm_doc, include_anchors=False)
    rows = []
    for r in bom['rows']:
        cid = r['component_ids'][0]
        c = design.get(cid)
        vol = cache(c['document']).Volume()
        purchased = c['document'].get('metadata', {}).get('purchased')
        rows.append({**r, 'part_number': f"{_safe(design.name)[:8].upper()}-{r['item']:03d}",
                     'material': ('PURCHASED: ' + purchased) if purchased else design.context['material'],
                     'volume_mm3': round(vol, 1), 'mass_g': round(vol / 1000 * design.context['material_data']['density'], 2)})
    p = out / 'reports' / 'bom.csv'
    with open(p, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=['item', 'part_number', 'description', 'quantity', 'material', 'volume_mm3', 'mass_g'])
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in w.fieldnames})
    add(p, 'Bill of materials')
    p = out / 'reports' / 'assembly_instructions.md'
    p.write_text(instructions(design))
    add(p, 'Assembly instructions')
    slim = copy.deepcopy(report)
    for r in slim['checks']:
        if 'frames' in r:
            r['frames'] = [{'value': f['value'], 'interferences': f['interferences']} for f in r['frames']]
    p = out / 'reports' / 'inspection.json'
    p.write_text(json.dumps(slim, indent=1, default=str))
    add(p, 'Inspection report (machine-readable)')
    from .realism import analyse
    realism = analyse(design, getattr(design, 'references', None), cache, str(out / 'images'))
    p = out / 'reports' / 'realism.json'
    p.write_text(json.dumps(realism, indent=1, default=str))
    add(p, 'Comparative realism analysis')
    p = out / 'reports' / 'inspection.md'
    md = report_markdown(design, report) + '\n## Comparative realism (rule-based, measured on geometry)\n\n| Status | Check | Evidence |\n|---|---|---|\n'
    for r in realism:
        ev = {k: v for k, v in r.items() if k not in ('id', 'check', 'status')}
        md += f"| {r['status']} | {r['check']} | `{json.dumps(ev, default=str)[:200]}` |\n"
    p.write_text(md)
    add(p, 'Inspection report')
    manifest['realism'] = {k: sum(1 for r in realism if r['status'] == k) for k in ('PASS', 'FAIL', 'UNVERIFIED', 'NOT APPLICABLE')}
    # Views from geometry.
    if views:
        for name, path in render_views(design, cache, out / 'images').items():
            add(path, f'View: {name}')
    p = out / 'manifest.json'
    p.write_text(json.dumps(manifest, indent=1))
    if zip_name:
        z = out.parent / zip_name
        with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(out.rglob('*')):
                if f.is_file():
                    zf.write(f, f.relative_to(out.parent))
        manifest['zip'] = str(z)
    return manifest


def render_views(design, cache, folder):
    folder = Path(folder)
    asm = build_assembly(design, cache)
    out = {}
    rest = asm.pose()
    out['closed'] = R.render(rest, str(folder / 'closed.png'), f'{design.name}: assembled (rest position)')
    opened = {c['id']: c['joint']['max'] for c in design.components
              if c['joint'].get('kind') in ('revolute', 'slider') and not c['joint'].get('coupling')}
    if opened:
        out['open'] = R.render(asm.pose(opened), str(folder / 'open.png'), f'{design.name}: joints at travel limit', azim=-55)
    out['exploded'] = R.render(R.exploded(rest, None, 0.7), str(folder / 'exploded.png'), f'{design.name}: exploded view', azim=-30, elev=25)
    import cadquery as cq
    for c in design.components:
        j = c['joint']
        if j.get('kind') != 'revolute' or j.get('coupling'):
            continue
        pose = asm.pose({c['id']: j['max']})
        pivot = np.array(j['pivot'], float)
        ax = np.array(j['axis'], float)
        ax /= np.linalg.norm(ax)
        cam = -ax                                   # look along the joint axis from its far side
        keep = {c['id']} | {x['id'] for x in design.components if x['parent'] == c['id']}
        keep |= {k for cc in design.compliant for k in (cc['a'], cc['b']) if c['id'] in (cc['a'], cc['b']) or cc['a'] in keep or cc['b'] in keep}
        keep |= {x['id'] for x in design.components if x['parent'] in keep and x['joint'].get('kind', 'fixed') == 'fixed'}
        near = {}
        R0 = 28.0
        for k, sh in pose.items():
            if k in keep:
                near[k] = sh
                continue
            # Section other parts: a slab around the pivot, open toward the camera.
            lo = pivot - R0
            hi = pivot + R0
            for i in range(3):
                if abs(cam[i]) > 0.5:
                    if cam[i] > 0:
                        lo[i], hi[i] = pivot[i] - 14, pivot[i] + 5
                    else:
                        lo[i], hi[i] = pivot[i] - 5, pivot[i] + 14
            box = cq.Solid.makeBox(*(hi - lo), cq.Vector(*lo))
            clipped = sh.intersect(box)
            if clipped.Volume() > 1e-3:
                near[k] = clipped
        azim = math.degrees(math.atan2(cam[0], -cam[1])) + 25
        out[f'detail_{c["id"]}'] = R.render(near, str(folder / f'detail_{c["id"]}.png'),
                                            f"Mechanism detail (sectioned): {c['name']} at {j['max']:g}°", azim=azim, elev=20)
    return out
