"""Natural-language request → structured engineering specification.

Deterministic and local: no network, no model download. It extracts what the
text states (dimensions with units, material, process, printer, requested
features) and marks everything else as inferred or uncertain. An optional
AI provider (``providers.py``) can propose a plan for object classes no
composer covers; its output is validated, never executed as code.
"""
import re

from . import manufacturing as mfg
from .composers import REGISTRY

NUM = r'(\d+(?:\.\d+)?(?:\s+\d+/\d+)?|\d+/\d+)'
UNIT = r'(mm|millimet(?:er|re)s?|cm|centimet(?:er|re)s?|in(?:ch(?:es)?)?\b|"|ft|feet|foot)'
QUAL = {
    'height': r'(tall|high|height|in height)',
    'width': r'(wide|width|across)',
    'length': r'(long|length|deep|depth)',
    'diameter': r'(diameter|dia\b|bore)',
}


def to_number(text):
    text = text.strip()
    if ' ' in text and '/' in text:
        whole, frac = text.split()
        a, b = frac.split('/')
        return float(whole) + float(a) / float(b)
    if '/' in text:
        a, b = text.split('/')
        return float(a) / float(b)
    return float(text)


def unit_mm(unit):
    u = unit.lower()
    if u.startswith('mm') or u.startswith('millim'):
        return 1.0
    if u.startswith('cm') or u.startswith('centim'):
        return 10.0
    if u in ('ft', 'feet', 'foot'):
        return 304.8
    return 25.4


def dimensions(text):
    """Find '<number><unit> <qualifier>' and '<qualifier> of <number><unit>' phrases."""
    out = []
    t = text.lower()
    for key, q in QUAL.items():
        for m in re.finditer(NUM + r'\s*' + UNIT + r'[\s-]*(?:overall\s+)?' + q, t):
            out.append({'quantity': key, 'value_mm': to_number(m.group(1)) * unit_mm(m.group(2)), 'text': text[m.start():m.end()],
                        'unit': m.group(2)})
        for m in re.finditer(q + r'\s*(?:of|:|=)?\s*' + NUM + r'\s*' + UNIT, t):
            out.append({'quantity': key, 'value_mm': to_number(m.group(2)) * unit_mm(m.group(3)), 'text': text[m.start():m.end()],
                        'unit': m.group(3)})
    for m in re.finditer(NUM + r'\s*' + UNIT + r'\s*[x×]\s*' + NUM + r'\s*' + UNIT + r'?(?:\s*[x×]\s*' + NUM + r'\s*' + UNIT + r'?)?', t):
        u1 = m.group(2)
        vals = [to_number(m.group(1)) * unit_mm(u1), to_number(m.group(3)) * unit_mm(m.group(4) or u1)]
        if m.group(5):
            vals.append(to_number(m.group(5)) * unit_mm(m.group(6) or u1))
        out.append({'quantity': 'envelope', 'value_mm': vals, 'text': text[m.start():m.end()], 'unit': u1})
    return out


def find_material(text):
    t = text.upper()
    for name in ('PETG', 'PLA', 'ABS', 'ASA', 'TPU', 'NYLON', 'ALUMINUM', 'ALUMINIUM', '6061', 'STAINLESS', 'STEEL'):
        m = re.search(r'\b' + name + r'\b', t)
        if m:
            key, _ = mfg.material(name)
            return key, text[m.start():m.end()]
    return None, None


def find_process(text):
    t = text.lower()
    if re.search(r'\bcnc\b|machin(ed|ing)|milled', t):
        return 'cnc'
    if 'sheet metal' in t or 'sheet-metal' in t:
        return 'sheet'
    if re.search(r'print(able|ed|ing)?\b|\bfdm\b|3d[- ]print', t):
        return 'fdm'
    return None


def find_printer(text):
    t = text.lower()
    for alias, key in sorted(mfg.PRINTER_ALIASES.items(), key=lambda x: -len(x[0])):
        if alias in t:
            return key
    return None


def choose_composer(text):
    t = ' ' + text.lower() + ' '
    scores = []
    for name, mod in REGISTRY.items():
        hits = [k for k in mod.KEYWORDS if k in t]
        if hits:
            scores.append((len(hits), -list(REGISTRY).index(name), name, hits))
    if not scores:
        return None, []
    scores.sort(reverse=True)
    return scores[0][2], scores[0][3]


def requested_features(text, composer):
    t = text.lower()
    found = {}
    for key, words in composer.FEATURE_WORDS.items():
        for w in words:
            i = t.find(w)
            if i >= 0:
                found[key] = text[i:i + len(w)]
                break
    return found


def interpret(text, options=None):
    """Return a spec dict. Raises ``LookupError`` when no composer matches."""
    options = options or {}
    spec = {'text': text, 'explicit': [], 'inferred': [], 'uncertain': []}
    name, hits = choose_composer(text)
    if options.get('archetype'):
        name, hits = options['archetype'], ['(selected by caller)']
    if name is None:
        raise LookupError('No built-in design archetype matches this request')
    spec['archetype'] = name
    spec['archetype_evidence'] = hits
    composer = REGISTRY[name]
    dims = dimensions(text)
    spec['dimensions'] = dims
    metric = (any(d['unit'].startswith(('mm', 'millim', 'cm', 'centim')) for d in dims) or 'metric' in text.lower()
              or bool(re.search(r'\d\s*(mm|cm|millimet(?:er|re)s?)\b', text.lower())))
    spec['units'] = options.get('units') or ('mm' if metric else 'in')
    if options.get('units'):
        spec['explicit'].append(('units', options['units'], 'caller option'))
    elif metric:
        spec['explicit'].append(('units', 'mm', 'dimensions stated in metric'))
    else:
        spec['inferred'].append(('units', 'in', 'EZ-CAD default: US customary unless metric is requested'))
    for d in dims:
        if d['quantity'] == 'height' and 'overall_height_mm' not in spec:
            spec['overall_height_mm'] = d['value_mm']
            spec['overall_height_text'] = d['text']
        elif d['quantity'] in ('width', 'length', 'diameter') and f"overall_{d['quantity']}_mm" not in spec:
            spec[f"overall_{d['quantity']}_mm"] = d['value_mm']
            spec[f"overall_{d['quantity']}_text"] = d['text']
        elif d['quantity'] == 'envelope' and 'envelope_mm' not in spec:
            spec['envelope_mm'] = d['value_mm']
            spec['envelope_text'] = d['text']
    mat, mat_text = find_material(text)
    if options.get('material'):
        mat, mat_text = mfg.material(options['material'])[0], 'caller option'
    process = options.get('process') or find_process(text)
    if mat:
        spec['material'] = mat
        spec['explicit'].append(('material', mat, mat_text))
        if not process:
            process = mfg.MATERIALS[mat]['process']
            spec['inferred'].append(('process', process, f'{mat} implies this process'))
    if process:
        spec['process'] = process
        if ('process', process) not in [(a, b) for a, b, _ in spec['inferred']]:
            spec['explicit'].append(('process', process, 'stated'))
    else:
        spec['process'] = getattr(composer, 'DEFAULT_PROCESS', 'fdm')
        spec['inferred'].append(('process', spec['process'], 'No process stated; composer default'))
    if not mat:
        spec['material'] = getattr(composer, 'DEFAULT_MATERIAL', {'fdm': 'PLA', 'cnc': 'AL6061', 'sheet': 'SS304'}[spec['process']])
        spec['inferred'].append(('material', spec['material'], 'No material stated; process default'))
    prn = options.get('printer') or find_printer(text)
    if spec['process'] == 'fdm':
        if prn or options.get('custom_printer'):
            spec['printer'] = prn
            spec['explicit'].append(('printer', prn or 'custom', 'stated'))
        else:
            spec['printer'] = 'bambu_p1s'
            spec['inferred'].append(('printer', 'Bambu Lab P1S', 'No printer stated; default profile'))
        if options.get('custom_printer'):
            spec['custom_printer'] = options['custom_printer']
    if re.search(r'\ball (components|parts)\b', text.lower()) and mat:
        spec['explicit'].append(('material_scope', 'all components', 'stated'))
    spec['features'] = requested_features(text, composer)
    if 'realistic' in text.lower() and not options.get('reference_images'):
        spec['uncertain'].append(('realism', 'Realism is judged by rule-based proportion and feature checks; '
                                              'no reference image was supplied for silhouette comparison'))
    return spec
