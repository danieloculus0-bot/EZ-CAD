import base64
import io
import math
import unittest
from PIL import Image
import numpy as np
from ezcad.generation import execute
from ezcad.kernel import rebuild
from ezcad.mechanical_turned import axial_sections


def fixture(vertical=False):
    pixels=np.full((100,160,3),255,dtype=np.uint8)
    pixels[30:70,20:60]=0
    pixels[20:80,60:100]=0
    pixels[35:65,100:140]=0
    if vertical:pixels=pixels.transpose(1,0,2)
    buf=io.BytesIO();Image.fromarray(pixels).save(buf,format='PNG')
    src=base64.b64encode(buf.getvalue()).decode()
    info=execute({'operation':'mechanical_component_candidates','source':src})
    region=info['regions'][0]
    return {'operation':'mechanical_turned_profile','source':src,'expected_source_sha256':info['source_sha256'],
            'region_id':region['id'],'bounds_px':region['bounds_px'],'axis':'Y' if vertical else 'X',
            'reviewed_orthographic':True,'reference_length':{'value':60,'unit':'mm'}}


class TurnedProfile(unittest.TestCase):
    def test_native_flanged_shaft(self):
        for vertical in (False,True):
            req=fixture(vertical);out=execute(req)
            self.assertNotIn('model',out)
            self.assertEqual(len(out['sections']),3)
            for section,d in zip(out['sections'],(20,30,15)):
                self.assertAlmostEqual(section['dimensions']['length']['raw_mm'],20)
                self.assertAlmostEqual(section['dimensions']['diameter']['raw_mm'],d)
            req.update(reviewed_native_revolve=True,accepted_sections_mm=[
                {'id':'section-'+str(i),'length':20,'diameter':d} for i,d in enumerate((20,30,15),1)])
            result=execute(req)
            self.assertEqual(result['model']['features'][1]['type'],'revolve')
            expected=20*math.pi*(10**2+15**2+7.5**2)
            self.assertAlmostEqual(result['volume_mm3'],expected,places=5)
            self.assertEqual(len(rebuild(result['model']).Solids()),1)
            req['accepted_sections_mm'][0]['length']=20.2
            with self.assertRaisesRegex(ValueError,'overall reference'):execute(req)

    def test_fail_closed(self):
        mask=np.ones((20,30),dtype=bool);mask[5,10]=False
        with self.assertRaisesRegex(ValueError,'opening'):axial_sections(mask,1)
        mask=np.zeros((30,40),dtype=bool);mask[:20,:20]=True;mask[10:30,20:]=True
        with self.assertRaisesRegex(ValueError,'symmetric'):axial_sections(mask,1)
        req=fixture();req['expected_source_sha256']='changed'
        with self.assertRaisesRegex(ValueError,'Source image changed'):execute(req)
