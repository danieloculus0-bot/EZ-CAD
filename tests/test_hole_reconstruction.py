"""C4 hole reconstruction: standard sizes, callout parsing and native hole plans.

Expected volumes are computed here from closed-form cylinder / frustum
formulas, independently of the compiler, and compared with the solid that
``ezcad.kernel.rebuild`` / ``preview`` actually produce.
"""
import base64
import copy
import io
import json
import math
import shutil
import tempfile
import unittest
from pathlib import Path

import cadquery as cq
from PIL import Image, ImageDraw, ImageFont

from ezcad.dimension_ocr import candidates_from_tsv, inspect
from ezcad.engineering_scale import infer
from ezcad.generation import execute
from ezcad.hole_callouts import hole_plan, parse_hole_callout
from ezcad.hole_standards import (LETTER_DRILLS_IN, NUMBER_DRILLS_IN, drill_diameter_in,
                                  match_hole_diameter, thread_spec)
from ezcad.kernel import export_model, preview, rebuild
from ezcad.mechanical_reconstruct import compile_assembly

IN = 25.4


def m(value, unit='in', basis='observed'):
    return {'value': value, 'unit': unit, 'basis': basis, 'note': 'Reviewed synthetic reference'}


def cylinder(d, h):
    return math.pi * (d / 2) ** 2 * h


def frustum(D, d, h):
    R, r = D / 2, d / 2
    return math.pi * h / 3 * (R * R + R * r + r * r)


def source_png():
    im = Image.new('RGB', (64, 64), 'white')
    b = io.BytesIO()
    im.save(b, format='PNG')
    return base64.b64encode(b.getvalue()).decode()


def single_plate(measurements, holes, width='W', length='L', height='T'):
    measurements = {'zero': m(0), **measurements}
    return {'reviewed': True, 'measurements': measurements,
            'parts': [{'id': 'plate', 'kind': 'plate', 'dimensions': {'width': width, 'length': length, 'height': height}, 'holes': holes}],
            'instances': [{'id': 'p1', 'part': 'plate', 'translation': ['zero', 'zero', 'zero'], 'rotation_deg': [0, 0, 0],
                           'placement_basis': 'assumed', 'placement_note': 'Plate at origin'}]}


def inside(solid, x, y, z):
    return solid.isInside(cq.Vector(x, y, z), 1e-6)


class HoleStandards(unittest.TestCase):
    def test_drill_series_tables(self):
        self.assertEqual(len(NUMBER_DRILLS_IN), 60)
        self.assertTrue(all(a > b for a, b in zip(NUMBER_DRILLS_IN, NUMBER_DRILLS_IN[1:])))
        letters = list(LETTER_DRILLS_IN.values())
        self.assertEqual(len(letters), 26)
        self.assertTrue(all(a < b for a, b in zip(letters, letters[1:])))
        self.assertEqual(drill_diameter_in('#7'), .201)
        self.assertEqual(drill_diameter_in('#60'), .040)
        self.assertEqual(drill_diameter_in('F'), .257)
        self.assertEqual(drill_diameter_in('27/64'), 27 / 64)
        for bad in ('#61', '#0', 'AA', '3/10', '65/64', 7):
            with self.assertRaises(ValueError, msg=bad):
                drill_diameter_in(bad)

    def test_unique_inch_match_carries_roles(self):
        r = match_hole_diameter(.201 * IN, .2005 * IN, .2015 * IN)
        self.assertEqual(r['status'], 'unique_standard_size')
        self.assertEqual(r['suggested']['designations'], [{'designation': '#7', 'family': 'number_drill'}])
        self.assertIn({'role': 'tap_drill', 'thread': '1/4-20 UNC', 'basis': 'approx_75pct_thread'}, r['suggested']['roles'])
        self.assertTrue(r['review_required'])
        # Coincident designations of one diameter are merged, not reported as ambiguity.
        r = match_hole_diameter(6.35, 6.35 - 1e-4, 6.35 + 1e-4)
        self.assertEqual(r['status'], 'unique_standard_size')
        self.assertEqual({d['designation'] for d in r['suggested']['designations']}, {'1/4', 'E'})
        # ASME B18.2.8 close fit for 1/4 is published as .266 and attaches to the H drill.
        r = match_hole_diameter(.266 * IN, .26599 * IN, .26601 * IN)
        self.assertIn({'role': 'clearance', 'fastener': '1/4', 'fit': 'close', 'standard': 'ASME B18.2.8'}, r['suggested']['roles'])

    def test_ambiguous_and_no_forced_snap(self):
        # .266 stated to three places admits both H (.266) and 17/64 (.265625).
        r = match_hole_diameter(.266 * IN, .2655 * IN, .2665 * IN)
        self.assertEqual(r['status'], 'ambiguous_standard_size')
        self.assertIsNone(r['suggested'])
        self.assertEqual(r['candidates'][0]['designations'][0]['designation'], 'H')
        # Between #5 (.2055) and #4 (.209): nothing is forced.
        r = match_hole_diameter(.2075 * IN, .2074 * IN, .2076 * IN)
        self.assertEqual(r['status'], 'no_standard_size_in_interval')
        self.assertEqual(r['candidates'], [])
        with self.assertRaises(ValueError):
            match_hole_diameter(5., 5.1, 6.)
        with self.assertRaises(ValueError):
            match_hole_diameter(5., 4.9, 5.1, 'imperial')

    def test_metric_iso_273_and_tap_drills(self):
        r = match_hole_diameter(6.6, 6.55, 6.65, 'metric')
        self.assertEqual(r['status'], 'unique_standard_size')
        self.assertIn({'role': 'clearance', 'fastener': 'M6', 'fit': 'medium', 'standard': 'ISO 273'}, r['suggested']['roles'])
        r = match_hole_diameter(2.05, 2.04, 2.06, 'metric')
        self.assertEqual(r['suggested']['roles'][0]['thread'], 'M2.5x0.45')
        r = match_hole_diameter(8.5, 8.45, 8.55, 'metric')
        self.assertIn({'role': 'tap_drill', 'thread': 'M10x1.5', 'basis': 'D_minus_P'}, r['suggested']['roles'])

    def test_thread_spec(self):
        t = thread_spec('1/4', 20, 'in')
        self.assertEqual((t['series'], t['tap_drill']['designation']), ('UNC', '#7'))
        self.assertAlmostEqual(t['major_diameter_mm'], 6.35)
        self.assertAlmostEqual(t['pitch_mm'], 1.27)
        t = thread_spec(8., None, 'mm')
        self.assertEqual((t['pitch_mm'], t['pitch_basis'], t['tap_drill']['value_mm']), (1.25, 'inferred_iso_coarse', 6.75))
        self.assertIsNone(thread_spec('1/4', 32, 'in')['tap_drill'])
        for args in (('9/32', 20, 'in'), ('1/4', 2, 'in'), (7., None, 'mm'), (6., 4., 'mm')):
            with self.assertRaises(ValueError, msg=str(args)):
                thread_spec(*args)


class HoleCallouts(unittest.TestCase):
    def test_symbol_and_text_forms(self):
        cases = {
            '4X Ø.266 THRU': ('plain', 4, True),
            'Ø.266 THRU ⌴ Ø.438 ↧ .25': ('counterbore', 1, True),
            '2X DIA .266 THRU CBORE DIA .438 X .25 DEEP': ('counterbore', 2, True),
            "Ø.266 THRU C'BORE Ø.438 X .25 DP": ('counterbore', 1, True),
            'Ø6.6 THRU ⌵ Ø12 X 90°': ('countersink', 1, True),
            'Ø6.6 THRU CSK DIA 12 X 90 DEG': ('countersink', 1, True),
            '.201 DIA .75 DEEP': ('plain', 1, False),
            'Ø.201 ↧.75': ('plain', 1, False),
            '1-1/2 DIA THRU': ('plain', 1, True),
            '1/4-20 UNC-2B THRU': ('tapped', 1, True),
            '#10-32 UNF-2B X .38 DEEP': ('tapped', 1, False),
            'M6X1-6H ↧ 12': ('tapped', 1, False),
            '6X M4 THRU': ('tapped', 6, True),
        }
        for text, (kind, qty, through) in cases.items():
            r = parse_hole_callout(text)
            self.assertIsNotNone(r, text)
            self.assertEqual((r['hole_kind'], r['quantity'], r['through']), (kind, qty, through), text)
            self.assertTrue(r['review_required'])
            self.assertFalse(r['positions_inferred'])
        r = parse_hole_callout('Ø.266 THRU ⌴ Ø.438 ↧ .25')
        self.assertEqual((r['diameter']['value'], r['head_diameter']['value'], r['head_depth']['value']), (.266, .438, .25))
        self.assertEqual(parse_hole_callout('1-1/2 DIA THRU')['diameter']['value'], 1.5)
        self.assertEqual(parse_hole_callout('Ø6.6 THRU CSK DIA 12 X 90 DEG')['included_angle_deg'], 90.)

    def test_rejections(self):
        for text in ('Ø6', 'Ø.266', '12 x 4 mm', 'HOLE THRU', 'model 15 mm THRU', 'Ø.266 THRU ↧.5',
                     'Ø.266 THRU ⌴ Ø.438 ↧ .25 ⌵ Ø.5 X 82°', 'M6X1 THRU ⌴ Ø11 ↧ 6', 'Ø6 MM THRU ⌴ Ø.5 IN ↧ 6 MM',
                     '9/32-20 THRU', '1/4-2 THRU', 'Ø.266 THRU THRU', '', 'x' * 200, None):
            self.assertIsNone(parse_hole_callout(text), text)
        # A drill at or above the thread major diameter is not a tap drill.
        self.assertIsNone(parse_hole_callout('Ø.266 THRU 1/4-20 UNC-2B', 'in'))

    def test_units_and_stated_precision(self):
        raw = parse_hole_callout('4X Ø.266 THRU')
        self.assertEqual(raw['status'], 'unit_unknown')
        self.assertIsNone(raw['diameter']['value_mm'])
        self.assertNotIn('standard_size', raw)
        r = parse_hole_callout('4X Ø.266 THRU', 'in')
        self.assertEqual((r['status'], r['unit_basis']), ('candidate', 'drawing_units'))
        self.assertAlmostEqual(r['diameter']['value_mm'], 6.7564)
        self.assertAlmostEqual(r['diameter']['stated_precision_mm'], .0005 * IN)
        self.assertEqual(r['standard_size']['status'], 'ambiguous_standard_size')
        r = parse_hole_callout('Ø.2010 THRU', 'in')
        self.assertEqual(r['standard_size']['suggested']['designations'][0]['designation'], '#7')
        r = parse_hole_callout('4X Ø6.6 MM THRU', 'in')  # explicit units win over drawing units
        self.assertEqual((r['unit_basis'], r['diameter']['value_mm']), ('stated', 6.6))
        self.assertEqual(r['standard_size']['suggested']['roles'][0]['fastener'], 'M6')
        r = parse_hole_callout('1/4-20 UNC-2B THRU')
        self.assertEqual(r['status'], 'candidate')
        self.assertEqual((r['diameter']['text'], r['diameter']['basis']), ('#7', 'inferred_tap_drill'))
        self.assertEqual(parse_hole_callout('M6X1-6H ↧ 12')['status'], 'unit_unknown')
        self.assertEqual(parse_hole_callout('M6X1-6H ↧ 12', 'mm')['depth']['value_mm'], 12.)
        self.assertEqual(parse_hole_callout('M8 THRU')['thread']['pitch_basis'], 'inferred_iso_coarse')
        self.assertEqual(parse_hole_callout('1/4-28 UNF-2B THRU')['thread']['series'], 'UNF')
        self.assertIsNone(parse_hole_callout('1/4-28 UNC-2B THRU'))
        self.assertEqual(parse_hole_callout('1/4-32 UN THRU')['status'], 'tap_drill_unknown')
        self.assertEqual(parse_hole_callout('1/4-21 THRU')['status'], 'tap_drill_unknown')
        with self.assertRaises(ValueError):
            parse_hole_callout('Ø.266 THRU', 'ft')

    def test_ocr_tsv_groups_callouts(self):
        header = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
        words = ['4X', 'Ø.266', 'THRU']
        rows = ''.join(f'5\t1\t1\t1\t1\t{i + 1}\t{10 + 60 * i}\t20\t50\t12\t{90 - i}\t{w}\n' for i, w in enumerate(words))
        rows += '5\t1\t2\t1\t1\t1\t10\t70\t40\t12\t95\t25.4\n5\t1\t2\t1\t1\t2\t55\t70\t20\t12\t95\tmm\n'
        rows += '5\t1\t3\t1\t1\t1\t10\t120\t40\t12\t95\tHOLE\n5\t1\t3\t1\t1\t2\t55\t120\t40\t12\t95\tTHRU\n'
        c = candidates_from_tsv(header + rows, 400, 200)
        self.assertEqual([x['kind'] for x in c], ['hole_callout', 'linear'])
        self.assertEqual((c[0]['quantity'], c[0]['status'], c[0]['ocr_min_word_confidence']), (4, 'unit_unknown', 88.))
        self.assertEqual(c[0]['bbox_px'], [10, 20, 180, 32])


class NativeHolePlans(unittest.TestCase):
    def test_callout_to_counterbore_pattern_solid(self):
        callout = parse_hole_callout('2X Ø.266 THRU ⌴ Ø.438 ↧ .25', 'in')
        plan = hole_plan(callout, 'cb')
        self.assertEqual(plan['quantity'], 2)
        self.assertEqual(plan['measurements']['cb_diameter']['basis'], 'observed')
        hole = {**plan['hole'], 'x': 'hx', 'y': 'hy', 'pattern': {'type': 'linear', 'axis': 'Y', 'count': plan['quantity'], 'spacing': 'pitch'}}
        req = single_plate({'W': m(4), 'L': m(3), 'T': m(.5), 'hx': m(-1.5), 'hy': m(-1), 'pitch': m(2), **plan['measurements']}, [hole])
        result = compile_assembly(req, 'digest')
        doc = result['part_definitions']['plate']
        doc = json.loads(json.dumps(doc))
        solid = rebuild(doc)
        expected = (4 * 3 * .5 - 2 * (cylinder(.266, .5) + cylinder(.438, .25) - cylinder(.266, .25))) * IN ** 3
        self.assertTrue(solid.isValid())
        self.assertEqual(len(solid.Solids()), 1)
        self.assertAlmostEqual(solid.Volume(), expected, delta=expected * 1e-9)
        self.assertAlmostEqual(preview(doc)['properties']['volume'], expected, delta=expected * 1e-9)
        types = [f['type'] for f in doc['features']]
        self.assertEqual(types, ['sketch', 'extrude', 'hole', 'linear_pattern'])
        self.assertEqual(doc['features'][2]['hole_kind'], 'counterbore')
        T = .5 * IN
        for y in (-1, 1):
            cx, cy = -1.5 * IN, y * IN
            self.assertFalse(inside(solid, cx, cy, T / 2), y)                       # drilled through
            self.assertFalse(inside(solid, cx + .19 * IN, cy, T - .1 * IN), y)      # inside counterbore
            self.assertTrue(inside(solid, cx + .19 * IN, cy, .1 * IN), y)           # below counterbore floor
            self.assertTrue(inside(solid, cx + .25 * IN, cy, T - .1 * IN), y)       # outside head diameter
        self.assertEqual(result['bom'][0]['holes'][0]['instances_mm'], [[-1.5 * IN, -IN], [-1.5 * IN, IN]])

    def test_countersink_bolt_circle_tapped_and_blind_holes(self):
        meas = {'W': m(6), 'L': m(4), 'T': m(.5), 'r': m(1.25), 'd_csk': m(.25), 'D_csk': m(.5),
                'tx': m(-2), 'ty': m(1), 'tap': m(.201), 'major': m(.25), 'pitch': m(1 / 20), 'tdepth': m(.375),
                'bx': m(2.25), 'by': m(-1.25), 'bd': m(10, 'mm'), 'bdepth': m(6, 'mm')}
        holes = [{'x': 'r', 'y': 'zero', 'diameter': 'd_csk', 'kind': 'countersink', 'head_diameter': 'D_csk', 'included_angle_deg': 82,
                  'pattern': {'type': 'circular', 'count': 6}},
                 {'x': 'tx', 'y': 'ty', 'diameter': 'tap', 'depth': 'tdepth', 'kind': 'tapped',
                  'thread': {'major_diameter': 'major', 'pitch': 'pitch', 'designation': '1/4-20 UNC-2B'}},
                 {'x': 'bx', 'y': 'by', 'diameter': 'bd', 'depth': 'bdepth'}]
        req = single_plate(meas, holes)
        req.update(operation='mechanical_assembly_plan', source=source_png())
        result = execute(req)
        doc = result['part_definitions']['plate']
        T = .5 * IN
        hc = (.25 - .125) * IN / math.tan(math.radians(41))
        csk = frustum(.5 * IN, .25 * IN, hc) + cylinder(.25 * IN, T - hc)
        expected = 6 * 4 * .5 * IN ** 3 - 6 * csk - cylinder(.201 * IN, .375 * IN) - cylinder(10, 6)
        solid = rebuild(doc)
        self.assertAlmostEqual(solid.Volume(), expected, delta=expected * 1e-9)
        self.assertAlmostEqual(rebuild(result['model']).Volume(), expected, delta=expected * 1e-9)
        tapped = next(f for f in doc['features'] if f.get('hole_kind') == 'tapped')
        self.assertEqual((tapped['major_diameter'], tapped['pitch']), (6.35, 1.27))
        for k in range(6):
            a = math.radians(60 * k)
            x, y = 1.25 * IN * math.cos(a), 1.25 * IN * math.sin(a)
            self.assertFalse(inside(solid, x, y, T / 2), k)
            self.assertFalse(inside(solid, x + .2 * IN, y, T - .01 * IN), k)   # countersink mouth
            self.assertTrue(inside(solid, x + .2 * IN, y, T / 2), k)          # below the cone
        self.assertTrue(inside(solid, 0, 1.25 * IN, T / 2))                   # 90 deg is between holes
        # Blind holes keep a floor.
        self.assertFalse(inside(solid, -2 * IN, IN, T - .2 * IN))
        self.assertTrue(inside(solid, -2 * IN, IN, .05 * IN))
        self.assertFalse(inside(solid, 2.25 * IN, -1.25 * IN, T - 3))
        self.assertTrue(inside(solid, 2.25 * IN, -1.25 * IN, T - 6.5))
        summary = result['bom'][0]['holes']
        self.assertEqual(summary[0]['pattern']['count'], 6)
        self.assertFalse(summary[1]['through'])
        self.assertEqual(summary[1]['thread_geometry'], 'nominal_drill_only')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'plate.step'
            export_model(doc, path, 'STEP')
            restored = cq.importers.importStep(str(path)).val()
            self.assertAlmostEqual(restored.Volume(), expected, delta=expected * 1e-6)
        # The emitted plan stays parametric: editing the bolt-circle count rebuilds natively.
        edited = copy.deepcopy(doc)
        next(f for f in edited['features'] if f['type'] == 'circular_pattern')['count'] = 4
        self.assertAlmostEqual(rebuild(edited).Volume(), expected + 2 * csk, delta=expected * 1e-9)

    def test_invalid_hole_plans_rejected(self):
        base = {'W': m(4), 'L': m(3), 'T': m(.5), 'x': m(1), 'y': m(.5), 'd': m(.25), 'D': m(.5), 'hd': m(.125),
                'deep': m(.75), 'near': m(.2), 'edge': m(1.8), 'pitch': m(.05)}
        bad = [
            ({'x': 'x', 'y': 'y', 'diameter': 'd', 'pattern': {'type': 'linear', 'axis': 'X', 'count': 3, 'spacing': 'near'}}, 'intersects'),
            ({'x': 'edge', 'y': 'zero', 'diameter': 'd', 'kind': 'counterbore', 'head_diameter': 'D', 'head_depth': 'hd'}, 'intersects'),
            ({'x': 'x', 'y': 'y', 'diameter': 'd', 'depth': 'deep'}, 'exceeds'),
            ({'x': 'x', 'y': 'y', 'diameter': 'd', 'head_diameter': 'D'}, 'kind'),
            ({'x': 'x', 'y': 'y', 'diameter': 'd', 'kind': 'counterbore', 'head_diameter': 'd', 'head_depth': 'hd'}, 'Counterbore'),
            ({'x': 'x', 'y': 'y', 'diameter': 'd', 'kind': 'countersink', 'head_diameter': 'D', 'included_angle_deg': 200}, 'literal'),
            ({'x': 'x', 'y': 'y', 'diameter': 'D', 'kind': 'tapped', 'thread': {'major_diameter': 'd', 'pitch': 'pitch'}}, 'major'),
            ({'x': 'zero', 'y': 'zero', 'diameter': 'd', 'pattern': {'type': 'circular', 'count': 4}}, 'center'),
            ({'x': 'x', 'y': 'y', 'diameter': 'd', 'pattern': {'type': 'linear', 'axis': 'Z', 'count': 2, 'spacing': 'near'}}, 'axis'),
            ({'x': 'x', 'y': 'y', 'diameter': 'd', 'pattern': {'type': 'linear', 'axis': 'X', 'count': 2.5, 'spacing': 'near'}}, 'literal'),
            ({'x': 'x', 'y': 'y', 'diameter': 'd', 'extra': 1}, 'center and diameter'),
        ]
        for hole, message in bad:
            with self.assertRaisesRegex(ValueError, message, msg=str(hole)):
                compile_assembly(single_plate(dict(base), [hole]), 'digest')
        with self.assertRaisesRegex(ValueError, 'Resolve callout units'):
            hole_plan(parse_hole_callout('4X Ø.266 THRU'), 'h')

    def test_partial_bolt_circle_follows_kernel_rotation(self):
        req = single_plate({'W': m(4), 'L': m(4), 'T': m(.25), 'r': m(1), 'd': m(.25)},
                           [{'x': 'r', 'y': 'zero', 'diameter': 'd', 'pattern': {'type': 'circular', 'count': 3, 'angle_deg': 90}}])
        result = compile_assembly(req, 'digest')
        solid = rebuild(result['part_definitions']['plate'])
        centers = result['bom'][0]['holes'][0]['instances_mm']
        for (x, y), deg in zip(centers, (0, 45, 90)):
            self.assertAlmostEqual(x, IN * math.cos(math.radians(deg)), places=9)
            self.assertAlmostEqual(y, IN * math.sin(math.radians(deg)), places=9)
            self.assertFalse(inside(solid, x, y, .125 * IN), deg)
        self.assertTrue(inside(solid, IN * math.cos(math.radians(-45)), IN * math.sin(math.radians(-45)), .125 * IN))
        expected = (4 * 4 * .25 - 3 * cylinder(.25, .25)) * IN ** 3
        self.assertAlmostEqual(solid.Volume(), expected, delta=expected * 1e-9)


class HoleScaleInference(unittest.TestCase):
    def test_measured_hole_diameter_gets_standard_sizes(self):
        req = {'reviewed_planar_geometry': True,
               'anchors': [{'id': 'ref', 'value': 1, 'unit': 'in', 'endpoints_px': [[100, 100], [1100, 100]], 'endpoint_error_px': .1}],
               'targets': [{'id': 'tap', 'feature': 'hole_diameter', 'endpoints_px': [[100, 300], [301, 300]], 'endpoint_error_px': .25},
                           {'id': 'span', 'endpoints_px': [[100, 400], [600, 400]], 'endpoint_error_px': .25}]}
        r = infer(req, 1500, 600, 'digest')
        hole, span = r['measurements']
        self.assertAlmostEqual(hole['raw_mm'] / IN, .201, places=9)
        hs = hole['hole_standard']
        self.assertEqual(hs['interval_mm'], hole['interval_mm'])
        self.assertEqual(hs['status'], 'unique_standard_size')
        self.assertEqual(hs['suggested']['designations'][0]['designation'], '#7')
        self.assertEqual(hs['suggested']['roles'][0]['thread'], '1/4-20 UNC')
        self.assertNotIn('hole_standard', span)
        req['targets'][0]['feature'] = 'slot'
        with self.assertRaisesRegex(ValueError, 'feature'):
            infer(req, 1500, 600, 'digest')


@unittest.skipUnless(shutil.which('tesseract'), 'Local Tesseract unavailable')
class HoleCalloutOCR(unittest.TestCase):
    def test_real_ocr_callout_to_native_solid(self):
        image = Image.new('RGB', (1400, 400), 'white')
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=44)
        draw.text((50, 60), '2X DIA .266 THRU CBORE DIA .438 X .25 DEEP', font=font, fill='black')
        draw.text((50, 240), '1/4-20 UNC-2B THRU', font=font, fill='black')
        buf = io.BytesIO()
        image.save(buf, format='PNG')
        found = inspect(buf.getvalue())
        callouts = [c for c in found['candidates'] if c['kind'] == 'hole_callout']
        print({c['text']: (c['hole_kind'], c['status'], c['ocr_min_word_confidence']) for c in callouts})
        cbore = next(c for c in callouts if c['hole_kind'] == 'counterbore')
        self.assertEqual(cbore['status'], 'unit_unknown')
        tapped = next(c for c in callouts if c['hole_kind'] == 'tapped')
        self.assertEqual(tapped['thread']['designation'], '1/4-20')
        # Reviewer confirms inch drawing units and supplies positions.
        plan = hole_plan(parse_hole_callout(cbore['text'], 'in'), 'cb')
        hole = {**plan['hole'], 'x': 'hx', 'y': 'zero', 'pattern': {'type': 'linear', 'axis': 'X', 'count': 2, 'spacing': 'pitch'}}
        req = single_plate({'W': m(4), 'L': m(2), 'T': m(.5), 'hx': m(-1), 'pitch': m(2), **plan['measurements']}, [hole])
        solid = rebuild(compile_assembly(req, found['source_sha256'])['part_definitions']['plate'])
        expected = (4 * 2 * .5 - 2 * (cylinder(.266, .5) + cylinder(.438, .25) - cylinder(.266, .25))) * IN ** 3
        self.assertAlmostEqual(solid.Volume(), expected, delta=expected * 1e-9)


if __name__ == '__main__':
    unittest.main()
