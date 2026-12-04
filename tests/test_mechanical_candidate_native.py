import base64
import copy
import io
import math
import unittest

from PIL import Image, ImageDraw
from ezcad.generation import execute
from ezcad.kernel import rebuild


def fixture():
    im=Image.new('RGB',(480,240),'white')
    d=ImageDraw.Draw(im)
    d.rectangle((20,30,120,80),fill='black')
    d.ellipse((160,30,240,110),fill='black')
    d.ellipse((310,20,410,120),fill='black')
    d.ellipse((340,50,380,90),fill='white')
    buf=io.BytesIO();im.save(buf,format='PNG')
    source=base64.b64encode(buf.getvalue()).decode()
    receipt=execute({'operation':'mechanical_component_candidates','source':source})
    regions={r['outline_class']:r for r in receipt['regions']}
    selections=[]
    for i,(shape,kind,accepted,height) in enumerate([
        ('rectangular_outline','plate',{'width':50,'length':25},5),
        ('round_outline','cylinder',{'diameter':40},10),
        ('annular_outline','tube',{'diameter':50,'bore':20},8)]):
        region=regions[shape]
        selections.append({'region_id':region['id'],'kind':kind,'bounds_px':region['bounds_px'],
            'accepted_dimensions_mm':accepted,'height_mm':height,
            'placement':{'reviewed':True,'translation_mm':[i*100,0,0],
                'rotation_deg':[0,0,0],'basis':'observed','note':'Reviewed separated component positions'}})
    return {'operation':'mechanical_native_candidates','source':source,
        'expected_source_sha256':receipt['source_sha256'],'reviewed_orthographic':True,
        'profile':'metric','selections':selections,
        'reference':{'region_id':selections[0]['region_id'],'dimension':'width','value':50,'unit':'mm'}}


class CandidateNative(unittest.TestCase):
    def test_detect_scale_review_compile_three_distinct_native_primitives(self):
        req=fixture();original=copy.deepcopy(req)
        proposal=execute(req)
        self.assertEqual(req,original)
        self.assertNotIn('native_assembly',proposal)
        self.assertAlmostEqual(proposal['scale_mm_per_px'],.5)
        for row in req['selections']:
            dims=proposal['candidates'][row['region_id']]['dimensions']
            for key,value in row['accepted_dimensions_mm'].items():
                self.assertLessEqual(dims[key]['interval_mm'][0],value)
                self.assertGreaterEqual(dims[key]['interval_mm'][1],value)
        req['reviewed_native_assembly']=True
        out=execute(req)['native_assembly']
        self.assertEqual(out['native_solids'],3)
        expected=50*25*5+math.pi*20**2*10+math.pi*(25**2-10**2)*8
        self.assertAlmostEqual(rebuild(out['model']).Volume(),expected,places=5)
        self.assertEqual(len(rebuild(out['model']).Solids()),3)
        self.assertAlmostEqual(out['bom'][2]['volume_mm3'],math.pi*(25**2-10**2)*8,places=5)

    def test_reject_stale_or_unreviewed_geometry(self):
        req=fixture();req['expected_source_sha256']='stale'
        with self.assertRaisesRegex(ValueError,'Source image changed'):execute(req)
        req=fixture();req['selections'][0]['bounds_px']=[0,0,1,1]
        with self.assertRaisesRegex(ValueError,'bounds changed'):execute(req)
        req=fixture();req['reviewed_native_assembly']=True
        req['selections'][1]['accepted_dimensions_mm']['diameter']=80
        with self.assertRaisesRegex(ValueError,'outside measured bounds'):execute(req)
        req=fixture();req['reviewed_native_assembly']=True
        req['selections'][0]['placement']['reviewed']=False
        with self.assertRaisesRegex(ValueError,'review component placement'):execute(req)
