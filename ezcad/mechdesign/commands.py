"""Transactional, discoverable modeling command interface.

One interface for the GUI, local scripts, the programmable terminal, AI
assistants and BEAN. Every command returns an execution receipt:

    {operation, inputs, ok, created, modified, validation, warnings, errors,
     revision, document_sha256, seconds}

Commands run inside a transaction: the session state is snapshotted first
and restored on any failure, so a failed command leaves no partial change.
Inputs are JSON data only. No command executes caller-supplied code.
"""
import copy
import hashlib
import json
import time
from pathlib import Path

from . import engine
from .native import PartBuilder, canonical, digest
from ..kernel import rebuild

VERSION = 1


def _schema(desc, **params):
    return {'description': desc, 'parameters': params}


COMMANDS = {
    'commands.list': _schema('List available commands with parameter schemas.'),
    'design.interpret': _schema('Parse a natural-language request into a structured specification (no geometry).',
                                text='string', options='object?'),
    'design.generate': _schema('Interpret, generate native parts/assembly, verify and correct.',
                               text='string', options='object? {units, material, process, printer, custom_printer, archetype}',
                               verify_motion='bool? (default true)'),
    'design.summary': _schema('Requirements (explicit/inferred/uncertain), parameters, components, joints, history.'),
    'design.set_parameter': _schema('Edit a design parameter; only dependent components regenerate; re-verify.',
                                    name='string', value='number', verify='bool? (default true)'),
    'design.verify': _schema('Run verification on the current design.', motion='bool? (default true)'),
    'design.realism': _schema('Rule-based realism checks and optional reference-image silhouette comparison.',
                              references='list? [{path, view: front|side|top, threshold?}]'),
    'design.refine': _schema('Cosmetic refinement passes; functional verification must not degrade (else rolled back).',
                             references='list?', passes='int? (default 2)'),
    'design.export': _schema('Write the design package (EZpt/EZasm/STEP/STL/3MF/BOM/reports/views).',
                             output_dir='string (caller-selected)', views='bool?', zip='bool?'),
    'design.document': _schema('Return a native document: the EZasm assembly or one EZpt part.', component='string?'),
    'part.create': _schema('Start a native part document.', name='string', units='"in"|"mm"', material='string?'),
    'part.feature': _schema('Append one generator operation to a part (box, cylinder, prism, ellipse_loft, rect_loft, '
                            'revolve_profile, hole, shell_top, thread, mirror, circular_pattern, linear_pattern, fillet).',
                            part='string', op='string', args='object'),
    'part.inspect': _schema('Rebuild a part through the kernel and return exact properties.', part='string'),
    'assembly.add_component': _schema('Add a part to the session assembly with optional parent and joint.',
                                      part='string', id='string', parent='string?', joint='object?', placement='object?'),
    'assembly.inspect': _schema('Interference at rest for the session assembly.'),
    'session.undo': _schema('Restore the state before the last successful command.'),
    'session.redo': _schema('Re-apply an undone command state.'),
}

PART_OPS = {'box', 'cylinder', 'prism', 'ellipse_loft', 'rect_loft', 'revolve_profile', 'hole', 'shell_top', 'shell_bottom',
            'thread', 'mirror', 'circular_pattern', 'linear_pattern', 'fillet', 'param'}


class Session:
    def __init__(self):
        self.design = None
        self.report = None
        self.parts = {}            # free-form parts built command by command
        self.assembly = []         # free-form assembly components
        self.revision = 0
        self.undo_stack = []
        self.redo_stack = []

    # -- state -----------------------------------------------------------------
    def _snapshot(self):
        return copy.deepcopy((self.design, self.report, self.parts, self.assembly, self.revision))

    def _restore(self, snap):
        self.design, self.report, self.parts, self.assembly, self.revision = snap

    def _doc_sha(self):
        if self.design:
            return digest(self.design.assembly_document())
        if self.assembly:
            return hashlib.sha256(canonical({'a': self.assembly}).encode()).hexdigest()
        return None

    # -- execution ---------------------------------------------------------------
    def execute(self, command):
        t0 = time.time()
        if not isinstance(command, dict) or not isinstance(command.get('operation'), str):
            raise ValueError('Command must be an object with an "operation" string')
        op = command['operation']
        args = command.get('parameters', {}) or {}
        receipt = {'version': VERSION, 'operation': op, 'inputs': args, 'ok': False, 'created': [], 'modified': [],
                   'validation': None, 'warnings': [], 'errors': []}
        if op not in COMMANDS:
            receipt['errors'].append(f'Unknown operation {op}; call commands.list')
            receipt['revision'] = self.revision
            return receipt
        snap = self._snapshot()
        try:
            handler = getattr(self, 'op_' + op.replace('.', '_'))
            out = handler(receipt, **args)
            receipt['ok'] = True
            if out is not None:
                receipt['result'] = out
            if op not in ('commands.list', 'design.summary', 'design.document', 'part.inspect', 'assembly.inspect',
                          'design.interpret', 'session.undo', 'session.redo', 'design.export', 'design.realism'):
                self.revision += 1
                self.undo_stack.append(snap)
                self.redo_stack.clear()
        except Exception as exc:  # transactional rollback
            self._restore(snap)
            receipt['errors'].append(f'{type(exc).__name__}: {exc}')
            receipt['rolled_back'] = True
        receipt['revision'] = self.revision
        receipt['document_sha256'] = self._doc_sha()
        receipt['seconds'] = round(time.time() - t0, 3)
        return receipt

    # -- discovery -----------------------------------------------------------------
    def op_commands_list(self, r):
        return {'commands': COMMANDS, 'part_ops': sorted(PART_OPS)}

    # -- design pipeline -------------------------------------------------------------
    def op_design_interpret(self, r, text, options=None):
        spec = engine.interpret(text, options)
        return {k: v for k, v in spec.items() if k != 'text'}

    def op_design_generate(self, r, text, options=None, verify_motion=True):
        try:
            d, rep = engine.generate(text, options, verify_motion=verify_motion)
        except LookupError:
            from . import providers
            if not providers.configured():
                raise LookupError('No built-in design archetype matches this request '
                                  f"(available: {', '.join(sorted(engine.REGISTRY))}). Configure a local or external AI "
                                  'provider (EZCAD_AI_PROVIDER) to plan it with modeling commands, or build it with part.* commands.')
            plan = providers.ask(text)
            r['warnings'].append('Planned by external AI provider; geometry verified like any other design')
            if 'archetype' in plan:
                d, rep = engine.generate(text, {**(options or {}), **plan['options'], 'archetype': plan['archetype']},
                                         verify_motion=verify_motion)
            else:
                receipts = [self.execute(c) for c in plan['commands']]
                r['created'] = [x for rc in receipts for x in rc['created']]
                return {'provider_commands': len(receipts), 'failed': [rc for rc in receipts if not rc['ok']]}
        self.design, self.report = d, rep
        r['created'] = [c['id'] for c in d.components]
        r['validation'] = rep['counts']
        r['warnings'] = [f"{c['status']}: {c['check']}" for c in rep['checks'] if c['status'] in ('FAIL', 'UNVERIFIED')]
        return {'design': d.name, 'archetype': d.archetype, 'units': d.units, 'components': len(d.components),
                'corrections': [p.get('changes', []) for p in rep['passes'][1:]]}

    def _need_design(self):
        if self.design is None:
            raise ValueError('No design in this session; run design.generate first')

    def op_design_summary(self, r):
        self._need_design()
        return self.design.summary()

    def op_design_set_parameter(self, r, name, value, verify=True):
        self._need_design()
        out = engine.set_parameter(self.design, name, value, verify_after=verify)
        r['modified'] = out['regeneration']['regenerated']
        r['unchanged'] = out['regeneration']['unchanged']
        if verify:
            self.report = out['report']
            r['validation'] = self.report['counts']
        return out['regeneration']

    def op_design_verify(self, r, motion=True):
        self._need_design()
        self.report = engine.run(self.design, motion=motion)
        r['validation'] = self.report['counts']
        return {'counts': self.report['counts'], 'passes': self.report['passes']}

    def op_design_realism(self, r, references=None):
        self._need_design()
        from .realism import analyse
        rows = analyse(self.design, references)
        r['validation'] = {k: sum(1 for x in rows if x['status'] == k) for k in ('PASS', 'FAIL', 'UNVERIFIED', 'NOT APPLICABLE')}
        return rows

    def op_design_refine(self, r, references=None, passes=2):
        self._need_design()
        from .realism import refine
        log = refine(self.design, references, passes)
        r['modified'] = sorted({c['parameter'] for e in log for c in e['changes']})
        self.report = engine.run(self.design)
        r['validation'] = self.report['counts']
        return log

    def op_design_export(self, r, output_dir, views=True, zip=False):
        self._need_design()
        if self.report is None:
            raise ValueError('Verify before exporting')
        from .package import export_package
        out = Path(output_dir)
        if out.exists() and any(out.iterdir()):
            raise ValueError('Output directory must be new or empty')
        m = export_package(self.design, self.report, out, views=views, zip_name=(out.name + '.zip') if zip else None)
        r['created'] = [f['path'] for f in m['files']]
        return {'files': len(m['files']), 'manifest': str(out / 'manifest.json'), 'zip': m.get('zip')}

    def op_design_document(self, r, component=None):
        self._need_design()
        if component:
            return self.design.get(component)['document']
        return self.design.assembly_document()

    # -- free-form modeling ---------------------------------------------------------------
    def op_part_create(self, r, name, units='in', material=None):
        if name in self.parts:
            raise ValueError('Part already exists: ' + name)
        self.parts[name] = PartBuilder(name, units, material)
        r['created'] = [name]

    def op_part_feature(self, r, part, op, args=None):
        if part not in self.parts:
            raise ValueError('Unknown part ' + part)
        if op not in PART_OPS:
            raise ValueError('Unsupported part operation ' + op)
        pb = self.parts[part]
        before = len(pb.features)
        args = dict(args or {})
        for k in ('center_xy', 'start', 'size'):
            if k in args and isinstance(args[k], list):
                args[k] = tuple(args[k])
        out = getattr(pb, op)(**args)
        doc, shape = pb.build()           # rejects the operation if the kernel cannot rebuild
        new = [f['id'] for f in pb.features[before:]]
        r['created'] = new
        r['validation'] = {'valid': bool(shape.isValid()), 'volume_mm3': shape.Volume(), 'solids': len(shape.Solids())}
        return {'feature_ids': new}

    def op_part_inspect(self, r, part):
        if part not in self.parts:
            raise ValueError('Unknown part ' + part)
        from ..agent import describe
        doc, shape = self.parts[part].build()
        return {'properties': describe(shape), 'document': doc}

    def op_assembly_add_component(self, r, part, id, parent=None, joint=None, placement=None):
        if part not in self.parts:
            raise ValueError('Unknown part ' + part)
        if any(c['id'] == id for c in self.assembly):
            raise ValueError('Component id already used')
        if parent and not any(c['id'] == parent for c in self.assembly):
            raise ValueError('Parent must be an earlier component')
        f = {'id': id, 'type': 'component', 'name': part, 'document': self.parts[part].document()}
        f.update({k: float(v) for k, v in (placement or {}).items() if k in ('tx', 'ty', 'tz', 'rx', 'ry', 'rz')})
        if parent:
            f['parent'] = parent
        if joint:
            f['joint'] = joint
        self.assembly.append(f)
        from ..motion import Assembly
        Assembly({'version': 1, 'features': self.assembly}, rebuild)   # validates tree, joints and limits
        r['created'] = [id]

    def op_assembly_inspect(self, r):
        from ..motion import Assembly, collisions
        if not self.assembly:
            raise ValueError('Assembly is empty')
        a = Assembly({'version': 1, 'features': self.assembly}, rebuild)
        hits = collisions(a.pose())
        r['validation'] = {'interferences': len(hits)}
        return {'interferences': hits, 'document': {'version': 1, 'units': 'in', 'features': self.assembly}}

    # -- history -----------------------------------------------------------------------------
    def op_session_undo(self, r):
        if not self.undo_stack:
            raise ValueError('Nothing to undo')
        self.redo_stack.append(self._snapshot())
        self._restore(self.undo_stack.pop())

    def op_session_redo(self, r):
        if not self.redo_stack:
            raise ValueError('Nothing to redo')
        self.undo_stack.append(self._snapshot())
        self._restore(self.redo_stack.pop())


_SESSIONS = {}


def session(key='default'):
    if key not in _SESSIONS:
        _SESSIONS[key] = Session()
    return _SESSIONS[key]


def main(argv=None):
    """JSON-lines command runner: one command object per line on stdin."""
    import argparse
    import sys
    ap = argparse.ArgumentParser(prog='python -m ezcad.mechdesign',
                                 description='EZ-CAD mechanical design commands (JSON lines in, receipts out)')
    ap.add_argument('--text', help='Generate a design from this request, verify it and print the receipt')
    ap.add_argument('--export', help='With --text: write the design package to this new directory')
    a = ap.parse_args(argv)
    s = Session()
    if a.text:
        rec = s.execute({'operation': 'design.generate', 'parameters': {'text': a.text}})
        print(json.dumps(rec, default=str))
        if a.export and rec['ok']:
            print(json.dumps(s.execute({'operation': 'design.export', 'parameters': {'output_dir': a.export}}), default=str))
        return 0 if rec['ok'] else 1
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            cmd = json.loads(line)
            print(json.dumps(s.execute(cmd), default=str), flush=True)
        except json.JSONDecodeError as exc:
            print(json.dumps({'ok': False, 'errors': ['Invalid JSON: ' + str(exc)]}), flush=True)
    return 0
