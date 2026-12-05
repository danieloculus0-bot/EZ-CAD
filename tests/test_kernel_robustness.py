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
