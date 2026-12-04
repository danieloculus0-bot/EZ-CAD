import base64
import io
import unittest
import numpy as np
from PIL import Image
from ezcad.generation import execute
from ezcad.kernel import rebuild,profile


def fixture():
    x=np.arange(120)+.5
    radial=-60+np.sqrt(100**2-(x-60)**2)
    pixels=np.full((120,160,3),255,dtype=np.uint8)
    for j,r in enumerate(radial):
        d=int(round(r*2))
        pixels[(120-d)//2:(120-d)//2+d,20+j]=0
    buf=io.BytesIO();Image.fromarray(pixels).save(buf,format='PNG')
    source=base64.b64encode(buf.getvalue()).decode()
    info=execute({'operation':'mechanical_component_candidates','source':source})
    region=info['regions'][0]
    return {'operation':'mechanical_turned_profile','source':source,'profile_mode':'circular_curves',
            'expected_source_sha256':info['source_sha256'],'region_id':region['id'],
            'bounds_px':region['bounds_px'],'axis':'X','reviewed_orthographic':True,
            'reference_length':{'value':60,'unit':'mm'},
            'reviewed_segments_px':[{'end_px':120,'kind':'arc'}]}


class NativeTurnedCurves(unittest.TestCase):
    def test_true_arc_revolve(self):
        req=fixture();fit=execute(req)
        self.assertNotIn('model',fit)
        self.assertAlmostEqual(fit['segments'][0]['radius_mm'],50,delta=.1)
        self.assertLess(fit['segments'][0]['max_radial_residual_mm'],.2)
        req.update(reviewed_native_revolve=True,expected_fit_sha256=fit['fit_sha256'])
        result=execute(req)
        sketch=result['model']['features'][0]
        self.assertTrue(any(e.geomType()=='CIRCLE' for w in profile(sketch).ctx.pendingWires for e in w.Edges()))
        solid=rebuild(result['model'])
        self.assertTrue(solid.isValid())
        self.assertEqual(len(solid.Solids()),1)
        self.assertAlmostEqual(solid.Volume(),result['integrated_volume_mm3'],places=5)
        req['reference_length']['value']=61
        with self.assertRaisesRegex(ValueError,'fit changed'):execute(req)

    def test_line_cannot_replace_curved_profile(self):
        req=fixture()
        req['reviewed_segments_px'][0]['kind']='line'
        with self.assertRaisesRegex(ValueError,'fit allowance'):execute(req)


    def test_automatic_arc_and_nominal_radius_are_separate(self):
        req=fixture();req.pop('reviewed_segments_px')
        req['radius_nominal_search_mm']=.1
        fit=execute(req)
        self.assertTrue(fit['automatic_segmentation'])
        self.assertEqual(fit['proposed_segments_px'],[{'end_px':120,'kind':'arc'}])
        segment=fit['segments'][0]
        self.assertAlmostEqual(segment['radius_mm'],50,delta=.1)
        self.assertEqual(segment['radius_nominal_hypotheses']['suggested_nominal']['value'],50)
        req.update(reviewed_native_revolve=True,expected_fit_sha256=fit['fit_sha256'])
        self.assertAlmostEqual(execute(req)['segments'][0]['radius_mm'],segment['radius_mm'])
        req['radius_nominal_search_mm']=.2
        with self.assertRaisesRegex(ValueError,'fit changed'):execute(req)

    def test_automatic_mixed_profile_and_tangent_gate(self):
        x=np.arange(160)+.5
        radii=np.where(x<80,50,-50+np.sqrt(np.maximum(0,100**2-(x-80)**2)))
        pixels=np.full((160,200,3),255,dtype=np.uint8)
        for j,r in enumerate(radii):
            d=int(round(r*2));pixels[(160-d)//2:(160-d)//2+d,20+j]=0
        buf=io.BytesIO();Image.fromarray(pixels).save(buf,format='PNG')
        req=fixture();req.pop('reviewed_segments_px')
        req['source']=base64.b64encode(buf.getvalue()).decode()
        info=execute({'operation':'mechanical_component_candidates','source':req['source']})
        req.update(expected_source_sha256=info['source_sha256'],bounds_px=info['regions'][0]['bounds_px'],
                   reference_length={'value':80,'unit':'mm'},require_tangent_junctions=True,tangent_limit_deg=5)
        fit=execute(req)
        self.assertEqual([s['kind'] for s in fit['segments']],['line','arc'])
        self.assertLessEqual(abs(fit['proposed_segments_px'][0]['end_px']-80),10)
        self.assertEqual(fit['junctions'][0]['status'],'tangent_candidate')
        self.assertGreater(fit['junctions'][0]['angle_mismatch_deg'],0)
        req.update(reviewed_native_revolve=True,expected_fit_sha256=fit['fit_sha256'])
        self.assertTrue(rebuild(execute(req)['model']).isValid())
        req.update(reviewed_native_revolve=False,tangent_limit_deg=.01)
        strict=execute(req)
        req.update(reviewed_native_revolve=True,expected_fit_sha256=strict['fit_sha256'])
        with self.assertRaisesRegex(ValueError,'tangent angle limit'):execute(req)
