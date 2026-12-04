"""Counterbore and countersink presets for common socket cap screws.

Values are tabulated from published references, not derived:

- Inch socket head cap screws (ASME B18.3): counterbore diameter B and
  depth H from the "Drill and Counterbore Sizes for Socket Head Cap Screws"
  table reproduced in Machinery's Handbook (29th/30th ed.). H equals the
  maximum head height, so the head seats flush.
- Metric socket head cap screws: counterbore diameter X from Machinery's
  Handbook, "Drill and Counterbore Sizes for Metric Socket Head Cap Screws"
  (ASME B18.3.1M); depth is ISO 4762 maximum head height k, which equals the
  nominal thread diameter.
- Inch flat countersunk head cap screws (ASME B18.3 Table 2A): theoretical
  sharp maximum head diameter, 82 degree head.
- Metric flat countersunk head cap screws (ISO 10642): theoretical maximum
  head diameter dk, 90 degree head.

Countersinks use the theoretical sharp head diameter so the head sits flush.
The drill is the standard clearance hole (inch normal fit, metric medium);
change it with the clearance picker if another fit is required. These are
design starting points, not a fit certification.
"""
from fractions import Fraction

from .hole_standards import INCH, INCH_CLEARANCE, METRIC_CLEARANCE

# size: (counterbore diameter B, depth H), inches.
SHCS_INCH = {
    '#0': ('1/8', .060), '#1': ('5/32', .073), '#2': ('3/16', .086), '#3': ('7/32', .099),
    '#4': ('7/32', .112), '#5': ('1/4', .125), '#6': ('9/32', .138), '#8': ('5/16', .164),
    '#10': ('3/8', .190), '1/4': ('7/16', .250), '5/16': ('17/32', .312), '3/8': ('5/8', .375),
    '7/16': ('23/32', .438), '1/2': ('13/16', .500), '5/8': ('1', .625), '3/4': ('1 3/16', .750),
    '7/8': ('1 3/8', .875), '1': ('1 5/8', 1.000),
}
# nominal diameter (mm): counterbore diameter X (mm). Depth = d.
SHCS_METRIC = {
    1.6: 3.50, 2: 4.40, 2.5: 5.40, 3: 6.50, 4: 8.25, 5: 9.75, 6: 11.25, 8: 14.25,
    10: 17.25, 12: 19.25, 14: 22.25, 16: 25.50, 20: 31.50, 24: 37.50, 30: 47.50,
}
# size: (theoretical sharp max head diameter, head height), inches; 82 deg.
FHCS_INCH = {
    '#0': (.138, .044), '#1': (.168, .054), '#2': (.197, .064), '#3': (.226, .073),
    '#4': (.255, .083), '#5': (.281, .090), '#6': (.307, .097), '#8': (.359, .112),
    '#10': (.411, .127), '1/4': (.531, .161), '5/16': (.656, .198), '3/8': (.781, .234),
    '7/16': (.844, .234), '1/2': (.938, .251), '5/8': (1.188, .324), '3/4': (1.438, .396),
    '7/8': (1.688, .468), '1': (1.938, .540),
}
# nominal diameter (mm): (theoretical max head diameter dk, head height k); 90 deg.
FHCS_METRIC = {
    3: (6.72, 1.86), 4: (8.96, 2.48), 5: (11.20, 3.10), 6: (13.44, 3.72), 8: (17.92, 4.96),
    10: (22.40, 6.20), 12: (26.88, 7.44), 14: (30.80, 8.40), 16: (33.60, 8.80), 20: (40.32, 10.16),
}
FHCS_INCH_ANGLE, FHCS_METRIC_ANGLE = 82.0, 90.0


def fraction_in(text):
    whole, _, frac = text.rpartition(' ')
    return float(int(whole or 0) + Fraction(frac))


def _drill(system, size):
    if system == 'inch' and size in INCH_CLEARANCE:
        return INCH_CLEARANCE[size][1] * INCH, 'normal fit'
    if system == 'metric' and float(size) in METRIC_CLEARANCE:
        return METRIC_CLEARANCE[float(size)][1], 'medium'
    return None, None


def head_catalog():
    """Counterbore (socket head) and countersink (flat head) presets in mm."""
    rows = []
    for size, (b, h) in SHCS_INCH.items():
        drill, fit = _drill('inch', size)
        rows.append({'id': f'{size} SHCS', 'kind': 'counterbore', 'system': 'inch', 'fastener': size,
                     'standard': 'ASME B18.3', 'head_diameter_mm': fraction_in(b) * INCH, 'head_depth_mm': h * INCH,
                     'drill_mm': drill, 'drill_fit': fit,
                     'label': f'{size} · C’BORE Ø{b} × {h:.3f}'.replace('0.', '.')})
    for d, x in SHCS_METRIC.items():
        drill, fit = _drill('metric', d)
        rows.append({'id': f'M{d:g} SHCS', 'kind': 'counterbore', 'system': 'metric', 'fastener': f'M{d:g}',
                     'standard': 'ISO 4762', 'head_diameter_mm': float(x), 'head_depth_mm': float(d),
                     'drill_mm': drill, 'drill_fit': fit,
                     'label': f'M{d:g} · C’BORE Ø{x:g} × {d:g} mm'})
    for size, (a, h) in FHCS_INCH.items():
        drill, fit = _drill('inch', size)
        rows.append({'id': f'{size} FHCS', 'kind': 'countersink', 'system': 'inch', 'fastener': size,
                     'standard': 'ASME B18.3', 'head_diameter_mm': a * INCH, 'included_angle': FHCS_INCH_ANGLE,
                     'head_height_mm': h * INCH, 'drill_mm': drill, 'drill_fit': fit,
                     'label': f'{size} · CSK Ø{a:.3f} × 82°'.replace(' 0.', ' .').replace('Ø0.', 'Ø.')})
    for d, (dk, k) in FHCS_METRIC.items():
        drill, fit = _drill('metric', d)
        rows.append({'id': f'M{d:g} FHCS', 'kind': 'countersink', 'system': 'metric', 'fastener': f'M{d:g}',
                     'standard': 'ISO 10642', 'head_diameter_mm': dk, 'included_angle': FHCS_METRIC_ANGLE,
                     'head_height_mm': k, 'drill_mm': drill, 'drill_fit': fit,
                     'label': f'M{d:g} · CSK Ø{dk:g} × 90°'})
    return rows
