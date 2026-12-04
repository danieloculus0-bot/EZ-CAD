import unittest
import copy
import math
from ezcad.kernel import rebuild,preview

def base():
    return {'version':1,'units':'mm','features':[
        dict(id='s',type='sketch',kind='rectangle',plane='XY',x=0,y=0,w=40,h=20),
        dict(id='e',type='extrude',sketch='s',distance=10)]}

class NativeSplitAndFace(unittest.TestCase):
    def test_split_datum_volume_conserved_and_edit(self):
        d=base();d['features'] += [dict(id='p',type='datum_plane',plane='XY',offset=4),
            dict(id='split',type='split_body',datum_ref='p',offset=0)]
        self.assertEqual(sorted(round(s.Volume()) for s in rebuild(d).Solids()),[3200,4800])
        d['features'][2]['offset']=3
        self.assertEqual(sorted(round(s.Volume()) for s in rebuild(d).Solids()),[2400,5600])
        d['features'][2]['offset']=20
        with self.assertRaisesRegex(ValueError,'split'):rebuild(d)
    def test_press_pull_and_offset_face_with_upstream_edit(self):
        for typ in ('press_pull','offset_face'):
            d=base()
            f=next(f['ref'] for f in preview(d)['face_meshes'] if f['ref'].get('topology',{}).get('role')==['mid','mid','max'])
            d['features'].append(dict(id='move',type=typ,distance=3,face_ref=f))
            self.assertAlmostEqual(rebuild(d).Volume(),10400)
            d['features'][-1]['distance']=-3
            self.assertAlmostEqual(rebuild(d).Volume(),5600)
            d['features'][0]['w']=50
            self.assertAlmostEqual(rebuild(d).Volume(),7000)
            d['features'][-1]['distance']=-20
            with self.assertRaises(ValueError):rebuild(d)
    def test_preview_is_nonmutating(self):
        d=base();d['features'].append(dict(id='split',type='split_body',plane='XY',offset=4))
        original=copy.deepcopy(d);data=preview(d)
        self.assertEqual(d,original)
        self.assertEqual(data['properties']['solids'],2)
        self.assertAlmostEqual(data['properties']['volume'],8000)
