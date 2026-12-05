"""Design record: requirements, parameters, components, joints, fits.

A ``Design`` is the engineering-level state behind a generated assembly. It
keeps three kinds of statement apart, as required by the design pipeline:

* ``explicit``  – stated by the user (with the source text span),
* ``inferred``  – an engineering default chosen by the engine (with rationale),
* ``uncertain`` – an open question the engine could not resolve.

Parameters remember which components read them, so an edit regenerates only
the components that depend on it.
"""
import copy

from .native import digest


class Params:
    """Parameter table that records which component reads which value."""

    def __init__(self, rows):
        self.rows = rows          # name -> {value, unit, source, rationale}
        self.reads = {}           # component id -> set(names)
        self.current = None

    def __call__(self, name):
        if name not in self.rows:
            raise KeyError('Unknown design parameter ' + name)
        if self.current:
            self.reads.setdefault(self.current, set()).add(name)
        return self.rows[name]['value']

    def reading(self, component):
        self.current = component
        return self

    def done(self):
        self.current = None


class Design:
    def __init__(self, name, units, context):
        self.name = name
        self.units = units
        self.context = context            # process, material, printer, rules
        self.requirements = []
        self.parameters = {}
        self.components = []
        self.fits = []
        self.calcs = []
        self.compliant = []               # intended elastic contacts (springs)
        self.motions = []                 # verification scenarios
        self.history = []
        self.revision = 0
        self.dependencies = {}
        self.probes = []                  # requirement-driven geometric probes
        self.dimension_checks = []

    # --- statements -----------------------------------------------------------
    def require(self, rid, text, kind, **extra):
        if kind not in ('explicit', 'inferred', 'uncertain'):
            raise ValueError('Requirement kind must be explicit, inferred or uncertain')
        row = {'id': rid, 'text': text, 'kind': kind}
        row.update(extra)
        self.requirements = [r for r in self.requirements if r['id'] != rid] + [row]
        return row

    def parameter(self, name, value, unit, source, rationale, explicit_text=None, minimum=None, maximum=None):
        row = {'value': value, 'unit': unit, 'source': source, 'rationale': rationale}
        if explicit_text:
            row['from_text'] = explicit_text
        if minimum is not None:
            row['min'] = minimum
        if maximum is not None:
            row['max'] = maximum
        self.parameters[name] = row
        return value

    # --- components -------------------------------------------------------------
    def component(self, cid, name, document, role, parent=None, joint=None, placement=None,
                  print_hint=None, quantity=1, requirement_ids=()):
        comp = {'id': cid, 'name': name, 'document': document, 'role': role, 'parent': parent,
                'joint': joint or {'kind': 'fixed'}, 'placement': placement or {},
                'print': print_hint or {}, 'quantity': quantity, 'requirements': list(requirement_ids),
                'sha256': digest(document)}
        self.components = [c for c in self.components if c['id'] != cid] + [comp]
        return comp

    def get(self, cid):
        return next(c for c in self.components if c['id'] == cid)

    def fit(self, a, b, kind, nominal_mm, note='', region=None, parameter=None):
        row = {'a': a, 'b': b, 'kind': kind, 'nominal_radial_mm': nominal_mm, 'note': note}
        if parameter:
            row['parameter'] = parameter      # design parameter that controls this fit
        if region:
            row['measure_region_mm'] = list(region)     # restrict to the fitted feature (exclude seating faces)
        self.fits.append(row)

    def calc(self, ref, record, components):
        rec = dict(record)
        rec['id'] = ref
        rec['components'] = list(components)
        self.calcs.append(rec)

    def probe(self, **p):
        self.probes = [x for x in self.probes if x['id'] != p['id']] + [p]

    def dimension(self, **d):
        self.dimension_checks = [x for x in self.dimension_checks if x['id'] != d['id']] + [d]

    def motion(self, name, driver, start, end, samples=9, hold=None, expect_stop_beyond=True):
        self.motions.append({'name': name, 'driver': driver, 'start': start, 'end': end, 'samples': samples,
                             'hold': hold or {}, 'expect_stop_beyond': expect_stop_beyond})

    # --- native documents ----------------------------------------------------------
    def assembly_document(self, poses=None):
        """EZasm: ordinary component features with parent/joint data."""
        feats = []
        for c in self.components:
            f = {'id': c['id'], 'type': 'component', 'name': c['name'], 'document': copy.deepcopy(c['document'])}
            for k in ('tx', 'ty', 'tz', 'rx', 'ry', 'rz'):
                if c['placement'].get(k):
                    f[k] = float(c['placement'][k])
            if c['parent']:
                f['parent'] = c['parent']
            j = copy.deepcopy(c['joint'])
            if poses and c['id'] in poses and j.get('kind') != 'fixed':
                j['value'] = float(poses[c['id']])
            if j.get('kind', 'fixed') != 'fixed' or c['parent']:
                f['joint'] = j
            feats.append(f)
        return {'version': 1, 'units': self.units, 'name': self.name, 'features': feats,
                'metadata': {'generator': 'ezcad.mechdesign', 'design_revision': self.revision}}

    def summary(self):
        return {'name': self.name, 'units': self.units, 'revision': self.revision,
                'context': self.context, 'requirements': self.requirements, 'parameters': self.parameters,
                'components': [{k: c[k] for k in ('id', 'name', 'role', 'parent', 'joint', 'quantity', 'requirements', 'sha256', 'print')}
                               for c in self.components],
                'fits': self.fits, 'calculations': self.calcs, 'compliant_contacts': self.compliant,
                'motions': self.motions, 'history': self.history, 'probes': self.probes,
                'dimension_checks': self.dimension_checks,
                'dependencies': {k: sorted(v) for k, v in self.dependencies.items()}}
