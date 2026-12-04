"""Hole and thread callouts generated from native hole features.

Text follows ASME Y14.5 symbol notation and is written so the strict callout
parser in ``hole_callouts`` reads it back to the same values:

    Ø.250 THRU                      2X Ø.266 THRU ⌴ Ø.438 ↧ .25
    Ø.250 ↧ .30                     Ø.266 THRU ⌵ Ø.500 X 82°
    1/4-20 UNC-2B THRU              M6X1-6H ↧ .47

All lengths are in the drawing/document unit; the parser interprets unit-less
values the same way. THRU versus blind comes from the final solid, not from
the feature's stored depth. Tapped holes in EZ-CAD model the drill only, so
the thread runs the full drilled depth; the callout says exactly that.
"""
import math

from .hole_standards import (INCH, INCH_CLEARANCE, INCH_FITS, INCH_SCREW_MAJOR, INCH_TAP_DRILLS,
                             METRIC_CLEARANCE, METRIC_COARSE_PITCH, METRIC_FITS, drill_diameter_in)

# Unified internal threads default to class 2B, ISO metric internal to 6H.
INCH_CLASS, METRIC_CLASS = '2B', '6H'
TAP_DRILL_WARNING_MM = 0.13  # about .005 in


def length(mm, units, kind='diameter'):
    """Format a length in drawing units. Inch values drop the leading zero."""
    if units == 'mm':
        text = f'{mm:.2f}'.rstrip('0').rstrip('.')
        return text or '0'
    value = mm / INCH
    places = 3 if kind == 'diameter' or abs(round(value, 2) - value) > 5e-7 else 2
    text = f'{value:.{places}f}'
    return text[1:] if text.startswith('0.') else text


def angle(value):
    return f'{value:g}°'


def thread_designation(major_mm, pitch_mm):
    """Return (text, tap drill dict or None, system) for a native thread."""
    major_mm, pitch_mm = float(major_mm), float(pitch_mm)
    if not (math.isfinite(major_mm) and math.isfinite(pitch_mm) and major_mm > 0 and pitch_mm > 0):
        raise ValueError('Invalid thread dimensions')
    tpi = INCH / pitch_mm
    for size, major_in in INCH_SCREW_MAJOR.items():
        if abs(major_in * INCH - major_mm) <= 0.0127 and abs(tpi - round(tpi)) <= 0.01:
            n = int(round(tpi))
            series, drill = INCH_TAP_DRILLS.get((size, n), ('UN', None))
            tap = {'designation': drill, 'value_mm': drill_diameter_in(drill) * INCH} if drill else None
            return f'{size}-{n} {series}-{INCH_CLASS}', tap, 'unified'
    for major, coarse in METRIC_COARSE_PITCH.items():
        if abs(major - major_mm) <= 1e-3:
            text = f'M{major:g}X{pitch_mm:g}-{METRIC_CLASS}'
            tap = {'designation': f'{major - pitch_mm:g} mm', 'value_mm': major - pitch_mm}
            return text, tap, 'metric'
    return None, None, None


def callout(feature, through, units='in', quantity=1):
    """Callout for a resolved native hole feature (millimetre fields).

    ``through`` must come from the final geometry. Returns the single-line
    ``text`` (parser-compatible), display ``lines`` and review ``notes``.
    """
    if type(quantity) is not int or not 1 <= quantity <= 999:
        raise ValueError('Invalid hole quantity')
    if units not in ('in', 'mm'):
        raise ValueError('Drawing units must be in or mm')
    kind = feature.get('hole_kind', 'plain')
    d = float(feature['diameter'])
    depth = float(feature['depth'])
    prefix = f'{quantity}X ' if quantity > 1 else ''
    term = 'THRU' if through else '↧ ' + length(depth, units, 'depth')
    notes = []
    if kind == 'tapped':
        text, tap, system = thread_designation(feature['major_diameter'], feature['pitch'])
        if text is None:
            notes.append('Thread is not a standard unified or ISO metric size; review before release.')
            text = f'THD Ø{length(float(feature["major_diameter"]), units)} X {length(float(feature["pitch"]), units, "depth")} PITCH'
        elif tap and abs(tap['value_mm'] - d) > TAP_DRILL_WARNING_MM:
            notes.append(f'Drill Ø{length(d, units)} differs from the {tap["designation"]} '
                         f'(Ø{length(tap["value_mm"], units)}) tap drill for {text.split(" ")[0]}.')
        thread_line = prefix + text + ' ' + term
        lines = [thread_line] if through else [prefix + f'Ø{length(d, units)} {term}', thread_line]
        if not through:
            notes.append('Thread depth equals the modeled drill depth.')
        return {'text': thread_line, 'lines': lines, 'kind': 'tapped', 'through': through,
                'quantity': quantity, 'thread': text, 'notes': notes}
    text = prefix + f'Ø{length(d, units)} {term}'
    if kind == 'counterbore':
        text += f' ⌴ Ø{length(float(feature["head_diameter"]), units)} ↧ {length(float(feature["head_depth"]), units, "depth")}'
    elif kind == 'countersink':
        text += f' ⌵ Ø{length(float(feature["head_diameter"]), units)} X {angle(float(feature["included_angle"]))}'
    elif kind != 'plain':
        raise ValueError('Unsupported hole type')
    return {'text': text, 'lines': [text], 'kind': kind, 'through': through,
            'quantity': quantity, 'thread': None, 'notes': notes}


def is_through(feature, shape):
    """True if material ends at the hole bottom: the point just past the
    bottom of the drill, on the hole axis, lies outside the final solid."""
    import cadquery as cq
    plane = cq.Plane.named(feature.get('plane', 'XY'))
    bottom = plane.toWorldCoords((float(feature['x']), float(feature['y']),
                                  float(feature['offset']) - float(feature['depth'])))
    return not shape.isInside(bottom + plane.zDir.multiply(-1e-3), 1e-7)


def buried_entry(feature, shape):
    """True if material lies directly above the hole entry on its axis."""
    import cadquery as cq
    plane = cq.Plane.named(feature.get('plane', 'XY'))
    entry = plane.toWorldCoords((float(feature['x']), float(feature['y']), float(feature['offset'])))
    return shape.isInside(entry + plane.zDir.multiply(1e-3), 1e-7)


def quantities(features):
    """Instances per hole feature, counting active patterns and mirrors of it."""
    out = {f['id']: 1 for f in features if f.get('type') == 'hole' and not f.get('suppressed')}
    for f in features:
        if f.get('suppressed') or f.get('source') not in out:
            continue
        if f.get('type') in ('linear_pattern', 'circular_pattern'):
            out[f['source']] += int(float(f['count'])) - 1
        elif f.get('type') == 'mirror':
            out[f['source']] += 1
    return out


def model_callouts(model, shape, holes):
    """Callouts for every active hole, given ``rebuild(model, holes=holes)`` output."""
    units = model.get('units', 'in')
    counts = quantities(model.get('features', []))
    rows = []
    for fid, feature in holes.items():
        try:
            through = bool(feature.get('through')) or is_through(feature, shape)
            row = callout(feature, through, units, counts.get(fid, 1))
            if buried_entry(feature, shape):
                row['notes'].insert(0, 'Hole entry is below the part surface, so it is hidden from the top. '
                                       'Set Start to Part surface to drill from the surface.')
                row['buried_entry'] = True
            rows.append({'feature_id': fid, **row})
        except (ValueError, KeyError, TypeError) as exc:
            rows.append({'feature_id': fid, 'error': str(exc)})
    return rows


def thread_catalog():
    """Standard internal threads with their nominal tap drills, for pickers.

    Unified sizes come from the tap-drill table (UNC before UNF per size);
    metric sizes use the ISO coarse pitch and the D - P tap drill.
    """
    rows = []
    for (size, tpi), (series, drill) in sorted(
            INCH_TAP_DRILLS.items(), key=lambda kv: (INCH_SCREW_MAJOR[kv[0][0]], kv[1][0] != 'UNC')):
        tap = drill_diameter_in(drill) * INCH
        rows.append({'id': f'{size}-{tpi} {series}', 'system': 'unified', 'designation': f'{size}-{tpi} {series}-{INCH_CLASS}',
                     'major_mm': INCH_SCREW_MAJOR[size] * INCH, 'pitch_mm': INCH / tpi,
                     'tap_drill': drill, 'tap_mm': tap,
                     'label': f'{size}-{tpi} {series} · tap {drill} (Ø{length(tap, "in")})'})
    for major, pitch in sorted(METRIC_COARSE_PITCH.items()):
        tap = round(major - pitch, 3)
        rows.append({'id': f'M{major:g}x{pitch:g}', 'system': 'metric', 'designation': f'M{major:g}X{pitch:g}-{METRIC_CLASS}',
                     'major_mm': float(major), 'pitch_mm': float(pitch), 'tap_drill': f'{tap:g} mm', 'tap_mm': tap,
                     'label': f'M{major:g}×{pitch:g} · tap {tap:g} mm'})
    return rows


def clearance_catalog():
    """Fastener clearance hole diameters for pickers.

    Inch: ASME B18.2.8 close / normal / loose. Metric: ISO 273 fine / medium /
    coarse. Values are the tabulated hole diameters; nothing here certifies a
    fit for a particular assembly.
    """
    rows = []
    for size, values in sorted(INCH_CLEARANCE.items(), key=lambda kv: INCH_SCREW_MAJOR[kv[0]]):
        for fit, value in zip(INCH_FITS, values):
            mm = value * INCH
            rows.append({'id': f'{size} {fit}', 'system': 'inch', 'fastener': size, 'fit': fit,
                         'standard': 'ASME B18.2.8', 'diameter_mm': mm,
                         'label': f'{size} · {fit} fit · Ø{length(mm, "in")}'})
    for major, values in sorted(METRIC_CLEARANCE.items()):
        for fit, value in zip(METRIC_FITS, values):
            rows.append({'id': f'M{major:g} {fit}', 'system': 'metric', 'fastener': f'M{major:g}', 'fit': fit,
                         'standard': 'ISO 273', 'diameter_mm': float(value),
                         'label': f'M{major:g} · {fit} · Ø{value:g} mm'})
    return rows


def hole_standards():
    from .screw_heads import head_catalog
    return {'threads': thread_catalog(), 'clearance': clearance_catalog(), 'heads': head_catalog()}
