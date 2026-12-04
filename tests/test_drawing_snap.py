import unittest
from ezcad.drawing_export import execute
from test_drawing_native_export import model


class DrawingSnapTests(unittest.TestCase):
    def test_snap_targets_follow_physical_geometry_without_exporting_overlay(self):
        part=model()
        for scale in (.5,1):
            result=execute({'model':part,'format':'DRAWING_PREVIEW','drawing':{'scale':scale}})
            targets=result['snap_targets']
            self.assertEqual(len(targets),1)
            t=targets[0]
            self.assertEqual((t['feature_id'],t['role'],t['view']),('h','bore','TOP'))
            self.assertAlmostEqual(t['radius'],2/25.4*scale)
            self.assertEqual({(e['axis'],e['datum']) for e in t['datum_edges']},
                             {('X','min'),('X','max'),('Y','min'),('Y','max')})
            for edge in t['datum_edges']:
                i=t['axes'].index(edge['axis'])
                self.assertAlmostEqual(edge['points'][0][i],edge['points'][1][i])
            self.assertNotIn('snapOverlay',result['svg'])
            self.assertNotIn('snap_targets',result['svg'])
        self.assertEqual(execute({'model':part,'format':'DRAWING_PREVIEW','drawing':{'display_mode':'wireframe'}})['snap_targets'],[])
