"""Qualification: formed STEP -> recognised sheet -> flat pattern -> DXF (issue #81).

The formed parts come from independent B-rep construction (tests/
sheet_step_fixtures.py) or from EZ-CAD's native forward sheet-metal feature,
exported to STEP and re-imported as anonymous geometry: no feature history
reaches the unfolder.  Expected values are independent arithmetic.
"""
import base64
import copy
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import ezdxf

sys.path.insert(0, str(Path(__file__).parent))
import sheet_step_fixtures as F  # noqa: E402
from ezcad import sheet_unfold as U  # noqa: E402

TOL = 1e-6


def run(shape, unit='mm', **settings):
    return U.run(F.step_bytes(shape, unit), settings)


class FormedStepDevelopment(unittest.TestCase):
    def test_single_90_bracket_mm(self):
        r = run(F.bracket(L1=40, L2=30, R=3, t=2, W=50), k_factor=0.5)
        self.assertEqual(r['units'], 'mm')
        self.assertAlmostEqual(r['thickness'], 2, places=6)
        self.assertEqual(len(r['bends']), 1)
        b = r['bends'][0]
        self.assertEqual(b['direction'], 'UP')
        self.assertAlmostEqual(b['angle_deg'], 90, places=6)
        self.assertAlmostEqual(b['inside_radius'], 3, places=6)
        self.assertAlmostEqual(b['allowance'], math.pi / 2 * (3 + 0.5 * 2), places=9)
        # bend deduction: 2*OSSB - BA
        self.assertAlmostEqual(b['bend_deduction'], 2 * (3 + 2) - math.pi / 2 * 4, places=9)
        self.assertAlmostEqual(r['blank']['width'], 40 + 30 + F.ba(90, 3, 2, .5), places=6)
        self.assertAlmostEqual(r['blank']['height'], 50, places=6)
        self.assertAlmostEqual(r['blank']['area'], 50 * (70 + F.ba(90, 3, 2, .5)), places=4)
        # bend centre line sits at L1 + BA/2 from the stationary wall's free edge
        xs = sorted(p[0] for p in b['centerline'])
        span = (r['blank']['bounds'][0], r['blank']['bounds'][2])
        self.assertTrue(any(abs(abs(xs[0] - s) - (40 + b['allowance'] / 2)) < TOL for s in span))
        self.assertAlmostEqual(b['length'], 50, places=6)

    def test_issue_reference_inch_enclosure_bend(self):
        """Issue #81 case A arithmetic: t=.0747, R=.125, K=.50 -> BA≈.25502 in."""
        s = F.bracket(L1=2 * 25.4, L2=1.5 * 25.4, R=.125 * 25.4, t=.0747 * 25.4, W=2 * 25.4)
        r = run(s, unit='in', k_factor=.5)
        self.assertEqual(r['units'], 'in')
        self.assertEqual(r['source_units'], 'in')
        self.assertAlmostEqual(r['thickness'], .0747, places=9)
        self.assertAlmostEqual(r['bends'][0]['allowance'], math.pi / 2 * (.125 + .5 * .0747), places=9)
        self.assertAlmostEqual(r['bends'][0]['allowance'], .25502, places=5)
        self.assertAlmostEqual(r['blank']['width'], 3.5 + math.pi / 2 * (.125 + .5 * .0747), places=8)
        # same part, mm STEP, requested inch output -> identical numbers
        r2 = run(s, unit='mm', k_factor=.5, output_units='in')
        self.assertEqual(r2['source_units'], 'mm')
        self.assertAlmostEqual(r2['blank']['width'], r['blank']['width'], places=9)

    def test_u_channel_separate_radii(self):
        r = run(F.u_channel(L=(25, 40, 25), R=(2, 5), t=1.5, W=60), k_factor=.44)
        radii = sorted(b['inside_radius'] for b in r['bends'])
        self.assertAlmostEqual(radii[0], 2, places=6)
        self.assertAlmostEqual(radii[1], 5, places=6)
        self.assertEqual(len({b['direction'] for b in r['bends']}), 1)   # both bends same way
        self.assertAlmostEqual(r['blank']['width'], 90 + F.ba(90, 2, 1.5, .44) + F.ba(90, 5, 1.5, .44), places=6)

    def test_z_bend_up_and_down(self):
        r = run(F.z_bend(), k_factor=.5)
        self.assertEqual(sorted(b['direction'] for b in r['bends']), ['DOWN', 'UP'])
        self.assertAlmostEqual(r['blank']['width'], 80 + F.ba(90, 3, 2, .5) + F.ba(90, 4, 2, .5), places=6)

    def test_k_factor_variation_changes_blank_exactly(self):
        raw = F.step_bytes(F.u_channel())
        widths = {k: U.run(raw, {'k_factor': k})['blank']['width'] for k in (0.3, 0.4, 0.5)}
        # d(width)/dK = t * sum(theta) = 1.5 * pi
        self.assertAlmostEqual(widths[0.5] - widths[0.3], 0.2 * 1.5 * math.pi, places=9)
        self.assertAlmostEqual(widths[0.4] - widths[0.3], 0.1 * 1.5 * math.pi, places=9)

    def test_hem_180(self):
        r = run(F.hem(L1=40, L2=15, R=1, t=1), k_factor=.5)
        self.assertAlmostEqual(r['bends'][0]['angle_deg'], 180, places=6)
        self.assertIsNone(r['bends'][0]['bend_deduction'])
        self.assertAlmostEqual(r['blank']['width'], 55 + F.ba(180, 1, 1, .5), places=6)

    def test_holes_slots_and_window_across_bend_preserved(self):
        r = run(F.bracket_with_cutouts(), k_factor=.5)
        BA = F.ba(90, 3, 2, .5)
        self.assertEqual(r['blank']['cutouts'], 4)
        circles = [e for e in r['entities'] if e['type'] == 'circle']
        self.assertEqual(sorted(round(c['radius'], 9) for c in circles), [2.5, 3.0])
        # hole in the stationary wall keeps its exact position relative to the
        # blank edge; hole in the flange is shifted by L1 + BA along the strip
        x0 = r['blank']['bounds'][0]
        cx = sorted(c['center'][0] - x0 for c in circles)
        self.assertTrue(any(abs(v - 15) < TOL or abs(v - (r['blank']['width'] - 15)) < TOL for v in cx))
        self.assertTrue(any(abs(v - (40 + BA + 20)) < TOL or abs(v - (r['blank']['width'] - 40 - BA - 20)) < TOL for v in cx))
        slot = (12 - 5) * 5 + math.pi * 2.5 ** 2
        window = (10 + BA + 13) * 10
        expected = 50 * (70 + BA) - math.pi * 9 - math.pi * 6.25 - slot - window
        self.assertAlmostEqual(r['blank']['area'], expected, places=4)
        # the window interrupts the bend: ONE bend (one allowance) with two
        # centre-line segments totalling 40 of the 50 width
        self.assertEqual(len(r['bends']), 1)
        segs = r['bends'][0]['segments']
        self.assertEqual(len(segs), 2)
        self.assertAlmostEqual(sum(math.dist(*sg) for sg in segs), 40, places=6)
        # a per-bend K override applies to the whole bend line, not one segment
        ov = run(F.bracket_with_cutouts(), k_factor=.5, overrides={'0': {'k_factor': .33}})
        self.assertAlmostEqual(ov['blank']['width'], 70 + F.ba(90, 3, 2, .33), places=6)

    def test_multi_axis_enclosure_with_corner_reliefs(self):
        W, D, H, R, t, g = 100, 70, 25, 2, 1.5, 3
        r = run(F.enclosure(W, D, H, R, t, g), k_factor=.5)
        BA = F.ba(90, R, t, .5)
        self.assertEqual(len(r['bends']), 4)
        axes = {tuple(round(abs(a), 6) for a in b['axis']) for b in r['bends']}
        self.assertEqual(len(axes), 2)                       # two bend axes
        self.assertAlmostEqual(r['blank']['width'], W + 2 * (BA + H), places=6)
        self.assertAlmostEqual(r['blank']['height'], D + 2 * (BA + H), places=6)
        area = W * D + 2 * (D - 2 * g) * (BA + H) + 2 * (W - 2 * g) * (BA + H)
        self.assertAlmostEqual(r['blank']['area'], area, places=4)
        for b in r['bends']:
            self.assertAlmostEqual(b['allowance'], BA, places=9)

    def test_fixed_face_choice_does_not_change_blank(self):
        raw = F.step_bytes(F.u_channel())
        base = U.run(raw, {})
        pre = U.recognize_only(raw, {})
        for f in pre['planar_faces']:
            r = U.run(raw, {'fixed_face': f})
            self.assertAlmostEqual(r['blank']['area'], base['blank']['area'], places=6)
            self.assertAlmostEqual(max(r['blank']['width'], r['blank']['height']),
                                   max(base['blank']['width'], base['blank']['height']), places=6)

    def test_per_bend_override_and_bend_table(self):
        raw = F.step_bytes(F.u_channel(L=(25, 40, 25), R=(2, 5), t=1.5))
        base = U.run(raw, {'k_factor': .5})
        b5 = next(b for b in base['bends'] if abs(b['inside_radius'] - 5) < 1e-6)
        ov = U.run(raw, {'k_factor': .5, 'overrides': {str(b5['id']): {'allowance': 10.0}}})
        self.assertAlmostEqual(ov['blank']['width'] - base['blank']['width'], 10.0 - b5['allowance'], places=9)
        self.assertEqual(next(b for b in ov['bends'] if b['id'] == b5['id'])['allowance_source'], 'override')
        # K-by-(R/t) table: R/t=1.333 -> .40 ; R/t=3.333 -> .45 (linear between)
        table = [{'r_over_t': 1, 'k_factor': .38}, {'r_over_t': 2, 'k_factor': .42}, {'r_over_t': 4, 'k_factor': .46}]
        tb = U.run(raw, {'k_factor': .5, 'bend_table': table})
        k2 = .38 + (.42 - .38) * (2 / 1.5 - 1)
        k5 = .42 + (.46 - .42) * (5 / 1.5 - 2) / 2
        self.assertAlmostEqual(tb['blank']['width'], 90 + F.ba(90, 2, 1.5, k2) + F.ba(90, 5, 1.5, k5), places=9)
        # exact allowance row wins
        exact = U.run(raw, {'bend_table': [{'radius': 2, 'thickness': 1.5, 'angle': 90, 'allowance': 4.0}]})
        self.assertEqual(sorted(b['allowance_source'] for b in exact['bends']), ['global', 'table'])

    def test_arbitrary_orientation_and_angles(self):
        import cadquery as cq
        s = F.profile_solid([('line', 30), ('bend', 120, 2.5), ('line', 20), ('bend', -45, 1.2), ('line', 18)], 1.2, 35)
        s = s.rotate(cq.Vector(0, 0, 0), cq.Vector(1, 2, 3), 37).translate(cq.Vector(11, -7, 5))
        r = run(s, k_factor=.42)
        self.assertEqual(sorted((b['direction'], round(b['angle_deg'], 6)) for b in r['bends']), [('DOWN', 45.0), ('UP', 120.0)])
        self.assertAlmostEqual(r['blank']['width'], 68 + F.ba(120, 2.5, 1.2, .42) + F.ba(45, 1.2, 1.2, .42), places=6)

    def test_tangent_s_curve_without_flat_between_bends(self):
        s = F.profile_solid([('line', 25), ('bend', 90, 2.0), ('bend', -90, 3.0), ('line', 20)], 1.5, 40)
        r = run(s, k_factor=.45)
        self.assertEqual(sorted(b['direction'] for b in r['bends']), ['DOWN', 'UP'])
        self.assertAlmostEqual(r['blank']['width'], 45 + F.ba(90, 2, 1.5, .45) + F.ba(90, 3, 1.5, .45), places=6)
        # opposite-hand reverse curve and a curve ending the part
        r = run(F.profile_solid([('bend', -60, 4.0), ('bend', 60, 4.0), ('line', 10)], 1.0, 20), k_factor=.5)
        self.assertAlmostEqual(r['blank']['width'], 10 + 2 * F.ba(60, 4, 1, .5), places=6)

    def test_rolled_270_curl(self):
        r = run(F.profile_solid([('line', 40), ('bend', 270, 2.0)], 1.0, 30), k_factor=.5)
        self.assertAlmostEqual(r['bends'][0]['angle_deg'], 270, places=6)
        self.assertAlmostEqual(r['blank']['width'], 40 + F.ba(270, 2, 1, .5), places=6)

    def test_conical_bend_exact_development(self):
        for k in (.3, .5):
            r = run(F.cone_bend(alpha_deg=30, sweep_deg=100, rho0=20, rho1=60, L=25, t=1.5), k_factor=k)
            area, beta = F.cone_flat_area(30, 100, 20, 60, 25, 1.5, k)
            self.assertEqual(len(r['bends']), 1)
            b = r['bends'][0]
            self.assertEqual((b['type'], b['direction']), ('cone', 'UP'))
            self.assertAlmostEqual(b['flat_angle_deg'], beta, places=7)
            self.assertAlmostEqual(b['cone_half_angle_deg'], 30, places=7)
            self.assertAlmostEqual(r['blank']['area'], area, places=5)
            # wall edges (lines of length rho1-rho0 along rulings) diverge by beta in the flat
            walls = [e for e in r['entities'] if e['type'] == 'line' and abs(math.dist(*e['points']) - 40) < 1e-6]
            dirs = [math.atan2(e['points'][1][1] - e['points'][0][1], e['points'][1][0] - e['points'][0][0]) for e in walls]
            angles = {round(math.degrees(abs((x - y + math.pi / 2) % math.pi - math.pi / 2)), 6) for x in dirs for y in dirs}
            self.assertIn(round(beta, 6), angles)
        # developing from the convex side gives a DOWN bend and the same blank
        raw = F.step_bytes(F.cone_bend())
        solid = U.load_step(raw)
        faces, _ = U._topology(solid)
        walls = [i for i, f in enumerate(faces) if U._surface_kind(f) == 'plane' and f.Area() > 900]
        seen = set()
        for i in walls:
            rr = U.run(raw, {'k_factor': .5, 'fixed_face': i})
            seen.add(rr['bends'][0]['direction'])
            self.assertAlmostEqual(rr['blank']['area'], F.cone_flat_area(30, 100, 20, 60, 25, 1.5, .5)[0], places=5)
        self.assertEqual(seen, {'UP', 'DOWN'})
        with tempfile.TemporaryDirectory() as d:
            doc = ezdxf.readfile(U.write_dxf(r, Path(d) / 'cone.dxf'))
            self.assertEqual(sum(e.dxf.layer == 'BEND_UP' for e in doc.modelspace()), 1)
            self.assertTrue(any(e.dxftype() == 'ARC' for e in doc.modelspace() if e.dxf.layer == 'CUT'))

    def test_variable_radius_elliptic_bend_is_developed_and_labelled_approximate(self):
        raw = F.step_bytes(F.as_nurbs(F.elliptic_bend(a=12, b=7, L1=20, L2=25, t=1.5, W=30)))
        solid = U.load_step(raw)
        faces, _ = U._topology(solid)
        walls = sorted((i for i, f in enumerate(faces) if U._surface_kind(f) == 'plane'), key=lambda i: -U._area(faces[i]))[:4]
        arc = F.ellipse_quarter_length(12, 7)
        dirs = set()
        for w in walls:
            for k in (.5, .3):
                r = U.run(raw, {'k_factor': k, 'fixed_face': w})
                (b,) = r['bends']
                # offset of a convex curve lengthens it by d * turning angle
                self.assertAlmostEqual(r['blank']['width'], 45 + arc + k * 1.5 * math.pi / 2, delta=1e-5)
                self.assertAlmostEqual(r['blank']['area'], 30 * (45 + arc + k * 1.5 * math.pi / 2), delta=1e-3)
                self.assertEqual((b['type'], b['approximate']), ('ruled', True))
                self.assertLess(b['max_strain'], 1e-9)
                self.assertAlmostEqual(b['angle_deg'], 90, places=6)
                self.assertAlmostEqual(b['inside_radius'], 7 ** 2 / 12, delta=2e-3)   # tightest curvature b^2/a
                dirs.add(b['direction'])
        self.assertEqual(dirs, {'UP', 'DOWN'})

    def test_issue_case_c_rectangle_to_round_transition(self):
        """Rounded 6 x 4 in bottom, R1.25 in top, 4 in rise, 14 ga, seam gap (inch STEP)."""
        raw = F.step_bytes(F.as_nurbs(F.rect_to_round()), 'in')
        solid = U.load_step(raw)
        rec = U.recognize(solid)
        self.assertEqual(rec['issues'], [])
        faces, edges = rec['faces'], rec['edges']

        def boundary(side):
            return sum(e.Length() for e, anc in edges if len([f for f in anc if f in side]) == 1)
        mid_perimeter = (boundary(rec['skin']) + boundary(rec['b_side'])) / 2 / 25.4
        mid_area = solid.Volume() / rec['thickness'] / 25.4 ** 2
        areas = set()
        for fixed in (rec['fixed'], next(iter(rec['opposite'][rec['fixed']]))):
            r = U.run(raw, {'k_factor': .5, 'fixed_face': fixed})
            self.assertEqual(r['units'], 'in')
            self.assertAlmostEqual(r['thickness'], .0747, places=6)
            self.assertEqual(r['blank']['cutouts'], 0)
            # offset-linear identities of developable sheets, measured on the 3D solid
            self.assertAlmostEqual(r['blank']['area'] / mid_area, 1, delta=1e-6)
            self.assertAlmostEqual(r['blank']['outer_perimeter'] / mid_perimeter, 1, delta=1e-4)
            ruled = [b for b in r['bends'] if b['type'] == 'ruled']
            self.assertEqual(len(ruled), 5)                    # 4 corners, one split by the seam
            self.assertTrue(all(b['approximate'] and b['max_strain'] < 1e-9 for b in ruled))
            areas.add(round(r['blank']['area'], 6))
        self.assertEqual(len(areas), 1)

    def test_bend_table_csv_deduction_k_and_rt(self):
        # inch shop chart: 14 ga (.0747) at R.125 by deduction; R.25 by gauge K;
        # anything else by R/T interpolation
        s = F.u_channel(L=(1 * 25.4, 2 * 25.4, 1 * 25.4), R=(.125 * 25.4, .25 * 25.4), t=.0747 * 25.4, W=2 * 25.4)
        raw = F.step_bytes(s, 'in')
        csv_text = ('\ufeffThickness;Radius;Angle;BD;K-Factor;R/T\n'
                    '0.0747;0.125;90;0.1200;;\n'
                    '0.0747;0.250;;;0.42;\n'
                    ';;;;0.30;1\n;;;;0.45;5\n')
        r = U.run(raw, {'k_factor': .5, 'bend_table_csv': csv_text})
        th = math.pi / 2
        ba_small = 2 * (.125 + .0747) * math.tan(th / 2) - .12        # from the deduction row
        ba_large = th * (.25 + .42 * .0747)                            # gauge-specific K
        self.assertAlmostEqual(r['blank']['width'], 4 + ba_small + ba_large, places=9)
        self.assertEqual(sorted(b['allowance_source'] for b in r['bends']), ['table', 'table'])
        # R/T interpolation when the gauge rows do not match
        r2 = U.run(raw, {'bend_table_csv': 'r/t,k\n1,0.30\n5,0.45\n'})
        kk = lambda rt: .30 + (.45 - .30) * (rt - 1) / 4
        self.assertAlmostEqual(r2['blank']['width'],
                               4 + th * (.125 + kk(.125 / .0747) * .0747) + th * (.25 + kk(.25 / .0747) * .0747), places=9)
        with self.assertRaises(U.SheetMetalError):
            U.parse_bend_table('Thickness,Radius,Angle\n0.06,0.06,90\n')       # no BA/BD/K
        with self.assertRaises(U.SheetMetalError):
            U.parse_bend_table('R/T,K\n1,1.4\n')                              # K out of range

    def test_closed_loop_requires_rip(self):
        raw = F.step_bytes(F.closed_tube(W=40, D=30, R=4, t=1.5, L=50))
        with self.assertRaises(U.SheetMetalError) as cm:
            U.run(raw, {})
        self.assertIn('closed_loop', [i['code'] for i in cm.exception.issues])
        rip = U.recognize_only(raw, {})['rip_candidates'][0]['edge']
        r = U.run(raw, {'rips': [rip], 'k_factor': .5})
        self.assertAlmostEqual(r['blank']['width'], 2 * (40 + 30) + 4 * F.ba(90, 4, 1.5, .5), places=6)


class TaperedHoles(unittest.TestCase):
    """Countersinks: cut the through profile, never the countersink diameter."""

    def test_countersink_near_and_far(self):
        BA = math.pi / 2 * (3 + .5 * 2)
        expected_area = 50 * (70 + BA) - math.pi * 2.5 ** 2
        for opening in ('near', 'far'):
            raw = F.step_bytes(F.countersunk_bracket(opening, r=2.5, rc=4.0, t=2.0))
            solid = U.load_step(raw)
            faces, _ = U._topology(solid)
            walls = sorted((i for i, f in enumerate(faces) if U._surface_kind(f) == 'plane'), key=lambda i: -U._area(faces[i]))[:4]
            sides = set()
            for fixed in walls:
                with self.subTest(opening=opening, fixed=fixed):
                    r = U.run(raw, {'k_factor': .5, 'fixed_face': fixed})
                    self.assertAlmostEqual(r['blank']['area'], expected_area, places=6)
                    self.assertEqual([round(e['radius'], 9) for e in r['entities'] if e['type'] == 'circle'], [2.5])
                    (hf,) = r['hole_features']
                    self.assertEqual((hf['type'], hf['surface_diameter'], hf['through_diameter']), ('countersink', 8.0, 5.0))
                    sides.add(hf['side'])
                    self.assertLess(r['checks']['volume_relative_error'], 1e-9)
            self.assertEqual(sides, {'NEAR', 'FAR'})
        with tempfile.TemporaryDirectory() as d:
            doc = ezdxf.readfile(U.write_dxf(r, Path(d) / 'csk.dxf'))
            layer = [e.dxftype() for e in doc.modelspace() if e.dxf.layer == 'COUNTERSINK']
            self.assertEqual(sorted(layer), ['CIRCLE', 'TEXT'])
            self.assertEqual(sum(e.dxftype() == 'CIRCLE' for e in doc.modelspace() if e.dxf.layer == 'CUT'), 1)


class FormingFeatures(unittest.TestCase):
    """Opt-in footprint flats for dimples/embosses: material kept, FORM tool mark."""

    def test_dimple_footprint_from_both_sides(self):
        raw = F.step_bytes(F.dimpled_plate(t=1, ro=10, zc=6, size=60))
        solid = U.load_step(raw)
        faces, _ = U._topology(solid)
        for fixed in sorted(range(len(faces)), key=lambda i: -U._area(faces[i]))[:2]:
            r = U.run(raw, {'forming': 'footprint', 'fixed_face': fixed})
            self.assertAlmostEqual(r['blank']['area'], 3600, places=6)
            self.assertEqual(r['blank']['cutouts'], 0)
            (ff,) = r['form_features']
            # footprint = top opening (inner sphere, r^2 = 9^2-6^2) U bottom ring (outer, r^2 = 10^2-7^2)
            self.assertAlmostEqual(ff['footprint_area'], math.pi * (100 - 49), delta=0.01 * math.pi * 51)
            self.assertLess(r['checks']['volume_relative_error'], 1e-3)
        with tempfile.TemporaryDirectory() as d:
            doc = ezdxf.readfile(U.write_dxf(r, Path(d) / 'dimple.dxf'))
            self.assertEqual(sorted(e.dxftype() for e in doc.modelspace() if e.dxf.layer == 'FORM'), ['CIRCLE', 'CIRCLE'])
            self.assertFalse(any(e.dxftype() == 'CIRCLE' for e in doc.modelspace() if e.dxf.layer == 'CUT'))

    def test_dimple_on_bent_part(self):
        r = run(F.dimpled_bracket(), forming='footprint', k_factor=.5)
        BA = math.pi / 2 * (3 + .5 * 2)
        self.assertAlmostEqual(r['blank']['area'], 50 * (70 + BA), places=6)
        self.assertEqual((len(r['bends']), len(r['form_features'])), (1, 1))


class SharpCorners(unittest.TestCase):
    """Solid-modelled parts with inside R=0 corners (SolidWorks 'Insert Bends' case)."""

    def test_refused_without_radius_with_hint(self):
        with self.assertRaises(U.SheetMetalError) as cm:
            run(F.sharp_corner_bracket())
        self.assertIn('sharp_corners', {i['code'] for i in cm.exception.issues})

    def test_inside_mold_line_development(self):
        for outer in ('sharp', 'round'):
            raw = F.step_bytes(F.sharp_corner_bracket(L1=40, H=25, t=2, W=30, outer=outer))
            for R, k in ((0, .5), (2, .44), (1, .3)):
                with self.subTest(outer=outer, R=R, k=k):
                    r = U.run(raw, {'sharp_bend_radius': R, 'k_factor': k})
                    th = math.pi / 2
                    flat = 40 + 25 + th * (R + k * 2) - 2 * R * math.tan(th / 2)
                    self.assertAlmostEqual(r['blank']['width'], flat, places=9)
                    self.assertAlmostEqual(r['blank']['area'], flat * 30, places=6)
                    b = r['bends'][0]
                    self.assertEqual((b['type'], b['outer_corner']), ('sharp', outer))
                    self.assertAlmostEqual(b['bend_deduction'], 2 * (R + 2) - th * (R + k * 2), places=9)

    def test_radius_in_inch_units_and_too_large_radius(self):
        s = F.sharp_corner_bracket(L1=2 * 25.4, H=1 * 25.4, t=.06 * 25.4, W=1 * 25.4, outer='round')
        r = run(s, unit='in', sharp_bend_radius=.06, k_factor=.44)
        th = math.pi / 2
        self.assertAlmostEqual(r['blank']['width'], 3 + th * (.06 + .44 * .06) - 2 * .06, places=9)
        with self.assertRaises(U.SheetMetalError) as cm:
            run(s, unit='in', sharp_bend_radius=.5)
        self.assertIn('sharp_radius', {i['code'] for i in cm.exception.issues})

    def test_closed_sharp_box_is_refused_not_guessed(self):
        with self.assertRaises(U.SheetMetalError) as cm:
            run(F.sharp_box(), sharp_bend_radius=0)
        self.assertIn('sharp_corner_seam', {i['code'] for i in cm.exception.issues})


class ExporterEncodings(unittest.TestCase):
    """Exporters that write planes/cylinders/cones/lines/arcs as B-splines."""

    def test_nurbs_encoded_parts_develop_identically(self):
        for name, shape in (('cutouts', F.bracket_with_cutouts()), ('enclosure', F.enclosure()),
                            ('cone', F.cone_bend()), ('hem', F.hem()), ('z', F.z_bend())):
            with self.subTest(name):
                a = run(shape, k_factor=.45)
                b = run(F.as_nurbs(shape), k_factor=.45)
                self.assertAlmostEqual(a['blank']['area'], b['blank']['area'], places=5)
                self.assertAlmostEqual(a['blank']['width'], b['blank']['width'], places=8)
                self.assertAlmostEqual(a['blank']['height'], b['blank']['height'], places=8)
                self.assertEqual(sorted(e['type'] for e in a['entities']), sorted(e['type'] for e in b['entities']))
                self.assertEqual(sorted(x['direction'] for x in a['bends']), sorted(x['direction'] for x in b['bends']))


class RefusesInaccurateBlanks(unittest.TestCase):
    def codes(self, shape):
        with self.assertRaises(U.SheetMetalError) as cm:
            run(shape)
        return {i['code'] for i in cm.exception.issues}

    def test_variable_thickness(self):
        self.assertIn('variable_thickness', self.codes(F.stepped_plate()))

    def test_sharp_zero_radius_bend(self):
        self.assertIn('volume_mismatch', self.codes(F.sharp_bracket()))

    def test_forming_feature_refused_by_default(self):
        self.assertIn('forming_feature', self.codes(F.dimpled_plate()))

    def test_multiple_bodies_require_choice_then_develop(self):
        import cadquery as cq
        two = cq.Compound.makeCompound([F.bracket(), F.u_channel().translate(cq.Vector(0, 100, 0))])
        with self.assertRaises(U.SheetMetalError) as cm:
            run(two)
        (issue,) = cm.exception.issues
        self.assertEqual((issue['code'], issue['count'], len(issue['bodies'])), ('body_count', 2, 2))
        raw = F.step_bytes(two)
        widths = sorted(U.run(raw, {'body': b, 'k_factor': .5})['blank']['width'] for b in (0, 1))
        self.assertAlmostEqual(widths[0], 70 + F.ba(90, 3, 2, .5), places=6)
        self.assertAlmostEqual(widths[1], 90 + F.ba(90, 2, 1.5, .5) + F.ba(90, 5, 1.5, .5), places=6)
        # whole assembly: sheet bodies developed, a non-sheet body explained
        three = cq.Compound.makeCompound([F.bracket(), F.u_channel().translate(cq.Vector(0, 100, 0)),
                                          F.stepped_plate().translate(cq.Vector(200, 0, 0))])   # varying thickness: not a sheet
        out = U.execute({'operation': 'develop_all', 'source_b64': base64.b64encode(F.step_bytes(three)).decode(), 'filename': 'asm.step'})
        self.assertEqual((out['bodies'], out['developed']), (3, 2))
        self.assertIn('error', out['parts'][2])
        import io
        import zipfile
        names = sorted(zipfile.ZipFile(io.BytesIO(base64.b64decode(out['zip_b64']))).namelist())
        self.assertEqual(names, ['asm-body00-flat.dxf', 'asm-body01-flat.dxf', 'asm-flat-summary.json'])
        mesh = U.mesh(raw)
        self.assertEqual((mesh['bodies'], {f['body'] for f in mesh['faces']}), (2, {0, 1}))
        with self.assertRaises(U.SheetMetalError):
            U.run(raw, {'body': 2})

    def test_not_step_and_mesh_rejected(self):
        with self.assertRaises(U.SheetMetalError):
            U.run(b'solid stl\nendsolid\n', {})

    def test_preview_reports_issues_without_raising(self):
        pre = U.recognize_only(F.step_bytes(F.stepped_plate()), {})
        self.assertTrue(pre['issues'])


class DxfAndDocument(unittest.TestCase):
    def test_dxf_cut_bend_layers_units(self):
        r = run(F.bracket_with_cutouts(), k_factor=.5)
        with tempfile.TemporaryDirectory() as d:
            p = U.write_dxf(r, Path(d) / 'flat.dxf', tangent_lines=True)
            doc = ezdxf.readfile(p)
            self.assertEqual(doc.units, ezdxf.units.MM)
            m = list(doc.modelspace())
            cut = [e for e in m if e.dxf.layer == 'CUT']
            self.assertEqual(len(cut), len(r['entities']))
            self.assertEqual(sum(e.dxf.layer == 'BEND_UP' for e in m), 2)        # 2 segments of one bend
            self.assertEqual(sum(e.dxf.layer == 'BEND_TANGENT' for e in m), 2)
            self.assertEqual(sum(e.dxftype() == 'CIRCLE' for e in cut), 2)
            # no duplicated geometry: every cut LINE is unique
            keys = [tuple(sorted(((round(e.dxf.start.x, 7), round(e.dxf.start.y, 7)), (round(e.dxf.end.x, 7), round(e.dxf.end.y, 7)))))
                    for e in cut if e.dxftype() == 'LINE']
            self.assertEqual(len(keys), len(set(keys)))
            # cut geometry extents equal the reported blank
            from ezdxf import bbox
            ext = bbox.extents(cut)
            self.assertAlmostEqual(ext.size.x, r['blank']['width'], places=6)
            self.assertAlmostEqual(ext.size.y, r['blank']['height'], places=6)

    def test_closed_contours_for_cam(self):
        from ezdxf import path
        from shapely.geometry import Polygon
        for shape in (F.bracket_with_cutouts(), F.cone_bend(), F.countersunk_bracket('near')):
            r = run(shape, k_factor=.5)
            with tempfile.TemporaryDirectory() as d:
                doc = ezdxf.readfile(U.write_dxf(r, Path(d) / 'c.dxf', closed_contours=True))
            cut = [e for e in doc.modelspace() if e.dxf.layer == 'CUT']
            self.assertEqual(len(cut), 1 + r['blank']['cutouts'])
            self.assertTrue(all(e.closed for e in cut if e.dxftype() == 'LWPOLYLINE'))
            self.assertEqual({e.dxftype() for e in cut} - {'LWPOLYLINE', 'CIRCLE'}, set())
            areas = sorted(((Polygon([(v.x, v.y) for v in path.make_path(e).flattening(1e-4)]).area if e.dxftype() == 'LWPOLYLINE'
                             else math.pi * e.dxf.radius ** 2) for e in cut), reverse=True)
            self.assertAlmostEqual(areas[0] - sum(areas[1:]), r['blank']['area'], delta=1e-4 * r['blank']['area'])

    def test_inch_dxf(self):
        s = F.bracket(L1=2 * 25.4, L2=1.5 * 25.4, R=.125 * 25.4, t=.0747 * 25.4, W=2 * 25.4)
        r = run(s, unit='in')
        with tempfile.TemporaryDirectory() as d:
            doc = ezdxf.readfile(U.write_dxf(r, Path(d) / 'flat.dxf'))
            self.assertEqual(doc.units, ezdxf.units.IN)
            notes = [e.dxf.text for e in doc.modelspace() if e.dxf.layer == 'BEND_NOTES']
            self.assertEqual(notes, ['UP 90.0° R0.125"'])

    def test_native_document_save_reopen_and_edit(self):
        raw = F.step_bytes(F.u_channel())
        doc = U.make_document(raw, {'k_factor': .4}, 'channel.step')
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'channel.ezflat'
            U.save_document(doc, p)
            stored = json.loads(p.read_text())
            reopened = U.load_document(p)
        self.assertEqual(base64.b64decode(stored['source']['step_base64']), raw)  # original preserved
        self.assertAlmostEqual(reopened['result']['blank']['width'], doc['result']['blank']['width'], places=9)
        self.assertEqual(reopened['settings']['fixed_face']['index'], doc['settings']['fixed_face']['index'])
        edited = U.regenerate(reopened, settings={'k_factor': .5})
        self.assertAlmostEqual(edited['result']['blank']['width'] - doc['result']['blank']['width'], .1 * 1.5 * math.pi, places=9)
        self.assertEqual(edited['source']['sha256'], U.sha256(raw))
        tampered = copy.deepcopy(doc)
        tampered['source']['step_base64'] = base64.b64encode(F.step_bytes(F.bracket())).decode()
        with self.assertRaises(U.SheetMetalError):
            U.regenerate(tampered)

    def test_api_execute(self):
        raw = F.step_bytes(F.bracket())
        b64 = base64.b64encode(raw).decode()
        pre = U.execute({'operation': 'recognize', 'source_b64': b64})
        self.assertEqual(pre['faces']['sheet_side'], 3)
        out = U.execute({'operation': 'dxf', 'source_b64': b64, 'settings': {'k_factor': .5}})
        self.assertEqual(out['bends'], 1)
        self.assertTrue(base64.b64decode(out['dxf_b64']).startswith(b'  0'))
        bad = U.execute({'operation': 'develop', 'source_b64': base64.b64encode(F.step_bytes(F.stepped_plate())).decode()})
        self.assertIn('error', bad)


class NativeRoundTrip(unittest.TestCase):
    """Fold with EZ-CAD's native feature, export STEP, unfold: must match native flat."""

    def test_native_folded_step_matches_native_flat(self):
        try:
            from ezcad.sheetmetal import build, info
        except ModuleNotFoundError as exc:  # optional runtime deps
            self.skipTest(str(exc))
        model = {'version': 1, 'features': [
            dict(id='a', type='sheet_face', length=50, width=40, thickness=2, k_factor=.4),
            dict(id='b', type='sheet_flange', length=20, angle=90, radius=3),
            dict(id='c', type='sheet_flange', length=15, angle=-60, radius=4),
            dict(id='slot', type='sheet_slot', panel='a', x=25, y=0, length=10, width=4),
            dict(id='hole', type='sheet_hole', panel='b', x=10, y=8, length=4)]}
        folded = build(model)
        native = info(model)
        r = U.run(F.step_bytes(folded), {'k_factor': .4})
        self.assertAlmostEqual(max(r['blank']['width'], r['blank']['height']), native['developed_length'], places=6)
        self.assertAlmostEqual(r['blank']['area'], native['area'], places=4)
        self.assertEqual(sorted(round(b['allowance'], 9) for b in r['bends']),
                         sorted(round(b['allowance'], 9) for b in native['bends']))
        self.assertEqual(sorted(b['direction'] for b in r['bends']), sorted(b['direction'] for b in native['bends']))


if __name__ == '__main__':
    unittest.main()


class HttpRoute(unittest.TestCase):
    """POST /api/sheet-unfold through the real local server."""

    def test_route(self):
        import http.client
        import threading
        from ezcad.__main__ import Handler, ThreadingHTTPServer
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            b64 = base64.b64encode(F.step_bytes(F.u_channel())).decode()

            def post(payload):
                c = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=60)
                try:
                    c.request('POST', '/api/sheet-unfold', json.dumps(payload), {'Content-Type': 'application/json'})
                    r = c.getresponse()
                    return r.status, json.loads(r.read())
                finally:
                    c.close()
            st, doc = post({'operation': 'develop', 'source_b64': b64, 'settings': {'k_factor': .5}, 'filename': 'u.step'})
            self.assertEqual(st, 200)
            self.assertEqual(doc['format'], U.FORMAT)
            self.assertEqual(len(doc['result']['bends']), 2)
            st, mesh = post({'operation': 'mesh', 'source_b64': b64})
            self.assertEqual(st, 200)
            self.assertEqual(mesh['units'], 'mm')
            self.assertTrue(all(len(f['tris']) % 3 == 0 and f['tris'] for f in mesh['faces']))
            self.assertIn('plane', {f['kind'] for f in mesh['faces']})
            c = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=30)
            c.request('GET', '/sheet-unfold')
            page = c.getresponse()
            body = page.read()
            c.close()
            self.assertEqual(page.status, 200)
            self.assertIn(b'/api/sheet-unfold', body)
            st, again = post({'operation': 'regenerate', 'document': doc, 'settings': {'k_factor': .3}})
            self.assertEqual(st, 200)
            self.assertAlmostEqual(doc['result']['blank']['width'] - again['result']['blank']['width'], .2 * 1.5 * math.pi, places=9)
        finally:
            server.shutdown()
            server.server_close()
            th.join()
