"""Mechanical design engine: real geometry, real verification, no mocks."""
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import cadquery as cq

from ezcad.kernel import rebuild
from ezcad.mechdesign import engine, manufacturing as mfg
from ezcad.mechdesign.commands import Session
from ezcad.mechdesign.interpreter import dimensions, interpret
from ezcad.mechdesign.verify import mesh_common, pair_overlap
from ezcad.threads import thread_solid

ROOT = Path(__file__).resolve().parents[1]


class Interpreter(unittest.TestCase):
    def test_metric_height_material_and_features(self):
        s = interpret('Create a realistic 90 mm tall miniature toilet with an independently articulating seat and lid, '
                      'snap-fit assembly and an open drain passage. All components must be printable in PLA.')
        self.assertEqual(s['archetype'], 'toilet')
        self.assertEqual(s['units'], 'mm')
        self.assertAlmostEqual(s['overall_height_mm'], 90.0)
        self.assertEqual(s['material'], 'PLA')
        self.assertEqual(s['process'], 'fdm')
        self.assertIn(('material_scope', 'all components', 'stated'), s['explicit'])
        self.assertIn('drain', s['features'])

    def test_inch_default_and_fractions(self):
        d = dimensions('a 2 1/2 in wide jaw and 3/8 in diameter bore')
        self.assertAlmostEqual(d[0]['value_mm'], 63.5)
        s = interpret('a vise with 2.5 in wide jaws')
        self.assertEqual(s['units'], 'in')
        self.assertTrue(any(k == 'units' for k, _, _ in s['inferred']) is False or s['units'] == 'in')

    def test_unknown_object_is_reported_not_guessed(self):
        with self.assertRaises(LookupError):
            interpret('a desk lamp with an adjustable head')

    def test_snap_and_spring_calculations(self):
        c = mfg.cantilever_snap(10, 1.6, 6, 0.8, 3300, 0.02)
        self.assertAlmostEqual(c['root_strain'], 1.5 * 1.6 * 0.8 / 100)
        L = mfg.min_snap_length(1.6, 0.8, 0.02)
        self.assertAlmostEqual(mfg.cantilever_snap(L, 1.6, 6, 0.8, 3300, 0.02)['root_strain'], 0.02)
        s = mfg.leaf_spring(25, 0.9, 3, 4, 3300, 0.01)
        self.assertAlmostEqual(s['stiffness_n_per_mm'], 3 * 3300 * (3 * 0.9 ** 3 / 12) / 25 ** 3)


class Threads(unittest.TestCase):
    def test_screw_and_nut_mesh_for_any_length_and_rotation(self):
        screw = thread_solid({'x': -71, 'y': 0, 'z': 0, 'axis': 'X', 'major_diameter': 10.2, 'pitch': 3.0, 'length': 69})[0]
        cut, _ = thread_solid({'x': -23, 'y': 0, 'z': 0, 'axis': 'X', 'major_diameter': 10.2, 'pitch': 3.0, 'length': 25,
                               'operation': 'cut', 'clearance': 0.3})
        nut = cq.Solid.makeBox(21, 20, 20, cq.Vector(-21, -10, -10)).cut(cut)
        self.assertEqual(mesh_common(screw, nut)[0], 0.0)
        turned = screw.rotate((0, 0, 0), (1, 0, 0), 90)
        self.assertEqual(mesh_common(turned, nut.translate((-0.75, 0, 0)))[0], 0.0)      # meshing advance
        self.assertGreater(mesh_common(turned, nut.translate((0.75, 0, 0)))[0], 50.0)    # wrong direction collides

    def test_thread_volume_is_physical(self):
        s = thread_solid({'x': 0, 'y': 0, 'z': 0, 'axis': 'Z', 'major_diameter': 10, 'pitch': 2.5, 'length': 20})[0]
        self.assertTrue(math.pi * (5 - 1.05) ** 2 * 20 < s.Volume() < math.pi * 25 * 20)

    def test_silent_empty_boolean_is_caught(self):
        # Exact common of helical solids can come back empty; the mesh cross-check must catch real overlap.
        screw = thread_solid({'x': 0, 'y': 0, 'z': 0, 'axis': 'X', 'major_diameter': 10.2, 'pitch': 3.0, 'length': 30})[0]
        cut, _ = thread_solid({'x': 6, 'y': 0, 'z': 0, 'axis': 'X', 'major_diameter': 10.2, 'pitch': 3.0, 'length': 15,
                               'operation': 'cut', 'clearance': 0.3})
        nut = cq.Solid.makeBox(12, 20, 20, cq.Vector(9, -10, -10)).cut(cut)
        nut = nut.rotate((0, 0, 0), (1, 0, 0), 180)                          # half a turn out of phase
        v, _ = pair_overlap(screw, nut)
        self.assertGreater(v, 1.0)


class Pipeline(unittest.TestCase):
    def test_enclosure_generates_native_documents_and_verifies(self):
        d, rep = engine.generate('Snap-fit electronics enclosure for a 70 x 50 mm PCB with a removable lid, internal PCB '
                                 'mounting bosses, a USB-C connector opening, cable routing and snap-fit retention. PETG.')
        self.assertEqual(rep['counts']['FAIL'], 0, [c for c in rep['checks'] if c['status'] == 'FAIL'])
        for c in d.components:
            doc = json.loads(json.dumps(c['document']))
            self.assertEqual(doc['version'], 1)
            self.assertFalse(any(f['type'] == 'component' for f in doc['features']))     # EZpt
            self.assertTrue(rebuild(doc).isValid())
        asm = d.assembly_document()
        self.assertTrue(all(f['type'] == 'component' for f in asm['features']))         # EZasm
        motion = next(c for c in rep['checks'] if c['id'].startswith('motion:'))
        self.assertAlmostEqual(motion['max_compliant_overlap_mm'], 0.6, places=2)       # snap lip actually flexes
        self.assertTrue(all(c['document']['metadata']['material'] == 'PETG' for c in d.components))

    def test_explicit_limit_kept_and_physical_stop_added(self):
        d, rep = engine.generate('Make a 3 x 2 x 1.25 in hinged storage box with a pin-hinged lid that opens 110 degrees, '
                                 'a snap latch, and two internal dividers, in PETG.')
        self.assertEqual(d.units, 'in')
        self.assertEqual(d.get('lid')['joint']['max'], 110.0)
        stop = next(c for c in rep['checks'] if c['id'] == 'stop:lid')
        self.assertEqual(stop['status'], 'PASS')
        self.assertEqual(rep['counts']['FAIL'], 0)

    def test_parameter_edit_regenerates_only_dependents(self):
        d, _ = engine.generate('Snap-fit enclosure with a removable lid and snap-fit retention, PLA', verify_motion=False)
        before = {c['id']: c['sha256'] for c in d.components}
        out = engine.set_parameter(d, 'lid_thickness', 2.6, verify_after=False)
        self.assertIn('lid', out['regeneration']['regenerated'])
        self.assertIn('box', out['regeneration']['unchanged'])
        self.assertEqual(before['box'], d.get('box')['sha256'])
        self.assertNotEqual(before['lid'], d.get('lid')['sha256'])

    def test_linkage_limits_come_from_geometry(self):
        d, rep = engine.generate('Articulating robotic arm linkage with two revolute joints, rotation limits and M3 '
                                 'fastener interfaces. PLA.')
        self.assertEqual(rep['counts']['FAIL'], 0)
        changes = [c for p in rep['passes'][1:] for c in p.get('changes', []) if c['type'] == 'joint_limit_from_geometry']
        self.assertTrue(changes)
        for c in changes:
            self.assertLess(abs(c['after']), 150.0)


class Commands(unittest.TestCase):
    def test_transaction_rolls_back_failed_command(self):
        s = Session()
        self.assertTrue(s.execute({'operation': 'part.create', 'parameters': {'name': 'p', 'units': 'mm'}})['ok'])
        ok = s.execute({'operation': 'part.feature', 'parameters': {'part': 'p', 'op': 'box', 'args': {'size': [10, 10, 5]}}})
        self.assertTrue(ok['ok'])
        self.assertAlmostEqual(ok['validation']['volume_mm3'], 500.0)
        bad = s.execute({'operation': 'part.feature', 'parameters': {'part': 'p', 'op': 'hole',
                                                                     'args': {'x': 50, 'y': 50, 'diameter': 3, 'through': True, 'top_z': 5}}})
        self.assertFalse(bad['ok'])
        self.assertTrue(bad['rolled_back'])
        self.assertEqual(bad['revision'], ok['revision'])
        self.assertEqual(len(s.parts['p'].features), 2)
        self.assertTrue(s.execute({'operation': 'session.undo'})['ok'])
        self.assertEqual(len(s.parts['p'].features), 0)

    def test_agent_contract(self):
        req = {'version': 1, 'operation': 'mechdesign', 'commands': [
            {'operation': 'part.create', 'parameters': {'name': 'b', 'units': 'in', 'material': 'PLA'}},
            {'operation': 'part.feature', 'parameters': {'part': 'b', 'op': 'box', 'args': {'size': [20, 10, 4]}}},
            {'operation': 'part.inspect', 'parameters': {'part': 'b'}}]}
        out = subprocess.run([sys.executable, '-m', 'ezcad.agent'], input=json.dumps(req), capture_output=True, text=True,
                             cwd=ROOT, timeout=300)
        r = json.loads(out.stdout)
        self.assertTrue(r['ok'] and r['passed'])
        self.assertAlmostEqual(r['receipts'][-1]['result']['properties']['volume_mm3'], 800.0)


if __name__ == '__main__':
    unittest.main()
