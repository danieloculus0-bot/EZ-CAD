import unittest
from ezcad.engineering_scale import infer, nominal_candidates


class EngineeringScale(unittest.TestCase):
    def fixture(self):
        return {'reviewed_planar_geometry':True,'anchors':[{'id':'reference','value':10,'unit':'in','endpoints_px':[[100,100],[1100,100]],'endpoint_error_px':.75}],
                'targets':[{'id':'length','endpoints_px':[[100,200],[1308.4237,200]],'endpoint_error_px':.75}]}
    def test_engineering_nominal(self):
        result=infer(self.fixture(),2000,500,'fixture');m=result['measurements'][0]
        self.assertAlmostEqual(m['raw_mm']/25.4,12.084237,places=6)
        self.assertEqual(m['suggested_nominal']['value'],12.0625)
        self.assertEqual(m['measurement_proposal']['basis'],'inferred');self.assertTrue(m['review_required'])
        self.assertEqual(result['anchors'][0]['value'],10);print(m)
    def test_nominal_no_force(self):
        r=nominal_candidates(12.084237*25.4,12.084236*25.4,12.084238*25.4,'fractional_in')
        self.assertIsNone(r['suggested_nominal']);self.assertEqual(r['status'],'no_nominal_in_interval')
        self.assertEqual(nominal_candidates(12.5*25.4,11.9*25.4,13.1*25.4,'fractional_in')['status'],'ambiguous_nominal')
        self.assertEqual(nominal_candidates(49.8,49.5,50.1,'metric')['suggested_nominal']['value'],50)
    def test_anchor_conflict_and_gate(self):
        req=self.fixture();req['anchors'].append({'id':'conflict','value':50,'unit':'mm','endpoints_px':[[100,300],[1100,300]],'endpoint_error_px':.75})
        with self.assertRaisesRegex(ValueError,'disagree'):infer(req,2000,500,'fixture')
        req['anchors'].pop();req['reviewed_planar_geometry']=False
        with self.assertRaisesRegex(ValueError,'plane'):infer(req,2000,500,'fixture')
    def test_metric_anchor_preserved(self):
        req=self.fixture();req['anchors'][0].update(value=254.123,unit='mm')
        r=infer(req,2000,500,'fixture');self.assertEqual(r['anchors'][0]['value_mm'],254.123);self.assertEqual(r['measurements'][0]['profile'],'metric')
        req['targets'][0]['endpoints_px']=[[0,0],[1,0]]
        with self.assertRaises(ValueError):infer(req,2000,500,'fixture')

if __name__=='__main__':unittest.main()
