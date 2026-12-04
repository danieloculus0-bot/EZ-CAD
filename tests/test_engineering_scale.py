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

    def test_equal_dimension_consensus_preserves_individual_evidence(self):
        req=self.fixture()
        req['targets']=[{'id':'a','endpoints_px':[[100,200],[150,200]],'endpoint_error_px':2},
                        {'id':'b','endpoints_px':[[100,300],[157.5,300]],'endpoint_error_px':2}]
        # Metric profile and 1 mm/px reference make the intersection analytic.
        req['anchors'][0].update(value=1000,unit='mm',endpoint_error_px=.01)
        baseline=infer(req,2000,500,'fixture')
        req['equal_dimension_groups']=[{'id':'same_width','members':['a','b']}]
        out=infer(req,2000,500,'fixture')
        self.assertEqual(out['measurements'],baseline['measurements'])
        g=out['equal_dimension_groups'][0]
        self.assertEqual(g['status'],'nominal_candidate')
        self.assertEqual(g['suggested_nominal']['value'],54)
        self.assertEqual(g['measurement_proposal']['basis'],'inferred')
        self.assertAlmostEqual(g['interval_mm'][0],53.5,places=2)
        self.assertAlmostEqual(g['interval_mm'][1],54,places=2)
        self.assertTrue(g['review_required'])
        self.assertEqual(g['member_raw_mm'],{'a':50.,'b':57.5})

    def test_equal_dimension_conflict_and_invalid_members(self):
        req=self.fixture()
        req['targets'].append({'id':'other','endpoints_px':[[100,300],[500,300]],'endpoint_error_px':.75})
        req['equal_dimension_groups']=[{'id':'equal','members':['length','other']}]
        g=infer(req,2000,500,'fixture')['equal_dimension_groups'][0]
        self.assertEqual(g['status'],'conflicting_equal_dimensions')
        self.assertIsNone(g['measurement_proposal'])
        self.assertGreater(g['gap_mm'],0)
        for members in (['length','length'],['length','missing'],['length',{}]):
            req['equal_dimension_groups'][0]['members']=members
            with self.assertRaises(ValueError):infer(req,2000,500,'fixture')
        req['equal_dimension_groups'][0]['members']=['length','other']
        req['targets'][1]['profile']='metric'
        with self.assertRaisesRegex(ValueError,'same nominal profile'):
            infer(req,2000,500,'fixture')

if __name__=='__main__':unittest.main()
