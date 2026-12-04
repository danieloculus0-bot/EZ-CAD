"""Strict parsing of drawing hole callouts into reviewable native hole plans.

Recognizes ASME Y14.5-style callouts in symbol or text form, for example::

    4X Ø.266 THRU
    Ø.266 THRU ⌴ Ø.438 ↧ .25          (also: 2X DIA .266 THRU CBORE DIA .438 X .25 DEEP)
    Ø6.6 THRU ⌵ Ø12 X 90°              (also: CSK DIA 12 X 90 DEG)
    1/4-20 UNC-2B THRU      M6X1-6H ↧ 12      #10-32 UNF-2B X .38 DEEP

The parse is evidence, not CAD truth: unit-less callouts stay ``unit_unknown``
unless the caller states the drawing units, every result is review-required and
hole positions or pattern geometry are never inferred from the text.
"""
from fractions import Fraction
import math
import re

from .hole_standards import INCH, match_hole_diameter, thread_spec

NUMBER = r'(?:\d+\s+\d+/\d+|\d+-\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|\.\d+)'
UNIT = r'(?:MM|IN|")'
DIA = r'(?:[Ø⌀]|DIA\.?(?=[\s\d.]))'
VALUE = r'(?P<{0}>' + NUMBER + r')\s*(?P<{0}_unit>' + UNIT + r')?'
CLAUSES = (
    ('count', re.compile(r'(?P<count>\d{1,3})\s*[X×]\s+|(?P<count2>\d{1,3})[X×](?=\s*(?:[Ø⌀#M]|DIA|\d|\.\d))')),
    ('thread', re.compile(r'(?:(?P<inch>#\d{1,2}|\d+/\d+|1)\s*-\s*(?P<tpi>\d{1,2})(?:\s*(?P<series>UNC|UNF|UNEF|UNS|UN))?'
                          r'|M(?P<major>\d{1,2}(?:\.\d+)?)(?:\s*[X×]\s*(?P<pitch>\d(?:\.\d+)?))?)'
                          r'(?:\s*-\s*(?P<cls>\d[AB]|\d[HG]|\d[HG]\d[HG]))?(?![\d./])')),
    ('cbore', re.compile(r'(?:⌴|C\'?BORE\b|C-BORE\b|COUNTERBORE\b)\s*' + DIA + r'?\s*' + VALUE.format('head') +
                         r'\s*(?:DIA\.?\s*)?(?:[X×↧]|DEPTH\b)?\s*' + VALUE.format('hdepth') + r'\s*(?:DEEP\b|DP\b\.?)?')),
    ('csk', re.compile(r'(?:⌵|CSK\b|C\'?SINK\b|COUNTERSINK\b)\s*' + DIA + r'?\s*' + VALUE.format('head') +
                       r'\s*(?:DIA\.?\s*)?[X×]\s*(?P<angle>\d{2,3}(?:\.\d+)?)\s*(?:°|DEG\b\.?)')),
    ('thru', re.compile(r'THRU(?:\s+ALL)?\b|THROUGH\b')),
    ('depth', re.compile(r'(?:↧|DEPTH\b|[X×](?=\s*(?:\d|\.\d)))\s*' + VALUE.format('depth') + r'\s*(?:DEEP\b|DP\b\.?)?'
                         r'|' + VALUE.format('depth2') + r'\s*(?:DEEP\b|DP\b\.?)')),
    ('drill', re.compile(DIA + r'\s*' + VALUE.format('dia') + r'(?:\s*DIA\b\.?)?|' + VALUE.format('dia2') + r'\s*DIA\b\.?')),
)
SUPPORTED_ANGLES = (60., 82., 90., 100., 118., 120.)


def _number(text):
    return float(sum(Fraction(p) for p in text.replace('-', ' ').split()))


def _decimals(text):
    """Stated-precision half interval in source units; fractions are exact nominals."""
    if '/' in text:
        return 0.
    places = len(text.split('.', 1)[1]) if '.' in text else 0
    return .5 * 10 ** -places


def _normalize(text):
    t = text.replace('⁄', '/').replace('’', "'").replace('”', '"').replace('−', '-').replace('–', '-')
    t = t.replace('ø', 'Ø').replace('⌀', 'Ø').replace('º', '°').replace('˚', '°')
    return re.sub(r'\s+', ' ', t.upper()).strip()


def _scan(text):
    found = {}
    pos = 0
    while pos < len(text):
        if text[pos] in ' ,;':
            pos += 1
            continue
        for name, pattern in CLAUSES:
            if name in found or (name == 'count' and pos):
                continue
            m = pattern.match(text, pos)
            if m and m.end() > pos:
                found[name] = m
                pos = m.end()
                break
        else:
            return None
    return found


def parse_hole_callout(text, drawing_units=None):
    """Return a structured hole callout candidate, or None if the text is not one.

    ``drawing_units`` ('in' or 'mm') resolves unit-less values; leave it None
    for raw OCR so that unit-less callouts are reported as ``unit_unknown``.
    """
    if not isinstance(text, str) or not 1 <= len(text) <= 160:
        return None
    if drawing_units not in (None, 'in', 'mm'):
        raise ValueError('Drawing units must be in, mm or unknown')
    found = _scan(_normalize(text))
    if not found or not ({'drill', 'thread'} & set(found)):
        return None
    # A bare diameter is an ordinary dimension (dimension_ocr handles it).
    if not ({'thread', 'thru', 'depth', 'cbore', 'csk'} & set(found)):
        return None
    if 'cbore' in found and 'csk' in found or 'thru' in found and 'depth' in found:
        return None
    if 'thread' in found and ({'cbore', 'csk'} & set(found)):
        return None  # Threaded counterbores are not representable by the native hole tool.

    explicit = set()
    values = {}
    for clause, groups in (('drill', ('dia', 'dia2')), ('depth', ('depth', 'depth2')), ('cbore', ('head', 'hdepth')), ('csk', ('head',))):
        m = found.get(clause)
        if not m:
            continue
        for g in groups:
            if m.group(g) is None:
                continue
            key = {'dia2': 'dia', 'depth2': 'depth'}.get(g, g)
            raw = m.group(g)
            unit = m.group(g + '_unit')
            if unit:
                explicit.add('mm' if unit == 'MM' else 'in')
            values[key] = (raw, _number(raw), _decimals(raw))
    if any(v[1] <= 0 or not math.isfinite(v[1]) for v in values.values()) or len(explicit) > 1:
        return None
    unit = next(iter(explicit), None) or drawing_units
    unit_basis = 'stated' if explicit else 'drawing_units' if drawing_units else None

    thread = None
    if 'thread' in found:
        m = found['thread']
        try:
            if m.group('inch'):
                thread = thread_spec(m.group('inch'), int(m.group('tpi')), 'in')
                if m.group('series') and thread['series'] and m.group('series') != thread['series']:
                    return None
                if m.group('series'):
                    thread['series'] = m.group('series')
            else:
                thread = thread_spec(float(m.group('major')), float(m.group('pitch')) if m.group('pitch') else None, 'mm')
        except ValueError:
            return None
        thread['class'] = m.group('cls')
        # A unit-less thread depth follows the drawing units, not the thread system.

    def length(key):
        if key not in values:
            return None
        raw, number, half = values[key]
        out = {'text': raw, 'value': number, 'unit': unit, 'value_mm': None, 'stated_precision_mm': None}
        if unit:
            factor = INCH if unit == 'in' else 1.
            out.update(value_mm=number * factor, stated_precision_mm=half * factor)
        return out

    count = found.get('count')
    quantity = int((count.group('count') or count.group('count2'))) if count else 1
    if not 1 <= quantity <= 100:
        return None
    kind = 'counterbore' if 'cbore' in found else 'countersink' if 'csk' in found else 'tapped' if thread else 'plain'
    out = {'kind': 'hole_callout', 'text': text, 'hole_kind': kind, 'quantity': quantity,
           'diameter': length('dia'), 'through': 'thru' in found, 'depth': length('depth'),
           'head_diameter': length('head'), 'head_depth': length('hdepth'), 'included_angle_deg': None,
           'thread': thread, 'unit_basis': unit_basis, 'review_required': True,
           'positions_inferred': False}
    if 'csk' in found:
        angle = float(found['csk'].group('angle'))
        if not 0 < angle < 180:
            return None
        out['included_angle_deg'] = angle
        if angle not in SUPPORTED_ANGLES:
            out['angle_note'] = 'Unusual countersink angle; review.'
    if thread and out['diameter'] is None and thread['tap_drill']:
        drill = thread['tap_drill']
        out['diameter'] = {'text': drill['designation'], 'value': drill['value_mm'] / (INCH if thread['unit'] == 'in' else 1.),
                           'unit': thread['unit'], 'value_mm': drill['value_mm'], 'stated_precision_mm': None,
                           'basis': 'inferred_tap_drill'}
    if thread and out['diameter'] is not None and out['diameter']['value_mm'] is not None \
            and out['diameter']['value_mm'] >= thread['major_diameter_mm']:
        return None  # A stated drill at or above the thread major diameter is not a tap drill.
    needs_units = any(out[k] is not None and out[k]['value_mm'] is None for k in ('diameter', 'depth', 'head_diameter', 'head_depth'))
    if out['diameter'] is None:
        out['status'] = 'tap_drill_unknown'
    elif needs_units:
        out['status'] = 'unit_unknown'
    else:
        out['status'] = 'candidate'
    if not out['through'] and out['depth'] is None:
        out['depth_note'] = 'No THRU or depth stated; depth must be reviewed.'
    if out['status'] == 'candidate':
        d = out['diameter']
        if d.get('basis') != 'inferred_tap_drill':
            half = max(d['stated_precision_mm'], 1e-6)
            system = 'metric' if d['unit'] == 'mm' else 'inch'
            out['standard_size'] = match_hole_diameter(d['value_mm'], d['value_mm'] - half, d['value_mm'] + half, system)
    return out


def hole_plan(callout, prefix, note=None):
    """Translate a reviewed, unit-resolved callout into compiler measurements and a hole spec.

    Returns ``{'measurements': {...}, 'hole': {...}, 'quantity': n}``. The caller
    must still supply reviewed ``x``/``y`` references and, for repeated holes, a
    pattern; this function never invents positions.
    """
    if not isinstance(callout, dict) or callout.get('kind') != 'hole_callout' or callout.get('status') != 'candidate':
        raise ValueError('Resolve callout units and drill size before planning')
    if not isinstance(prefix, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,31}', prefix):
        raise ValueError('Invalid measurement prefix')
    evidence = note or f'Hole callout "{callout["text"][:120]}"; reviewed before use.'
    measurements = {}
    hole = {'kind': callout['hole_kind']}

    def add(key, entry, inferred=False):
        mid = f'{prefix}_{key}'
        basis = 'inferred' if inferred or entry.get('basis') == 'inferred_tap_drill' else 'observed'
        measurements[mid] = {'value': entry['value'], 'unit': entry['unit'], 'basis': basis, 'note': evidence}
        return mid

    hole['diameter'] = add('diameter', callout['diameter'])
    if callout['depth'] is not None:
        hole['depth'] = add('depth', callout['depth'])
    if callout['hole_kind'] == 'counterbore':
        hole['head_diameter'] = add('head_diameter', callout['head_diameter'])
        hole['head_depth'] = add('head_depth', callout['head_depth'])
    elif callout['hole_kind'] == 'countersink':
        hole['head_diameter'] = add('head_diameter', callout['head_diameter'])
        hole['included_angle_deg'] = callout['included_angle_deg']
    elif callout['hole_kind'] == 'tapped':
        t = callout['thread']
        unit = t['unit']
        factor = INCH if unit == 'in' else 1.
        hole['thread'] = {'designation': t['designation'],
                          'major_diameter': add('major_diameter', {'value': t['major_diameter_mm'] / factor, 'unit': unit}),
                          'pitch': add('pitch', {'value': t['pitch_mm'] / factor, 'unit': unit}, t['pitch_basis'] != 'stated')}
    return {'measurements': measurements, 'hole': hole, 'quantity': callout['quantity'], 'review_required': True}
