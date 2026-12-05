"""Enclosures, cases and boxes: snap-fit lid or pin-hinged lid with snap latch.

Generic: interior size comes from a stated envelope or a stated PCB size;
bosses, openings, dividers, cable passages and retention are optional
features switched on by the request.
Frame: Z up, floor underside at Z=0, box centred on X/Y, front is −Y.
"""
import math
import re

from ..native import PartBuilder
from .. import features as fx

TITLE = 'Enclosure'
KEYWORDS = ('enclosure', 'housing for', 'project box', 'electronics box', 'case', 'box', 'container', 'pill box', 'organizer')
FEATURE_WORDS = {
    'lid': ('lid', 'cover'), 'snap_fit': ('snap',), 'bosses': ('boss', 'standoff', 'mounting post'),
    'pcb': ('pcb', 'circuit board', 'board'), 'usb': ('usb',), 'dc_jack': ('dc ', 'barrel', 'power jack'),
    'cable': ('cable', 'wire', 'gland'), 'hinge': ('hinge', 'hinged'), 'dividers': ('divider', 'compartment'),
    'connector': ('connector',),
}
REQUIREMENTS = [
    ('R-lid', 'lid', 'Removable or opening lid'),
    ('R-snap', 'snap_fit', 'Snap-fit retention'),
    ('R-bosses', 'bosses', 'Internal PCB mounting bosses'),
    ('R-connectors', 'connector', 'Connector openings'),
    ('R-cable', 'cable', 'Cable routing'),
    ('R-hinge', 'hinge', 'Hinged lid'),
    ('R-dividers', 'dividers', 'Internal dividers'),
]


def _num_near(text, words):
    m = re.search(r'(\d+(?:\.\d+)?)\s*(?:°|deg(?:rees)?)', text.lower())
    return float(m.group(1)) if m else None


def defaults(design, spec):
    rules = design.context['rules']
    t = spec['text'].lower()
    feats = spec['features']
    hinged = 'hinge' in feats
    design.parameter('lid_style', 1.0 if hinged else 0.0, '', 'explicit' if hinged else 'inferred',
                     'Pin-hinged lid with front snap latch' if hinged else 'Lift-off lid retained by side snap hooks')
    env = spec.get('envelope_mm')
    pcb = None
    m = re.search(r'(\d+(?:\.\d+)?)\s*(mm|in)?\s*[x×]\s*(\d+(?:\.\d+)?)\s*(mm|in)\s*(?:pcb|board|circuit)', t)
    if m:
        u = 25.4 if m.group(4) == 'in' else 1.0
        pcb = (float(m.group(1)) * u, float(m.group(3)) * u)
    wall = rules.get('structural_wall_mm', 1.5) + 0.65
    design.parameter('wall', round(wall, 2), 'mm', 'inferred', 'Structural wall: 3 perimeters plus margin for snap windows')
    if pcb:
        design.parameter('pcb_length', pcb[0], 'mm', 'explicit', 'Stated PCB size', m.group(0))
        design.parameter('pcb_width', pcb[1], 'mm', 'explicit', 'Stated PCB size', m.group(0))
        design.parameter('inner_length', pcb[0] + 8, 'mm', 'inferred', '4 mm side clearance around the PCB')
        design.parameter('inner_width', pcb[1] + 8, 'mm', 'inferred', '4 mm side clearance around the PCB')
        design.parameter('inner_height', 22.0, 'mm', 'inferred', 'Boss + PCB + 13 mm component height')
    elif env:
        L, W = env[0], env[1]
        H = env[2] if len(env) > 2 else 0.5 * W
        design.parameter('inner_length', L - 2 * wall, 'mm', 'explicit', 'Stated outside envelope minus walls', spec.get('envelope_text'))
        design.parameter('inner_width', W - 2 * wall, 'mm', 'explicit', 'Stated outside envelope minus walls', spec.get('envelope_text'))
        design.parameter('inner_height', H - 2.0 - 2.0, 'mm', 'explicit', 'Stated height minus floor and lid', spec.get('envelope_text'))
    else:
        design.parameter('inner_length', 80.0, 'mm', 'inferred', 'No size stated: small electronics default')
        design.parameter('inner_width', 60.0, 'mm', 'inferred', 'No size stated: small electronics default')
        design.parameter('inner_height', 25.0, 'mm', 'inferred', 'No size stated: small electronics default')
    design.parameter('floor', 2.0, 'mm', 'inferred', '≥ 4 layers + bottom skin')
    design.parameter('lid_thickness', 2.0, 'mm', 'inferred', 'Stiff enough for a 0.6 mm snap lip')
    design.parameter('lid_clearance', rules['clearance_slip_cover_mm'], 'mm', 'inferred', 'Removable lid slip fit (per side)')
    design.parameter('snap_undercut', 0.6, 'mm', 'inferred', 'Retention depth; strain checked by calculation')
    design.parameter('snap_thickness', 1.4, 'mm', 'inferred', '3 extrusion widths')
    design.parameter('hinge_clearance', rules['clearance_rotating_mm'], 'mm', 'inferred', 'FDM rotating fit')
    design.parameter('pin_diameter', 3.0, 'mm', 'inferred', 'Printed pin')
    lim = _num_near(t, ('open',)) if hinged else None
    if lim:
        design.parameter('open_angle', lim, 'deg', 'explicit', 'Stated opening angle')
        design.require('R-open', f'Lid opens {lim:g}°', 'explicit', joint='lid', limit=lim)
    n_div = 0
    m2 = re.search(r'(\w+)\s+(?:internal\s+)?dividers?', t)
    if 'dividers' in feats and m2:
        words = {'one': 1, 'two': 2, 'three': 3, 'four': 4}
        n_div = int(m2.group(1)) if m2.group(1).isdigit() else words.get(m2.group(1), 1)
    design.parameter('dividers', float(n_div), 'count', 'explicit' if n_div else 'inferred', 'Internal compartment dividers')
    design.parameter('bosses', 1.0 if ('bosses' in feats or pcb) else 0.0, '', 'explicit' if 'bosses' in feats else 'inferred', 'PCB standoffs')
    design.parameter('usb', 1.0 if 'usb' in feats else 0.0, '', 'explicit' if 'usb' in feats else 'inferred', 'USB-C opening')
    design.parameter('dc_jack', 1.0 if 'dc_jack' in feats else 0.0, '', 'explicit' if 'dc_jack' in feats else 'inferred', 'Ø8 barrel jack opening')
    design.parameter('cable', 1.0 if 'cable' in feats else 0.0, '', 'explicit' if 'cable' in feats else 'inferred', 'Cable gland hole and floor clips')
    if 'connector' in feats and not ('usb' in feats or 'dc_jack' in feats):
        design.require('U-connector', 'Connector type not specified; USB-C opening assumed', 'uncertain')
        design.parameters['usb']['value'] = 1.0


def build(design, P):
    mat_key = design.context['material']
    mat = design.context['material_data']
    rules = design.context['rules']
    units = design.units
    note = 'Generated by EZ-CAD mechanical design engine; all dimensions editable.'

    P.reading('box')
    L, W, H = P('inner_length'), P('inner_width'), P('inner_height')
    w, fl = P('wall'), P('floor')
    hinged = P('lid_style') > 0.5
    OL, OW, OH = L + 2 * w, W + 2 * w, H + fl
    pb = PartBuilder('Enclosure body', units, mat_key, note)
    sk, ex = pb.box((OL, OW, OH), (0, 0), 0.0, name='Body block')
    pb.param('outer_length', sk, 'w')
    pb.param('outer_width', sk, 'h')
    pb.param('body_height', ex, 'distance')
    pb.fillet(min(3.0, w + 1.0), 'vertical', name='Corner radius')
    pb.box((L, W, H + 1), (0, 0), fl, operation='cut', name='Cavity')
    pcb_z = fl
    if P('bosses') > 0.5:
        pl = design.parameters.get('pcb_length', {'value': L - 8})['value']
        pw = design.parameters.get('pcb_width', {'value': W - 8})['value']
        inset = 3.5
        boss_h = 5.0
        for sx in (-1, 1):
            for sy in (-1, 1):
                fx.boss(pb, sx * (pl / 2 - inset), sy * (pw / 2 - inset), fl - 0.01, 6.0, boss_h + 0.01, 2.2, 4.5, name='PCB boss')
        pcb_z = fl + boss_h
        design.calc('boss', fx.boss_record(6.0, 2.2, 'M2.5 self-tapping (plastite) screw'), ['box'])
    conn_z = pcb_z + 1.6 + 1.9
    if P('usb') > 0.5:
        pts = []
        for cx, a0 in ((3.25, -90), (-3.25, 90)):
            for k in range(9):
                a = math.radians(a0 + 180 * k / 8)
                pts.append((cx + 0.15 + 1.85 * math.cos(a) if cx > 0 else cx - 0.15 + 1.85 * math.cos(a), conn_z + 1.85 * math.sin(a)))
        pb.prism(pts, 'Y', -OW / 2 - 1, w + 2, operation='cut', name='USB-C opening')
    if P('dc_jack') > 0.5:
        pb.cylinder(4.0, w + 2, (-L / 4, -OW / 2 - 1, conn_z + 2.0), 'Y', operation='cut', name='DC jack opening')
    if P('cable') > 0.5:
        pb.cylinder(3.0, w + 2, (OL / 2 - w - 1, -W / 4, fl + 4.0), 'X', operation='cut', name='Cable gland hole')
        for k, x in enumerate((L / 4, 0.0)):
            # Cable clips on the floor: U-shaped saddles that route the cable from the gland.
            pb.box((2.0, 6.5, 5.0), (x, -W / 4 - 3.25 - 1.0, fl - 0.01), name='Cable clip')
            pb.box((2.0, 2.0, 5.0), (x, -W / 4 + 3.25 + 1.0, fl - 0.01), name='Cable clip')
    n_div = int(round(P('dividers')))
    for k in range(n_div):
        x = -L / 2 + L * (k + 1) / (n_div + 1)
        pb.box((max(rules['structural_wall_mm'], 1.2), W, H * 0.7), (x, 0), fl - 0.01, name='Divider')
    # Lid retention.
    clr = P('lid_clearance')
    ht, und = P('snap_thickness'), P('snap_undercut')
    lid_t = P('lid_thickness')
    hook_w, lip_h = 6.0, 1.6
    hook_L = fx.size_snap(ht, und, mat, 'strain_cyclic', min_length=6.0)   # lids are opened repeatedly
    windows = []
    if not hinged:
        hook_x = L / 2 - clr - ht
        for sx in (-1, 1):
            for sy in ((-W / 4, W / 4) if W > 40 else (0,)):
                win_z0 = OH - hook_L - 0.2
                pb.box((w + 2, hook_w + 0.8, lip_h + 0.5), (sx * (L / 2 + w / 2), sy), win_z0, operation='cut', name='Snap window')
                windows.append((sx, sy))
    else:
        win_z0 = OH - hook_L - 0.2
        pb.box((hook_w + 0.8, w + 2, lip_h + 0.5), (0, -(W / 2 + w / 2)), win_z0, operation='cut', name='Latch window')
    # Hinge knuckles (hinged variant) on the back top edge.
    pin_r = P('pin_diameter') / 2
    hc = P('hinge_clearance')
    kr = 3.0
    piv_y, piv_z = OW / 2 + kr + 0.3, OH + lid_t / 2
    if hinged:
        segs = [(-OL / 2 + 1, -OL / 2 + 1 + OL / 5), (OL / 2 - 1 - OL / 5, OL / 2 - 1)]
        for x0, x1 in segs:
            fx.knuckle(pb, piv_y, piv_z, x0, x1, kr, pin_r - rules['press_interference_mm'], name='Body knuckle',
                       bridge=(OW / 2 - 0.5, piv_y, piv_z - kr - 1.5, OH))
    box_doc, _ = pb.build()
    design.component('box', 'Body', box_doc, 'enclosure body', print_hint={'orientation': 'auto'},
                     requirement_ids=['R-bosses', 'R-connectors', 'R-cable', 'R-dividers', 'R-snap', 'R-hinge'])
    P.done()

    P.reading('lid')
    pb = PartBuilder('Lid', units, mat_key, note)
    sk, ex = pb.box((OL, OW, lid_t), (0, 0), OH, name='Lid plate')
    pb.param('lid_thickness', ex, 'distance')
    pb.fillet(min(3.0, w + 1.0), 'vertical', name='Corner radius')
    lip = 1.2
    lip_h2 = 2.5
    li, lw = L - 2 * clr, W - 2 * clr
    if hinged:
        # Hinged lids skip the lip on the hinge side so it cannot dig into the back wall.
        pts = [(-li / 2, -lw / 2), (li / 2, -lw / 2), (li / 2, lw / 2 - 4), (li / 2 - lip, lw / 2 - 4), (li / 2 - lip, -lw / 2 + lip),
               (-li / 2 + lip, -lw / 2 + lip), (-li / 2 + lip, lw / 2 - 4), (-li / 2, lw / 2 - 4)]
        pb.prism(pts, 'Z', OH, -lip_h2, name='Locating lip (3 sides)')
    else:
        pb.prism([(-li / 2, -lw / 2), (li / 2, -lw / 2), (li / 2, lw / 2), (-li / 2, lw / 2)], 'Z', OH, -lip_h2, name='Locating lip',
                 holes=[[(-li / 2 + lip, -lw / 2 + lip), (li / 2 - lip, -lw / 2 + lip), (li / 2 - lip, lw / 2 - lip), (-li / 2 + lip, lw / 2 - lip)]])
    regions = []
    if not hinged:
        for sx, sy in windows:
            # Hook hangs inside the lip, lip of the hook faces the wall window.
            x_in = sx * (L / 2 - clr - lip - 0.3)
            beam_x = x_in - sx * ht / 2
            pb.box((ht, hook_w, hook_L), (beam_x, sy), OH - hook_L, name='Snap hook beam')
            outer = x_in
            lip_pts = [(outer - sx * 0.01, OH - hook_L), (outer + sx * (und + clr + lip + 0.3), OH - hook_L + lip_h * 0.55),
                       (outer + sx * (und + clr + lip + 0.3), OH - hook_L + lip_h), (outer - sx * 0.01, OH - hook_L + lip_h)]
            pts = [(x, z) for x, z in lip_pts]
            if sx < 0:
                pts = list(reversed(pts))
            # lip as prism along Y in the (x, z) plane
            pb.prism(pts, 'Y', sy - hook_w / 2, hook_w, name='Snap hook lip')
            xa, xb = sx * (L / 2 - 0.5), sx * (L / 2 + w + 0.5)
            regions.append([min(xa, xb), sy - hook_w / 2 - 0.5, OH - hook_L - 0.5, max(xa, xb), sy + hook_w / 2 + 0.5, OH + 0.5])
    else:
        y_in = -(W / 2 - clr - lip - 0.3)
        pb.box((hook_w, ht, hook_L), (0, y_in + ht / 2), OH - hook_L, name='Latch hook beam')
        pts = [(y_in + 0.01, OH - hook_L), (y_in + 0.01, OH - hook_L + lip_h), (y_in - (und + clr + lip + 0.3), OH - hook_L + lip_h),
               (y_in - (und + clr + lip + 0.3), OH - hook_L + lip_h * 0.55)]
        pb.prism(pts, 'X', -hook_w / 2, hook_w, name='Latch hook lip')
        regions.append([-hook_w / 2 - 0.5, -(W / 2 + w + 0.5), OH - hook_L - 0.5, hook_w / 2 + 0.5, -(W / 2 - 0.5), OH + 0.5])
        segs = [(-OL / 2 + 1 + OL / 5 + 0.4, OL / 2 - 1 - OL / 5 - 0.4)]
        for x0, x1 in segs:
            fx.knuckle(pb, piv_y, piv_z, x0, x1, kr, pin_r + hc, name='Lid knuckle',
                       bridge=(OW / 2 - 3, piv_y, piv_z - lid_t / 2, piv_z + lid_t / 2))
        lim = design.parameters.get('open_angle', {'value': 120.0})['value']
        stop = fx.hinge_stop_tail(pb, piv_y, piv_z, segs[0][0] + 2, segs[0][1] - 2, kr, piv_y - OW / 2, lim + 1.5, 1.25)
        design.calc('hinge_stop', stop, ['lid', 'box'])
    lid_doc, _ = pb.build()
    if hinged:
        lim = design.parameters.get('open_angle', {'value': 120.0})['value']
        joint = {'kind': 'revolute', 'axis': [-1, 0, 0], 'pivot': [0, piv_y, piv_z], 'min': 0.0, 'max': lim, 'value': 0.0}
    else:
        joint = {'kind': 'slider', 'axis': [0, 0, 1], 'pivot': [0, 0, 0], 'min': 0.0, 'max': round(hook_L + lip_h + 2, 2), 'value': 0.0}
    design.component('lid', 'Lid', lid_doc, 'removable snap lid' if not hinged else 'hinged lid with snap latch', parent='box',
                     joint=joint, print_hint={'orientation': 'auto'}, requirement_ids=['R-lid', 'R-snap', 'R-hinge', 'R-open'])
    calc = fx.snap_hook_record(mat_key, mat, hook_L, ht, hook_w, und, kind='repeated')
    design.calc('snap_lid', calc, ['lid', 'box'])
    design.compliant.append({'a': 'lid', 'b': 'box', 'calc': 'snap_lid', 'design_deflection_mm': und,
                             'regions': regions, 'frame': 'box',
                             'note': 'Hook lips overlap the wall only while flexing past it'})
    design.fit('lid', 'box', 'slip', clr, 'locating lip in opening', parameter='lid_clearance',
               region=[-1e3, -1e3, OH - lip_h2 + 0.3, 1e3, OW / 2 - 0.5, OH - 0.3])
    if hinged:
        design.motion('Lid opens', 'lid', 0.0, None, 13)
    else:
        design.motion('Lid removal (snap disengage)', 'lid', 0.0, None, 13, expect_stop_beyond=False)
    P.done()

    if hinged:
        P.reading('hinge_pin')
        pb = PartBuilder('Hinge pin', units, mat_key, note)
        pb.cylinder(pin_r, OL - 2.4, (-OL / 2 + 1.2, piv_y, piv_z), 'X', name='Hinge pin')
        doc, _ = pb.build()
        design.component('hinge_pin', 'Hinge pin', doc, 'press-fit hinge pin', parent='box', requirement_ids=['R-hinge'])
        design.fit('hinge_pin', 'box', 'press', rules['press_interference_mm'], 'pin pressed into body knuckles')
        design.fit('lid', 'hinge_pin', 'clearance', hc, 'lid knuckle on pin', parameter='hinge_clearance')
        P.done()
    design.dimension(id='outer', name=f'Outer footprint length {OL:.2f} mm', axis='x', value_mm=OL, tolerance_mm=0.05,
                     components=['box'])
    return design
