import unittest
import numpy as np
import trimesh
from tools.feature_fidelity import compare_sections, grid_report, ray_sections

class FeatureFidelity(unittest.TestCase):
    def test_through_bore(self):
        ring=trimesh.creation.revolve([[12,0],[40,0],[40,8],[25,8],[25,30],[12,30],[12,0]],sections=96)
        plugged=trimesh.creation.revolve([[0,0],[40,0],[40,8],[25,8],[25,30],[0,30],[0,0]],sections=96)
        self.assertTrue(ring.is_volume and plugged.is_volume)
        probes=[[0,0],[15,1],[35,1],[45,1]]
        r=compare_sections(plugged,ring,2,probes)
        self.assertEqual(r['filled_voids'],1)
        self.assertAlmostEqual(r['rows'][0]['excess_material_mm'],30)
        self.assertAlmostEqual(r['rows'][1]['reference_thickness_mm'],30)
        self.assertAlmostEqual(r['rows'][2]['reference_thickness_mm'],8)
        self.assertEqual(r['rows'][3]['candidate_intervals'],[])
    def test_thin_wall_and_gap(self):
        a=trimesh.creation.box(extents=[20,20,0.5]);a.apply_translation([0,0,0.25])
        b=a.copy();b.apply_translation([0,0,2])
        ref=trimesh.util.concatenate([a,b]); original=ref.vertices.copy()
        r=compare_sections(a,ref,2,[[0,0]])['rows'][0]
        self.assertAlmostEqual(r['missing_material_mm'],0.5)
        self.assertEqual(r['interval_count_error'],-1)
        filled=trimesh.creation.box(extents=[20,20,2.5]);filled.apply_translation([0,0,1.25])
        r=compare_sections(filled,ref,2,[[0,0]])['rows'][0]
        self.assertAlmostEqual(r['excess_material_mm'],1.5)
        self.assertTrue(np.array_equal(original,ref.vertices))
    def test_same_geometry_and_wall_ambiguity(self):
        box=trimesh.creation.box(extents=[10,20,30])
        r=grid_report(box,box,5)
        for report in r['axes']:
            self.assertEqual(report['valid_probes'],25)
            self.assertAlmostEqual(report['mean_material_disagreement_mm'],0)
        self.assertIsNone(ray_sections(box,2,[[5,0]])[0])
        self.assertEqual(ray_sections(box,2,[[6,0]])[0],[])
    def test_invalid_inputs(self):
        box=trimesh.creation.box();box.update_faces(np.arange(len(box.faces)-1))
        with self.assertRaises(ValueError):ray_sections(box,2,[[0,0]])
        with self.assertRaises(ValueError):ray_sections(trimesh.creation.box(),2,[[float('nan'),0]])
        with self.assertRaises(ValueError):grid_report(trimesh.creation.box(),trimesh.creation.box(),22)

if __name__=='__main__':unittest.main()
