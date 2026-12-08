"""EZ-CAD capability manifest (axiom-capability/1).

Describes the existing headless contract in ``ezcad.agent`` so people, BEAN
and other agents can operate EZ-CAD through the same validated kernel the
desktop uses. tests/test_capabilities.py proves every declared operation is
dispatched by ``agent.execute`` and that the code declares nothing extra.
See docs/CAPABILITY-CONTRACT.md.
"""
try:
    from importlib.metadata import version as _dist_version
    _VERSION = _dist_version('ez-cad')
except Exception:  # running from a source tree without installation
    _VERSION = 'source'

BASE_RECEIPT = ['version', 'operation', 'document_sha256', 'properties']
MODEL = 'native EZ-CAD document (EZpt/EZasm JSON)'


def _op(id, summary, category, effect, inputs=None, receipt=(), status='experimental', human=None, requires=None):
    row = {'id': id, 'summary': summary, 'category': category, 'effect': effect,
           'inputs': {'model': MODEL, **(inputs or {})}, 'receipt': list(receipt), 'status': status}
    if human:
        row['human_equivalent'] = human
    if requires:
        row['requires'] = requires
    return row


_R = BASE_RECEIPT
OPERATIONS = [
    # Inspection and verification: read only, qualified by unit and GUI benchmarks.
    _op('inspect', 'Rebuild the document with the exact B-rep kernel and report measurements.', 'inspection', 'read',
        receipt=_R, status='qualified', human='Geometry panel (volume, area, bounds, solids)'),
    _op('verify', 'Rebuild and check measured properties against expected values with tolerances.', 'inspection', 'read',
        {'expect': '{volume_mm3|area_mm2|solid_count|bounds_mm: {value, tolerance}}'},
        _R + ['checks', 'passed'], 'qualified'),
    _op('sheet_inspect', 'Report the developed sheet metal blank, bend table and optional checks.', 'sheet_metal', 'read',
        {'expect': '{developed_length|bounds|area|thickness|width: {value, tolerance}} (optional)'},
        _R + ['sheet', 'checks', 'passed'], 'qualified', 'Flat Pattern panel', 'native sheet metal Face document'),
    _op('interference', 'Check every component pair of an assembly for overlapping volume.', 'assembly', 'read',
        {'volume_tolerance_mm3': 'number (optional)'}, _R + ['interferences', 'checked_pairs', 'passed'], 'qualified',
        requires='2 to 30 active components'),
    _op('export', 'Rebuild and write the model to a file in an explicit output directory.', 'interchange', 'artifact',
        {'format': 'STEP | STL | SHEET_SVG | FLAT_DXF', 'output_dir': 'caller-chosen directory (transport argument)'},
        _R + ['artifact'], 'qualified', 'Drawings & Export > Export'),
    # Mechanism and motion analysis: read only.
    _op('motion_scan', 'Drive one joint through a range and report sampled collisions.', 'motion', 'read',
        {'driver': 'component id', 'start': 'joint units', 'end': 'joint units', 'samples': 'integer',
         'volume_tolerance_mm3': 'number (optional)'}, _R, human='Drive Joint'),
    _op('closed_loop_scan', 'Scan a closed kinematic loop through its driven range.', 'motion', 'read',
        {'parameters': 'object'}, _R),
    _op('timed_trajectory', 'Evaluate a timed joint trajectory.', 'motion', 'read', {'parameters': 'object'}, _R),
    _op('trajectory_plan', 'Plan a joint trajectory between poses.', 'motion', 'read', {'parameters': 'object'}, _R),
    _op('cartesian_path', 'Follow a Cartesian path with the assembly mechanism.', 'motion', 'read', {'parameters': 'object'}, _R),
    _op('inverse_kinematics', 'Solve joint values for a target pose.', 'motion', 'read', {'parameters': 'object'}, _R),
    _op('motion_sequence', 'Evaluate a sequence of joint moves.', 'motion', 'read', {'parameters': 'object'}, _R),
    _op('swept_envelope', 'Compute the volume swept by moving components.', 'motion', 'read', {'parameters': 'object'}, _R),
    _op('mate_motion_info', 'Report the remaining motion of a mated component.', 'assembly', 'read', {'parameters': 'object'},
        ['version', 'operation']),
    _op('mate_faces', 'List mateable component faces.', 'assembly', 'read', {'parameters': 'object'}, ['version', 'operation']),
    _op('mate_suggest', 'Suggest constraints for two picked faces.', 'assembly', 'read', {'parameters': 'object'}, ['version', 'operation']),
    _op('mate_solve', 'Solve proposed mates and report placement and remaining freedom.', 'assembly', 'read',
        {'parameters': 'object'}, ['version', 'operation'], human='Constrain'),
    _op('mate_pick_geometry', 'Tessellated component faces with part-local persistent references.', 'assembly', 'read',
        receipt=['version', 'operation', 'face_meshes', 'triangle_count']),
    _op('loop_drive_info', 'Report drivable joints of a closed loop.', 'assembly', 'read', {'parameters': 'object'}, ['version', 'operation']),
    _op('hardware_catalog', 'List the installed standard hardware catalog.', 'hardware', 'read', receipt=['version', 'operation']),
    _op('hardware_stack_plan', 'Plan a fastener stack through aligned holes.', 'hardware', 'read', {'parameters': 'object'}, ['version', 'operation']),
    _op('bolt_stack_plan', 'Plan a bolt stack through aligned holes.', 'hardware', 'read', {'parameters': 'object'}, ['version', 'operation']),
    _op('radial_support_plan', 'Plan radial supports.', 'design', 'read', {'parameters': 'object'}, ['version', 'operation']),
    _op('fourbar', 'Analyze a four-bar linkage (Grashof class, coupler range).', 'design', 'read', {'parameters': 'object'}, ['version', 'operation']),
    _op('gear_dimensions', 'Compute standard spur gear dimensions.', 'design', 'read', {'gear': 'object'}, ['version', 'operation'],
        human='Gear Generator'),
    _op('gear_pair', 'Compute center distance and ratio for a meshing gear pair.', 'design', 'read',
        {'gear': 'object', 'mate': 'object'}, ['version', 'operation']),
    _op('spatial_status', 'Report spatial capture availability.', 'spatial', 'read', receipt=['version', 'operation']),
    _op('spatial_inspect', 'Read an owner-staged spatial capture.', 'spatial', 'read', {'parameters': '{capture_id}'}, ['version', 'operation']),
    # Document-producing operations: return a new document; caller decides whether to keep it.
    _op('mate_save', 'Save solved mates into the assembly.', 'assembly', 'document', {'parameters': 'object'}, ['version', 'operation', 'model']),
    _op('mate_remove', 'Remove saved mates.', 'assembly', 'document', {'parameters': 'object'}, ['version', 'operation', 'model']),
    _op('mate_refresh', 'Re-solve saved mates after part edits.', 'assembly', 'document', receipt=['version', 'operation', 'model']),
    _op('mate_motion_move', 'Move a mated component within its remaining freedom.', 'assembly', 'document', {'parameters': 'object'},
        ['version', 'operation']),
    _op('loop_save', 'Save a closed-loop constraint graph.', 'assembly', 'document', {'parameters': 'object'}, ['version', 'operation', 'model']),
    _op('loop_remove', 'Remove a closed-loop constraint graph.', 'assembly', 'document', {'parameters': 'object'}, ['version', 'operation', 'model']),
    _op('loop_refresh', 'Re-solve a closed loop after edits.', 'assembly', 'document', receipt=['version', 'operation', 'model']),
    _op('loop_drive', 'Drive a closed loop to a new position.', 'assembly', 'document', {'parameters': 'object'}, ['version', 'operation']),
    _op('hardware_stack_place', 'Insert planned fasteners as components.', 'hardware', 'document', {'parameters': 'object'},
        ['version', 'operation', 'model'], human='Place Hardware'),
    _op('hardware_refresh', 'Re-seat placed hardware after part edits.', 'hardware', 'document', receipt=['version', 'operation', 'model']),
    _op('hardware_mate_detach', 'Detach hardware from its seating mates.', 'hardware', 'document', {'parameters': 'object'},
        ['version', 'operation', 'model']),
    _op('bolt_stack_place', 'Insert a planned bolt stack.', 'hardware', 'document', {'parameters': 'object'}, ['version', 'operation', 'model']),
    _op('bolt_pattern_place', 'Insert bolts at every hole of a pattern.', 'hardware', 'document', {'parameters': 'object'},
        ['version', 'operation', 'model']),
    _op('radial_support_place', 'Insert planned radial supports.', 'design', 'document', {'parameters': 'object'}, ['version', 'operation', 'model']),
    _op('gear_pair_place', 'Insert a meshing gear pair into an assembly.', 'design', 'document',
        {'gear': 'object', 'mate': 'object', 'parameters': 'object'}, ['version', 'operation', 'model']),
]


def manifest():
    return {
        'contract': 'axiom-capability/1',
        'program': {'id': 'ez-cad', 'name': 'EZ-CAD', 'version': _VERSION},
        'transports': [
            {'kind': 'python', 'call': 'ezcad.agent.execute(request, output_dir=None)'},
            {'kind': 'cli', 'command': 'python -m ezcad.agent [--output-dir DIR]', 'stdin': 'request JSON',
             'stdout': 'receipt JSON with ok; exit 0 ok, 1 error, 2 checks failed'},
            {'kind': 'cli', 'command': 'python -m ezcad.agent --capabilities', 'stdout': 'this manifest'},
            {'kind': 'http', 'method': 'GET', 'path': '/api/capabilities', 'note': 'manifest only; loopback desktop server'},
        ],
        'request_envelope': {'version': 1, 'operation': '<operation id>', 'model': MODEL},
        'units': {'length': 'mm', 'area': 'mm2', 'volume': 'mm3', 'angle': 'deg unless stated',
                  'note': 'Documents store millimetres; display units are a document setting.'},
        'effects': {'read': 'changes nothing', 'document': 'returns a new document; keep or discard',
                    'artifact': 'writes a file only into the caller-chosen output directory'},
        'operations': OPERATIONS,
    }
