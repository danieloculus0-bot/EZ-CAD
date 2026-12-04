"""End-to-end CAD acceptance workflows against the native kernel.

Each workflow builds a model the way the application stores it (inch
document, millimetre geometry), edits it, round-trips it through the native
JSON format and verifies exported files by reopening them. Expected values
are analytic, not snapshots of previous output.
"""
import json
import math
import tempfile
import unittest
from pathlib import Path

import cadquery as cq
import ezdxf
import trimesh
from ezdxf import bbox

from ezcad.kernel import rebuild, preview, export_model
from ezcad.motion import Assembly, scan
from ezcad.parameters import resolve
from ezcad.sheetmetal import info as sheet_info

IN = 25.4


def doc(*features, **extra):
    return dict(version=1, units='in', features=list(features), **extra)


def reopen(model):
    """Simulate Save then Open of the native document."""
    return json.loads(json.dumps(model, indent=2))


def extents(shape):
    b = shape.BoundingBox()
    return b.xlen / IN, b.ylen / IN, b.zlen / IN


class AcceptanceBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def assertExtents(self, shape, expected, places=6):
        for actual, target in zip(extents(shape), expected):
            self.assertAlmostEqual(actual, target, places=places)


def bracket():
    """4 x 2 x 1/2 in plate, two 1/4 in through holes 3 in apart, filleted
    vertical corners and a small top chamfer. Thickness is driven by W/8."""
    return doc(
        dict(type='sketch', id='s1', name='Plate', kind='rectangle', plane='XY', x=0, y=0, w=4 * IN, h=2 * IN),
        dict(type='extrude', id='e1', name='Extrude', sketch='s1', distance=0.5 * IN),
        dict(type='hole', id='h1', name='Hole', x=-1.5 * IN, y=0, offset=0.5 * IN, diameter=0.25 * IN, depth=0.5 * IN),
        dict(type='linear_pattern', id='p1', name='Hole pattern', source='h1', axis='X', spacing=3 * IN, count=2),
        dict(type='fillet', id='f1', name='Corner fillet', size=0.125 * IN, edges='vertical'),
        dict(type='chamfer', id='c1', name='Top chamfer', size=0.03 * IN, edges='top'),
        # Hole placement is absolute in this beta, so the hole start plane and
        # depth are linked to the plate thickness explicitly.
        parameters={'W': {'feature': 's1', 'field': 'w', 'expression': ''},
                    'T': {'feature': 'e1', 'field': 'distance', 'expression': 'W/8'},
                    'HO': {'feature': 'h1', 'field': 'offset', 'expression': 'T'},
                    'HD': {'feature': 'h1', 'field': 'depth', 'expression': 'T'}})


class TestA_MachinedBracket(AcceptanceBase):
    def test_edit_upstream_dimension_regenerates(self):
        m = bracket()
        self.assertExtents(rebuild(m), (4, 2, 0.5))
        edited = reopen(m)
        edited['features'][0]['w'] = 5 * IN
        shape = rebuild(edited)
        # T = W/8 follows the edited width; the hole pattern stays valid.
        self.assertExtents(shape, (5, 2, 0.625))
        self.assertTrue(shape.isValid())
        self.assertEqual(len(shape.Solids()), 1)
        # Through holes: bore wall spans the new thickness less the top
        # chamfer, which also breaks the hole rims.
        bore = math.pi * 0.25 * (0.625 - 0.03) * IN ** 2
        holes = [f for f in shape.Faces() if f.geomType() == 'CYLINDER' and abs(f.Area() - bore) < 1e-6 * bore]
        self.assertEqual(len(holes), 2)

    def test_save_reopen_preserves_geometry_and_history(self):
        m = bracket()
        again = reopen(m)
        self.assertEqual(again, m)
        self.assertAlmostEqual(rebuild(again).Volume(), rebuild(m).Volume(), places=6)
        self.assertEqual(resolve(again)[1], resolve(m)[1])

    def test_step_export_reopens_with_same_solid(self):
        m = bracket()
        path = self.tmp / 'bracket.step'
        export_model(m, path, 'STEP')
        solid = cq.importers.importStep(str(path)).val()
        self.assertTrue(solid.isValid())
        self.assertAlmostEqual(solid.Volume(), rebuild(m).Volume(), delta=1e-6 * solid.Volume())
        self.assertExtents(solid, (4, 2, 0.5))

    def test_stl_export_is_closed_and_in_millimetres(self):
        m = bracket()
        path = self.tmp / 'bracket.stl'
        export_model(m, path, 'STL')
        mesh = trimesh.load(str(path), force='mesh')
        self.assertTrue(mesh.is_watertight)
        self.assertAlmostEqual(mesh.extents[0], 4 * IN, places=3)
        self.assertAlmostEqual(mesh.volume, rebuild(m).Volume(), delta=1e-3 * mesh.volume)


class TestB_ParametricFlange(AcceptanceBase):
    def flange(self, outer=3.0, bolt_circle=2.25, holes=6):
        return doc(
            dict(type='sketch', id='s', kind='polygon', plane='XZ',
                 points=[[0.5 * IN, 0], [outer * IN, 0], [outer * IN, 0.5 * IN], [0.5 * IN, 0.5 * IN]]),
            dict(type='revolve', id='r', sketch='s', angle=360),
            dict(type='hole', id='h', x=bolt_circle * IN, y=0, offset=0.5 * IN, diameter=0.375 * IN, depth=0.5 * IN),
            dict(type='circular_pattern', id='cp', source='h', axis='Z', angle=360, count=holes))

    def expected(self, outer, holes):
        return (math.pi * (outer ** 2 - 0.5 ** 2) * 0.5 - holes * math.pi * 0.1875 ** 2 * 0.5) * IN ** 3

    def test_flange_volume_is_analytic(self):
        for outer, holes in ((3.0, 6), (3.5, 8)):
            with self.subTest(outer=outer, holes=holes):
                shape = rebuild(self.flange(outer, outer - 0.75, holes))
                self.assertAlmostEqual(shape.Volume(), self.expected(outer, holes), delta=1e-6 * shape.Volume())
                self.assertExtents(shape, (2 * outer, 2 * outer, 0.5))

    def test_equation_linked_dimensions(self):
        m = self.flange()
        m['parameters'] = {'d8': {'feature': 'h', 'field': 'diameter', 'expression': ''},
                           'd9': {'feature': 'h', 'field': 'depth', 'expression': ''},
                           'd10': {'feature': 'h', 'field': 'offset', 'expression': 'd9'}}
        m['parameters']['d8']['expression'] = '3/8 in'
        _, values = resolve(m)
        self.assertAlmostEqual(values['d8']['mm'], 0.375 * IN)
        self.assertAlmostEqual(values['d10']['mm'], values['d9']['mm'])
        shape = rebuild(reopen(m))
        self.assertAlmostEqual(shape.Volume(), self.expected(3.0, 6), delta=1e-6 * shape.Volume())


class TestC_MultiBodyPart(AcceptanceBase):
    def model(self):
        return doc(
            dict(type='sketch', id='a', kind='rectangle', x=0, y=0, w=2 * IN, h=2 * IN),
            dict(type='extrude', id='ea', sketch='a', distance=0.5 * IN),
            dict(type='sketch', id='b', kind='rectangle', x=3 * IN, y=0, w=1 * IN, h=1 * IN),
            dict(type='extrude', id='eb', sketch='b', distance=0.5 * IN),
            dict(type='sketch', id='c', kind='circle', x=0, y=0, r=0.25 * IN),
            dict(type='extrude', id='ec', sketch='c', distance=0.5 * IN, operation='cut'))

    def test_separate_bodies_cut_and_suppress(self):
        m = self.model()
        shape = rebuild(m)
        self.assertEqual(len(shape.Solids()), 2)
        expected = (4 * 0.5 + 1 * 0.5 - math.pi * 0.25 ** 2 * 0.5) * IN ** 3
        self.assertAlmostEqual(shape.Volume(), expected, delta=1e-6 * expected)
        suppressed = reopen(m)
        suppressed['features'][5]['suppressed'] = True
        self.assertAlmostEqual(rebuild(suppressed).Volume(), 2.5 * IN ** 3, delta=1e-6)
        # Undo restores the earlier document exactly.
        self.assertAlmostEqual(rebuild(reopen(m)).Volume(), expected, delta=1e-6 * expected)


class TestD_MechanicalAssembly(AcceptanceBase):
    def part(self, w, h, d):
        return dict(version=1, units='in', features=[
            dict(type='sketch', id='s', kind='rectangle', x=0, y=0, w=w * IN, h=h * IN),
            dict(type='extrude', id='e', sketch='s', distance=d * IN)])

    def assembly(self, value=0):
        return doc(
            dict(type='component', id='base', name='Base', document=self.part(4, 4, 0.5)),
            dict(type='component', id='arm', name='Arm', parent='base', document=self.part(3, 0.5, 0.25),
                 tx=1.5 * IN, tz=0.5 * IN,
                 joint=dict(kind='revolute', pivot=[0, 0, 0], axis=[0, 0, 1], value=value, min=-90, max=90)))

    def test_joint_motion_and_reopen(self):
        a = Assembly(reopen(self.assembly()), rebuild)
        zero = a.pose()['arm'].Center()
        moved = a.pose({'arm': 90})['arm'].Center()
        # Rotating 90 degrees about the base origin moves +X to +Y.
        self.assertAlmostEqual(zero.x, 1.5 * IN, places=6)
        self.assertAlmostEqual(moved.x, 0, places=6)
        self.assertAlmostEqual(moved.y, 1.5 * IN, places=6)
        result = scan(a, 'arm', -90, 90, 5)
        self.assertTrue(result['passed'])
        with self.assertRaises(ValueError):
            a.pose({'arm': 120})
        stored = rebuild(reopen(self.assembly(45)))
        self.assertEqual(len(stored.Solids()), 2)


class TestE_SheetMetalBracket(AcceptanceBase):
    def model(self):
        t, r, k = 0.06, 0.06, 0.44
        return doc(
            dict(type='sheet_face', id='f', thickness=t * IN, width=4 * IN, length=3 * IN, radius=r * IN, k_factor=k),
            dict(type='sheet_flange', id='g', parent='f', length=1 * IN, angle=90, radius=r * IN)), (t, r, k)

    def test_flat_pattern_matches_bend_allowance(self):
        m, (t, r, k) = self.model()
        allowance = math.pi / 2 * (r + k * t)
        developed = 3 + 1 + allowance
        self.assertAlmostEqual(sheet_info(m)['developed_length'] / IN, developed, places=9)
        path = self.tmp / 'flat.dxf'
        export_model(m, path, 'FLAT_DXF')
        dxf = ezdxf.readfile(path)
        self.assertEqual(dxf.header.get('$INSUNITS'), 4)  # millimetres, declared
        size = bbox.extents(dxf.modelspace()).size
        self.assertAlmostEqual(size.x / IN, developed, places=6)
        self.assertAlmostEqual(size.y / IN, 4, places=6)
        folded = rebuild(m)
        self.assertTrue(folded.isValid())
        # The folded bend is an exact annular sector (mid-thickness radius).
        geometric = 3 + 1 + math.pi / 2 * (r + t / 2)
        self.assertAlmostEqual(folded.Volume(), geometric * 4 * t * IN ** 3, delta=1e-6 * folded.Volume())


class TestG_OrdinaryMistakes(AcceptanceBase):
    def block(self, *extra, units='in'):
        return dict(version=1, units=units, features=[
            dict(type='sketch', id='s', kind='rectangle', x=0, y=0, w=40, h=20),
            dict(type='extrude', id='e', sketch='s', distance=10), *extra])

    def assertRejected(self, model, *fragments):
        with self.assertRaises(ValueError) as caught:
            rebuild(model)
        message = str(caught.exception)
        for fragment in fragments:
            self.assertIn(fragment, message)
        self.assertNotIn('BRep_API', message)
        return message

    def test_impossible_fillet_and_chamfer_explain_the_fix(self):
        self.assertRejected(self.block(dict(type='fillet', id='f', size=50.8)), 'Fillet radius 2 in', 'reduce the radius')
        self.assertRejected(self.block(dict(type='chamfer', id='c', size=25.4), units='mm'), 'Chamfer distance 25.4 mm')

    def test_shell_too_thick_is_rejected_not_silently_ignored(self):
        for size in (10.5, 12, 25):
            with self.subTest(size=size):
                self.assertRejected(self.block(dict(type='shell', id='h', size=size, side='top'), units='mm'),
                                    'Shell thickness', 'too large')
        ok = rebuild(self.block(dict(type='shell', id='h', size=1, side='top')))
        self.assertAlmostEqual(ok.Volume(), 8000 - 38 * 18 * 9)

    def test_invalid_profile_missing_reference_and_cycles(self):
        self.assertRejected(doc(
            dict(type='sketch', id='s', kind='polygon', points=[[0, 0], [10, 10], [10, 0], [0, 10]]),
            dict(type='extrude', id='e', sketch='s', distance=5)), 'Self-intersection')
        self.assertRejected(doc(dict(type='extrude', id='e', sketch='gone', distance=5)), 'restore or reselect')
        cyclic = self.block()
        cyclic['parameters'] = {'a': {'feature': 's', 'field': 'w', 'expression': 'b'},
                                'b': {'feature': 's', 'field': 'h', 'expression': 'a'}}
        self.assertRejected(cyclic, 'Circular dimension reference')

    def test_failed_preview_leaves_previous_model_usable(self):
        good = self.block()
        before = preview(good)['properties']['volume']
        with self.assertRaises(ValueError):
            preview(self.block(dict(type='fillet', id='f', size=500)))
        self.assertAlmostEqual(preview(good)['properties']['volume'], before)


if __name__ == '__main__':
    unittest.main()
