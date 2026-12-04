"""Standard drill, tap-drill and fastener-clearance hole sizes for reviewed matching.

Matching is a hypothesis aid: a measured or stated diameter is compared against
published size series inside an explicit interval. A unique match is suggested;
several matches are ambiguous and none are forced. Nothing here certifies a fit,
a tolerance class or a manufacturing process.

Sources of the tabulated values:
- Fractional, number (#1-#60) and letter (A-Z) twist drill diameters: the
  standard jobber drill series (ASME B94.11M size designations).
- Unified inch tap drills: common ~75 % thread engagement shop values.
- Inch clearance holes: ASME B18.2.8 close / normal / loose minimum hole
  diameters as tabulated to three decimals.
- Metric clearance holes: ISO 273 fine / medium / coarse series.
- Metric coarse pitches: ISO 261/262; metric tap drill is the usual D - P rule.
"""
import copy
from fractions import Fraction
from functools import lru_cache
import math
import re

INCH = 25.4

NUMBER_DRILLS_IN = (
    .2280, .2210, .2130, .2090, .2055, .2040, .2010, .1990, .1960, .1935,
    .1910, .1890, .1850, .1820, .1800, .1770, .1730, .1695, .1660, .1610,
    .1590, .1570, .1540, .1520, .1495, .1470, .1440, .1405, .1360, .1285,
    .1200, .1160, .1130, .1110, .1100, .1065, .1040, .1015, .0995, .0980,
    .0960, .0935, .0890, .0860, .0820, .0810, .0785, .0760, .0730, .0700,
    .0670, .0635, .0595, .0550, .0520, .0465, .0430, .0420, .0410, .0400,
)
LETTER_DRILLS_IN = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ', (
    .234, .238, .242, .246, .250, .257, .261, .266, .272, .277, .281, .290, .295,
    .302, .316, .323, .332, .339, .348, .358, .368, .377, .386, .397, .404, .413)))

# Unified screw sizes: designation -> major diameter (in).
INCH_SCREW_MAJOR = {
    '#0': .060, '#1': .073, '#2': .086, '#3': .099, '#4': .112, '#5': .125, '#6': .138,
    '#8': .164, '#10': .190, '#12': .216, '1/4': .25, '5/16': .3125, '3/8': .375,
    '7/16': .4375, '1/2': .5, '9/16': .5625, '5/8': .625, '3/4': .75, '7/8': .875, '1': 1.,
}
# (size, threads per inch) -> (series, tap drill designation).
INCH_TAP_DRILLS = {
    ('#0', 80): ('UNF', '3/64'), ('#2', 56): ('UNC', '#50'), ('#2', 64): ('UNF', '#50'),
    ('#4', 40): ('UNC', '#43'), ('#4', 48): ('UNF', '#42'), ('#6', 32): ('UNC', '#36'),
    ('#6', 40): ('UNF', '#33'), ('#8', 32): ('UNC', '#29'), ('#8', 36): ('UNF', '#29'),
    ('#10', 24): ('UNC', '#25'), ('#10', 32): ('UNF', '#21'), ('1/4', 20): ('UNC', '#7'),
    ('1/4', 28): ('UNF', '#3'), ('5/16', 18): ('UNC', 'F'), ('5/16', 24): ('UNF', 'I'),
    ('3/8', 16): ('UNC', '5/16'), ('3/8', 24): ('UNF', 'Q'), ('7/16', 14): ('UNC', 'U'),
    ('7/16', 20): ('UNF', '25/64'), ('1/2', 13): ('UNC', '27/64'), ('1/2', 20): ('UNF', '29/64'),
    ('5/8', 11): ('UNC', '17/32'), ('5/8', 18): ('UNF', '37/64'), ('3/4', 10): ('UNC', '21/32'),
    ('3/4', 16): ('UNF', '11/16'),
}
# ASME B18.2.8 minimum clearance hole diameters (in): close, normal, loose.
INCH_CLEARANCE = {
    '#2': (.094, .102, .116), '#4': (.120, .128, .144), '#5': (.141, .156, .172),
    '#6': (.154, .170, .185), '#8': (.180, .196, .213), '#10': (.206, .221, .238),
    '1/4': (.266, .281, .297), '5/16': (.328, .344, .359), '3/8': (.391, .406, .422),
    '7/16': (.453, .469, .484), '1/2': (.531, .562, .609), '5/8': (.656, .688, .734),
    '3/4': (.781, .812, .906),
}
METRIC_COARSE_PITCH = {
    1.6: .35, 2.: .4, 2.5: .45, 3.: .5, 3.5: .6, 4.: .7, 5.: .8, 6.: 1., 8.: 1.25,
    10.: 1.5, 12.: 1.75, 14.: 2., 16.: 2., 20.: 2.5, 24.: 3.,
}
# ISO 273 clearance holes (mm): fine, medium, coarse.
METRIC_CLEARANCE = {
    2.: (2.2, 2.4, 2.6), 2.5: (2.7, 2.9, 3.1), 3.: (3.2, 3.4, 3.6), 4.: (4.3, 4.5, 4.8),
    5.: (5.3, 5.5, 5.8), 6.: (6.4, 6.6, 7.), 8.: (8.4, 9., 10.), 10.: (10.5, 11., 12.),
    12.: (13., 13.5, 14.5), 14.: (15., 15.5, 16.5), 16.: (17., 17.5, 18.5), 20.: (21., 22., 24.),
}
INCH_FITS = ('close', 'normal', 'loose')
METRIC_FITS = ('fine', 'medium', 'coarse')
# Clearance values are published to three decimals; attach them to drills that round to them.
CLEARANCE_ROUNDING_IN = .0005 + 1e-9


def drill_diameter_in(designation):
    """Inch diameter of a fractional ('17/64'), number ('#7') or letter ('F') drill."""
    if not isinstance(designation, str):
        raise ValueError('Drill designation must be text')
    d = designation.strip().upper()
    if re.fullmatch(r'#\d{1,2}', d) and 1 <= int(d[1:]) <= len(NUMBER_DRILLS_IN):
        return NUMBER_DRILLS_IN[int(d[1:]) - 1]
    if d in LETTER_DRILLS_IN:
        return LETTER_DRILLS_IN[d]
    if re.fullmatch(r'\d{1,2}/\d{1,2}', d):
        value = Fraction(d)
        if value.denominator in (2, 4, 8, 16, 32, 64) and 0 < value <= 1:
            return float(value)
    raise ValueError('Unknown standard drill designation')


def _fraction_name(k):
    f = Fraction(k, 64)
    return '1' if f == 1 else f'{f.numerator}/{f.denominator}'


def _inch_series():
    """[(designation, family, diameter_in)] for the inch drill series."""
    rows = [(_fraction_name(k), 'fractional_drill', k / 64) for k in range(1, 65)]
    rows += [(f'#{i + 1}', 'number_drill', d) for i, d in enumerate(NUMBER_DRILLS_IN)]
    rows += [(k, 'letter_drill', d) for k, d in LETTER_DRILLS_IN.items()]
    return rows


def _metric_series():
    """[(designation, family, diameter_mm)]: 0.1 mm steps to 10 mm, 0.5 mm steps to 25 mm."""
    sizes = [round(.5 + .1 * i, 1) for i in range(96)] + [round(10.5 + .5 * i, 1) for i in range(30)]
    return [(f'{s:g} mm', 'metric_drill', s) for s in sizes]


def _inch_roles():
    roles = {}
    for (size, tpi), (series, drill) in INCH_TAP_DRILLS.items():
        roles.setdefault(('exact', drill_diameter_in(drill)), []).append(
            {'role': 'tap_drill', 'thread': f'{size}-{tpi} {series}', 'basis': 'approx_75pct_thread'})
    for size, values in INCH_CLEARANCE.items():
        for fit, value in zip(INCH_FITS, values):
            roles.setdefault(('rounded', value), []).append(
                {'role': 'clearance', 'fastener': size, 'fit': fit, 'standard': 'ASME B18.2.8'})
    return roles


def _metric_roles():
    roles = {}
    for major, pitch in METRIC_COARSE_PITCH.items():
        roles.setdefault(round(major - pitch, 3), []).append(
            {'role': 'tap_drill', 'thread': f'M{major:g}x{pitch:g}', 'basis': 'D_minus_P'})
    for major, values in METRIC_CLEARANCE.items():
        for fit, value in zip(METRIC_FITS, values):
            roles.setdefault(round(value, 3), []).append(
                {'role': 'clearance', 'fastener': f'M{major:g}', 'fit': fit, 'standard': 'ISO 273'})
    return roles


@lru_cache(maxsize=2)
def _catalog(system):
    """Distinct standard diameters with every designation and role sharing that size."""
    entries = {}
    if system == 'inch':
        roles = _inch_roles()
        for name, family, dia in _inch_series():
            key = round(dia, 6)
            e = entries.setdefault(key, {'diameter_in': dia, 'value_mm': dia * INCH, 'designations': [], 'roles': []})
            e['designations'].append({'designation': name, 'family': family})
        for (kind, value), items in roles.items():
            for key, e in entries.items():
                close = abs(key - value) < 1e-9 if kind == 'exact' else abs(key - value) <= CLEARANCE_ROUNDING_IN
                if close:
                    e['roles'].extend(dict(r) for r in items)
    elif system == 'metric':
        roles = _metric_roles()
        for name, family, dia in _metric_series():
            key = round(dia, 3)
            e = entries.setdefault(key, {'value_mm': dia, 'designations': [], 'roles': []})
            e['designations'].append({'designation': name, 'family': family})
        for value, items in roles.items():
            if value not in entries:
                # A tap drill such as 2.05 mm (M2.5) sits between the 0.1 mm series steps.
                entries[value] = {'value_mm': value, 'designations': [{'designation': f'{value:g} mm', 'family': 'metric_drill'}], 'roles': []}
            entries[value]['roles'].extend(dict(r) for r in items)
    else:
        raise ValueError('Hole standard system must be inch or metric')
    return tuple(sorted(entries.values(), key=lambda e: e['value_mm']))


def _finite(value, name):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f'Invalid {name}')
    return float(value)


def match_hole_diameter(value_mm, low_mm, high_mm, system='inch'):
    """Rank standard hole sizes inside [low_mm, high_mm] around a measured diameter.

    ``system`` is ``'inch'`` (the product default) or ``'metric'``. Returns a
    suggestion only when exactly one distinct standard diameter lies inside the
    interval. The interval must express real measurement or stated-precision
    bounds; it is never widened to find a match.
    """
    value = _finite(value_mm, 'hole diameter')
    low, high = _finite(low_mm, 'hole interval'), _finite(high_mm, 'hole interval')
    if not 0 < low <= value <= high <= 1e6:
        raise ValueError('Hole interval must bracket a positive diameter')
    eps = 1e-9 * max(1., high)
    inside = [dict(copy.deepcopy(e), deviation_mm=e['value_mm'] - value) for e in _catalog(system) if low - eps <= e['value_mm'] <= high + eps]
    inside.sort(key=lambda e: (abs(e['deviation_mm']), e['value_mm']))
    status = 'unique_standard_size' if len(inside) == 1 else 'ambiguous_standard_size' if inside else 'no_standard_size_in_interval'
    return {'system': system, 'measured_mm': value, 'interval_mm': [low, high], 'status': status,
            'suggested': inside[0] if len(inside) == 1 else None, 'candidates': inside[:8],
            'review_required': True, 'basis': 'inferred'}


def thread_spec(size, pitch_value, unit):
    """Resolve a thread to major diameter, pitch and nominal tap drill (all mm).

    Inch: ``size`` is '#10' or '1/4' style and ``pitch_value`` threads per inch.
    Metric: ``size`` is the nominal major diameter in mm and ``pitch_value`` the
    pitch in mm, or None for the ISO coarse pitch (reported as inferred).
    """
    if unit == 'in':
        if size not in INCH_SCREW_MAJOR or type(pitch_value) is not int or not 4 <= pitch_value <= 80:
            raise ValueError('Unknown unified thread size or pitch')
        major = INCH_SCREW_MAJOR[size]
        known = INCH_TAP_DRILLS.get((size, pitch_value))
        drill = None
        if known:
            drill = {'designation': known[1], 'value_mm': drill_diameter_in(known[1]) * INCH, 'basis': 'approx_75pct_thread'}
        return {'designation': f'{size}-{pitch_value}', 'series': known[0] if known else None, 'unit': 'in',
                'major_diameter_mm': major * INCH, 'pitch_mm': INCH / pitch_value, 'threads_per_inch': pitch_value,
                'pitch_basis': 'stated', 'tap_drill': drill}
    if unit == 'mm':
        major = _finite(size, 'metric thread size')
        basis = 'stated'
        if pitch_value is None:
            if major not in METRIC_COARSE_PITCH:
                raise ValueError('Metric thread pitch is not stated and has no coarse default')
            pitch_value, basis = METRIC_COARSE_PITCH[major], 'inferred_iso_coarse'
        pitch = _finite(pitch_value, 'metric thread pitch')
        if not 0 < pitch < major / 2:
            raise ValueError('Invalid metric thread pitch')
        drill = round(major - pitch, 3)
        return {'designation': f'M{major:g}x{pitch:g}', 'series': 'ISO metric', 'unit': 'mm',
                'major_diameter_mm': major, 'pitch_mm': pitch, 'pitch_basis': basis,
                'tap_drill': {'designation': f'{drill:g} mm', 'value_mm': drill, 'basis': 'D_minus_P'}}
    raise ValueError('Thread unit must be in or mm')
