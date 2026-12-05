import unittest, math
from ezcad.kernel import rebuild,preview

def rect(id='s',**kw):return dict(id=id,type='sketch',kind='rectangle',plane='XY',x=0,y=0,w=40,h=20)|kw
def ext(id='e',sketch='s',**kw):return dict(id=id,type='extrude',sketch=sketch,distance=10)|kw
def doc(*f):return dict(version=1,units='mm',features=list(f))

class ReinforcementAndFinishing(unittest.TestCase):
    def test_rib_and_web(self):
        for kind,segments,volume in [('rib',[[[-10,0],[10,0]]],8200),
                                     ('web',[[[-10,0],[10,0]],[[0,-5],[0,5]]],8280)]:
            m=doc(rect(),ext(),dict(id='r',type=kind,plane='XY',offset=10,thickness=2,distance=5,segments=segments))
            self.assertAlmostEqual(rebuild(m).Volume(),volume,places=5)
            m['features'][-1]['offset']=30
            with self.assertRaisesRegex(ValueError,'connected'):rebuild(m)
    def test_planar_emboss_both_directions(self):
        m=doc(rect(),ext())
        face=next(f['ref'] for f in preview(m)['face_meshes'] if f['ref'].get('topology',{}).get('role')==['mid','mid','max'])
        m['features'] += [dict(id='p',type='sketch',kind='circle',plane='XY',x=0,y=0,r=3,offset=0,face_source='e',sketch_face=face),
            dict(id='b',type='emboss',sketch='p',distance=2,emboss_mode='raise')]
        self.assertAlmostEqual(rebuild(m).Volume(),8000+18*math.pi,places=5)
        m['features'][-1]['emboss_mode']='recess'
        self.assertAlmostEqual(rebuild(m).Volume(),8000-18*math.pi,places=5)
    def test_boundary_cell(self):
        m=doc(rect(),ext(operation='new_body'),rect('s2',x=20),ext('e2','s2',operation='new_body'),
              rect('s3',x=100,w=10,h=10),ext('e3','s3',operation='new_body'),
              dict(id='b',type='boundary_fill',target='e',tool='e2',seed=[10,0,5]))
        self.assertAlmostEqual(rebuild(m).Volume(),5000,places=5)
        self.assertEqual(len(rebuild(m).Solids()),2)
        m['features'][-1]['seed']=[0,0,5]
        with self.assertRaisesRegex(ValueError,'strictly inside'):rebuild(m)
    def test_variable_radius_and_shell(self):
        m=doc(rect(),ext())
        data=preview(m)
        edge=next(r for r in data['edge_refs'] if r.get('topology',{}).get('role')==['min','max','mid'])
        m['features'].append(dict(id='f',type='fillet',fillet_mode='variable',size=1,end_radius=3,edge_refs=[edge]))
        result=rebuild(m)
        self.assertTrue(result.isValid())
        self.assertAlmostEqual(result.Volume(),7990.523733455588,places=4)
        refs=[f['ref'] for f in data['face_meshes'] if f['ref'].get('topology',{}).get('role') in (['mid','mid','max'],['max','mid','mid'])]
        m['features'][-1]=dict(id='sh',type='shell',size=1,face_refs=refs,shell_direction='inward',shell_join='intersection')
        self.assertAlmostEqual(rebuild(m).Volume(),1682,places=5)
        m['features'][-1]['shell_direction']='outward'
        self.assertAlmostEqual(rebuild(m).Volume(),1922,places=5)
