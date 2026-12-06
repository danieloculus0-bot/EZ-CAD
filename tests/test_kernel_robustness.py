"""Kernel robustness regressions with analytic expected values.

Each case was a defect found by probing the native kernel:
- patterned through holes silently removed nothing at some angles because
  the hole tool's above-surface lead was a separately fused cylinder;
- circular patterns could only rotate about the global origin and defaulted
  to the X axis for programmatic documents;
- revolving a profile that straddles the axis surfaced a generic OCCT error;
- no draft feature existed.
"""
import math
import unittest

import cadquery as cq

from ezcad.hole_extent import hole_solid
from ezcad.kernel import rebuild


def doc(*features):
    return dict(version=1, units='in', features=list(features))


DISK = [dict(id='s', type='sketch', kind='circle', plane='XY', x=0, y=0, r=40),
        dict(id='e', type='extrude', sketch='s', distance=10)]
PLATE = [dict(id='s', type='sketch', kind='rectangle', plane='XY', offset=0, x=0, y=0, w=80, h=40),
         dict(id='e', type='extrude', sketch='s', distance=10)]


def through(**kw):
    return dict(id='h', type='hole', plane='XY', x=25, y=0, diameter=4,
                start='surface', extent='through_all') | kw


class PatternedHoles(unittest.TestCase):
    def test_hole_tool_cuts_at_every_rotation(self):
        base = rebuild(doc(*DISK))
        cases = {'plain': ({}, math.pi * 4 * 10),
                 'counterbore': (dict(head_diameter=7, head_depth=3),
                                 math.pi * 4 * 10 + math.pi * (3.5**2 - 4) * 3),
                 'countersink': (dict(head_diameter=7, included_angle=90),
                                 math.pi * 4 * 8.5 + math.pi * 1.5 / 3 * (3.5**2 + 3.5 * 2 + 4))}
        for kind, (extra, expected) in cases.items():
            _, tool = hole_solid(through(hole_kind=kind, **extra), base)
            for angle in range(0, 360, 5):
                with self.subTest(kind=kind, angle=angle):
                    copy = tool.rotate((0, 0, 0), (0, 0, 1), angle)
                    removed = base.Volume() - base.cut(copy).Volume()
                    self.assertAlmostEqual(removed, expected, places=3)

    def test_six_hole_bolt_circle_on_round_plate(self):
        shape = rebuild(doc(*DISK, through(),
                            dict(id='p', type='circular_pattern', source='h', count=6, angle=360)))
        self.assertTrue(shape.isValid())
        self.assertAlmostEqual(shape.Volume(), math.pi * 1600 * 10 - 6 * math.pi * 4 * 10, places=3)
        for k in range(6):
            a = math.radians(60 * k)
            self.assertFalse(shape.isInside(cq.Vector(25 * math.cos(a), 25 * math.sin(a), 5)))

    def test_off_origin_pattern_center(self):
        pattern = dict(id='p', type='circular_pattern', source='h', count=4, angle=360,
                       axis='Z', center=[15, 0, 0])
        shape = rebuild(doc(*PLATE, through(), pattern))
        self.assertAlmostEqual(shape.Volume(), 80 * 40 * 10 - 4 * math.pi * 4 * 10, places=3)
        for x, y in ((25, 0), (15, 10), (5, 0), (15, -10)):
            self.assertFalse(shape.isInside(cq.Vector(x, y, 5)), (x, y))
        with self.assertRaisesRegex(ValueError, 'center'):
            rebuild(doc(*PLATE, through(), dict(pattern, center=[1, 2])))

    def test_default_axis_follows_source_plane(self):
        # No axis supplied: an XY hole patterns about Z, not the legacy X.
        shape = rebuild(doc(*DISK, through(),
                            dict(id='p', type='circular_pattern', source='h', count=3, angle=360)))
        self.assertAlmostEqual(shape.Volume(), math.pi * 1600 * 10 - 3 * math.pi * 4 * 10, places=3)


class RevolveAxis(unittest.TestCase):
    def test_profile_straddling_axis_is_explained(self):
        model = doc(dict(id='s', type='sketch', kind='circle', plane='XZ', x=2, y=0, r=5),
                    dict(id='r', type='revolve', sketch='s', angle=360))
        with self.assertRaisesRegex(ValueError, 'crosses the revolve axis'):
            rebuild(model)

    def test_profile_touching_axis_is_valid(self):
        model = doc(dict(id='s', type='sketch', kind='rectangle', plane='XZ', x=5, y=0, w=10, h=4),
                    dict(id='r', type='revolve', sketch='s', angle=360))
        self.assertAlmostEqual(rebuild(model).Volume(), math.pi * 100 * 4, places=6)

    def test_rotated_slot_extent(self):
        # 30 mm slot, 6 mm wide, vertical: x-extent is only the 3 mm half width.
        slot = dict(id='s', type='sketch', kind='slot', plane='XZ', x=4, y=0, w=30, h=6, rotation=90)
        shape = rebuild(doc(slot, dict(id='r', type='revolve', sketch='s', angle=360)))
        self.assertTrue(shape.isValid())
        with self.assertRaisesRegex(ValueError, 'crosses the revolve axis'):
            rebuild(doc(dict(slot, rotation=0), dict(id='r', type='revolve', sketch='s', angle=360)))


class Draft(unittest.TestCase):
    def prismatoid(self, angle):
        d = 10 * math.tan(math.radians(angle))
        return 10 / 6 * (80 * 40 + 4 * (80 - d) * (40 - d) + (80 - 2 * d) * (40 - 2 * d)), 80 - 2 * d

    def test_positive_draft_tapers_inward_with_exact_volume(self):
        for angle in (1, 3, 10, -3):
            with self.subTest(angle=angle):
                shape = rebuild(doc(*PLATE, dict(id='d', type='draft', angle=angle)))
                volume, top_length = self.prismatoid(angle)
                self.assertTrue(shape.isValid())
                self.assertAlmostEqual(shape.Volume(), volume, places=4)
                top = next(f for f in shape.Faces() if f.geomType() == 'PLANE' and f.normalAt().z > .99)
                self.assertAlmostEqual(top.BoundingBox().xlen, top_length, places=6)
                bottom = next(f for f in shape.Faces() if f.geomType() == 'PLANE' and f.normalAt().z < -.99)
                self.assertAlmostEqual(bottom.BoundingBox().xlen, 80, places=6)

    def test_neutral_plane_offset_keeps_that_section(self):
        shape = rebuild(doc(*PLATE, dict(id='d', type='draft', angle=5, neutral_offset=10)))
        top = next(f for f in shape.Faces() if f.geomType() == 'PLANE' and f.normalAt().z > .99)
        self.assertAlmostEqual(top.BoundingBox().xlen, 80, places=6)
        self.assertGreater(shape.Volume(), 80 * 40 * 10)

    def test_drafts_cylindrical_bore(self):
        shape = rebuild(doc(*PLATE, through(x=0), dict(id='d', type='draft', angle=2)))
        self.assertTrue(shape.isValid())
        self.assertFalse(any(f.geomType() == 'CYLINDER' for f in shape.Faces()))
        # Mold-consistent: material shrinks along the pull, so the bore opens.
        cone = next(f for f in shape.Faces() if f.geomType() == 'CONE')
        rims = sorted((e.Center().z, e.radius()) for e in cone.Edges() if e.geomType() == 'CIRCLE')
        self.assertAlmostEqual(rims[0][1], 2, places=6)
        self.assertAlmostEqual(rims[-1][1], 2 + 10 * math.tan(math.radians(2)), places=6)

    def test_invalid_draft_angles(self):
        for angle in (0, 45, -60):
            with self.subTest(angle=angle), self.assertRaisesRegex(ValueError, 'Draft angle'):
                rebuild(doc(*PLATE, dict(id='d', type='draft', angle=angle)))
        with self.assertRaisesRegex(ValueError, 'requires a solid'):
            rebuild(doc(dict(id='d', type='draft', angle=3)))


if __name__ == '__main__':
    unittest.main()


class PolygonPersistentNaming(unittest.TestCase):
    POINTS = [[0, 0], [60, 0], [60, 20], [30, 40], [0, 20]]

    def model(self, *extra):
        return doc(dict(id='s', type='sketch', kind='polygon', plane='XY', points=[list(p) for p in self.POINTS]),
                   dict(id='e', type='extrude', sketch='s', distance=10), *extra)

    def refs(self, model):
        from ezcad.kernel import preview
        data = preview(model)
        return data['edge_refs'], [f['ref'] for f in data['face_meshes']]

    def pick(self, refs, role):
        return next(r for r in refs if (r.get('topology') or {}).get('role') == role)

    def test_every_boundary_is_named_by_sketch_index(self):
        edges, faces = self.refs(self.model())
        roles = sorted(tuple(r['topology']['role']) for r in edges)
        self.assertEqual(roles, sorted([(k, i) for i in range(5) for k in ('bottom', 'top', 'vertical')]))
        self.assertEqual(sorted(tuple(r['topology']['role']) for r in faces),
                         sorted([('side', i) for i in range(5)] + [('cap', 'min'), ('cap', 'max')]))

    def test_apex_fillet_follows_dimension_edits(self):
        import copy
        import json
        edges, _ = self.refs(self.model())
        model = json.loads(json.dumps(self.model(dict(id='f', type='fillet', size=3,
                                                      edge_refs=[self.pick(edges, ['vertical', 3])]))))
        base = rebuild(self.model()).Volume()
        # A 3 mm fillet on the apex edge removes r^2 (cot(t/2) - (pi - t)/2) * h
        # where t is the interior angle at the apex.
        def removed(apex):
            a, b, c = (self.POINTS[2], apex, self.POINTS[4])
            u = (a[0] - b[0], a[1] - b[1]); v = (c[0] - b[0], c[1] - b[1])
            t = math.acos((u[0] * v[0] + u[1] * v[1]) / math.hypot(*u) / math.hypot(*v))
            return 9 * (1 / math.tan(t / 2) - (math.pi - t) / 2) * 10
        self.assertAlmostEqual(base - rebuild(model).Volume(), removed([30, 40]), places=4)
        moved = copy.deepcopy(model)
        moved['features'][0]['points'][3] = [30, 60]
        shape = rebuild(moved)
        self.assertTrue(shape.isValid())
        unfilleted = rebuild(dict(moved, features=moved['features'][:2])).Volume()
        self.assertAlmostEqual(unfilleted - shape.Volume(), removed([30, 60]), places=4)

    def test_vertex_count_change_requires_reselection(self):
        import copy
        edges, _ = self.refs(self.model())
        model = self.model(dict(id='f', type='fillet', size=3, edge_refs=[self.pick(edges, ['vertical', 3])]))
        model['features'][0]['points'].insert(1, [30, -5])
        with self.assertRaisesRegex(ValueError, 'reselect'):
            rebuild(model)

    def test_cap_edge_chamfer_survives_through_hole_edits(self):
        import copy
        hole = dict(id='h', type='hole', plane='XY', x=30, y=15, diameter=6, start='surface', extent='through_all')
        edges, _ = self.refs(self.model(hole))
        model = self.model(hole, dict(id='c', type='chamfer', size=1, edge_refs=[self.pick(edges, ['top', 0])]))
        # prism area 1800 mm^2; 1 mm x 1 mm chamfer is 0.5 mm^2 along 60 mm
        expected = 60 * 20 * 10 + .5 * 60 * 20 * 10 - math.pi * 9 * 10 - .5 * 60
        self.assertAlmostEqual(rebuild(model).Volume(), expected, places=4)
        moved = copy.deepcopy(model)
        moved['features'][2]['x'] = 20
        self.assertAlmostEqual(rebuild(moved).Volume(), expected, places=4)
        wider = copy.deepcopy(model)
        wider['features'][0]['points'][1] = [90, 0]
        wider['features'][0]['points'][2] = [90, 20]
        area = .5 * abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in
                            zip(wider['features'][0]['points'], wider['features'][0]['points'][1:] + wider['features'][0]['points'][:1])))
        self.assertAlmostEqual(rebuild(wider).Volume(), area * 10 - math.pi * 9 * 10 - .5 * 90, places=4)


class StaleHoleProvenance(unittest.TestCase):
    def test_preview_resolves_surface_holes_without_stored_offset(self):
        from ezcad.kernel import preview
        hole = dict(id='h', type='hole', plane='XY', x=0, y=0, diameter=6, start='surface', extent='through_all')
        data = preview(doc(*PLATE, hole))
        self.assertEqual(sum((r.get('topology') or {}).get('scheme') == 'through-cut-ring-v1' for r in data['edge_refs']), 2)

    def test_rim_chamfer_follows_thickness_with_stale_ui_offset(self):
        import copy
        from ezcad.kernel import preview
        # The desktop stores the entry offset it saw at creation time.
        hole = dict(id='h', type='hole', plane='XY', x=0, y=0, diameter=6, offset=10, depth=10,
                    start='surface', extent='through_all')
        model = doc(*PLATE, hole)
        rim = next(r for r in preview(model)['edge_refs']
                   if (r.get('topology') or {}).get('scheme') == 'through-cut-ring-v1'
                   and r['topology']['ring']['role'][-1] == 'max')
        model['features'].append(dict(id='c', type='chamfer', size=1, edge_refs=[rim]))
        thick = copy.deepcopy(model)
        thick['features'][1]['distance'] = 20
        cone = math.pi / 3 * ((3 + 1)**2 + (3 + 1) * 3 + 9) - math.pi * 9
        shape = rebuild(thick)
        self.assertAlmostEqual(shape.Volume(), 80 * 40 * 20 - math.pi * 9 * 20 - cone, places=4)
        self.assertFalse(shape.isInside(cq.Vector(3.5, 0, 19.8)))


class DesignerMessages(unittest.TestCase):
    def test_crossing_sketch_reports_location_in_document_units(self):
        model = doc(dict(id='s', type='sketch', kind='polygon', plane='XY', points=[[0, 0], [20, 20], [20, 0], [0, 20]]))
        with self.assertRaisesRegex(ValueError, r'Outer sketch loop crosses itself near \(0\.3937 in, 0\.3937 in\)'):
            rebuild(model)

    def test_empty_dimension_is_not_an_interpreter_error(self):
        import copy
        model = copy.deepcopy(doc(*PLATE))
        model['features'][1]['distance'] = None
        with self.assertRaises(ValueError) as caught:
            rebuild(model)
        self.assertIn('empty or not a number', str(caught.exception))
        self.assertNotIn('float()', str(caught.exception))


class BooleanFallback(unittest.TestCase):
    def test_boss_with_axis_in_bottom_face_plane_joins(self):
        # Captured from the GUI: a boss sketched on a shell wall, centred on
        # the wall's bottom edge. CadQuery's fuse returned a null shape.
        import json
        from pathlib import Path
        model = json.loads((Path(__file__).parent / 'fixtures' / 'boss_on_wall_edge.json').read_text())
        shape = rebuild(model)
        base = rebuild(dict(model, features=model['features'][:3]))
        self.assertTrue(shape.isValid())
        self.assertEqual(len(shape.Solids()), 1)
        self.assertAlmostEqual(shape.Volume() - base.Volume(), math.pi * 3.81**2 * 19.05, places=3)

    def test_fallback_rejects_out_of_bounds_results(self):
        from ezcad.modeling import _boolean
        a = cq.Solid.makeBox(10, 10, 10)
        b = cq.Solid.makeBox(10, 10, 10, cq.Vector(5, 0, 0))
        self.assertAlmostEqual(_boolean('join', a, b).Volume(), 1500, places=6)
        self.assertAlmostEqual(_boolean('cut', a, b).Volume(), 500, places=6)


class ShellAndStageNaming(unittest.TestCase):
    BOX = [dict(id='s', type='sketch', kind='rectangle', plane='XY', x=0, y=0, w=101.6, h=76.2),
           dict(id='e', type='extrude', sketch='s', distance=50.8),
           dict(id='sh', type='shell', size=2.54, side='top')]

    def test_inner_floor_sketch_survives_box_and_wall_edits(self):
        import copy, json
        from ezcad.kernel import preview
        model = doc(*copy.deepcopy(self.BOX))
        faces = [r['ref'] for r in preview(model)['face_meshes']]
        roles = [(r.get('topology') or {}).get('role') for r in faces]
        self.assertEqual(sum(r is not None for r in roles), 10)  # every face but the open rim
        floor = next(r for r in faces if (r.get('topology') or {}).get('role') == ['inner', 'mid', 'mid', 'min'])
        model['features'] += [dict(id='s2', type='sketch', kind='circle', x=-38.1, y=-25.4, r=3.81, plane='XY',
                                   face_source='sh', sketch_face=floor, offset=0),
                              dict(id='b', type='extrude', sketch='s2', distance=19.05)]
        model = json.loads(json.dumps(model))
        model['features'][0]['w'] = 127; model['features'][1]['distance'] = 63.5; model['features'][2]['size'] = 3.175
        shape = rebuild(model)
        boss = math.pi * 3.81**2 * 19.05
        cavity = (127 - 6.35) * (76.2 - 6.35) * (63.5 - 3.175)
        self.assertAlmostEqual(shape.Volume(), 127 * 76.2 * 63.5 - cavity + boss, places=3)
        self.assertTrue(shape.isInside(cq.Vector(-38.1, -25.4, 3.175 + 10)))

    def test_unchanged_wall_is_named_at_its_earliest_stage(self):
        import copy, json
        from ezcad.kernel import preview
        model = doc(*copy.deepcopy(self.BOX),
                    dict(id='s2', type='sketch', kind='circle', x=-38.1, y=-25.4, r=3.81, plane='XY', offset=2.54),
                    dict(id='b', type='extrude', sketch='s2', distance=19.05),
                    dict(id='p', type='linear_pattern', source='b', axis='X', count=2, spacing=76.2))
        front = [r for r in preview(model)['face_meshes']
                 if r['ref'].get('kind') == 'PLANE' and abs(r['ref']['center'][1] + 38.1) < 1e-6]
        self.assertEqual(len(front), 1)
        self.assertEqual(front[0]['source_feature'], 'e')
        model['features'] += [dict(id='s3', type='sketch', kind='rectangle', x=0, y=0, w=25.4, h=12.7, plane='XY',
                                   face_source='e', sketch_face=front[0]['ref'], offset=0),
                              dict(id='c', type='extrude', sketch='s3', distance=-5.08, operation='cut')]
        model = json.loads(json.dumps(model))
        model['features'][0]['h'] = 88.9; model['features'][1]['distance'] = 63.5
        shape = rebuild(model)
        self.assertFalse(shape.isInside(cq.Vector(0, -44.45 + 1, 31.75)))
        self.assertTrue(shape.isInside(cq.Vector(30, -44.45 + 1, 31.75)))
