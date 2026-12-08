import copy
import math
import unittest
from ezcad.generation import execute
from ezcad.kernel import rebuild


def fixture():
    def part(i,r,h,x,y,z,rx):
        d={'version':1,'units':'in','features':[
            {'id':'s','type':'sketch','kind':'circle','plane':'XY','x':0,'y':0,'r':r},
            {'id':'e','type':'extrude','sketch':'s','distance':h,'operation':'join'}]}
        return {'id':i,'type':'component','document':d,'tx':x,'ty':y,'tz':z,'rx':rx,'joint':{'kind':'fixed'}}
    return {'version':1,'units':'in','features':[part('a',5,20,10,5,2,0),part('b',10,10,55,30,30,45)]}


class AssemblyMatePreview(unittest.TestCase):
    def test_component_tags_world_meshes_and_transient_preview(self):
        model=fixture();before=copy.deepcopy(model)
        original=execute({'operation':'mechanical_assembly_mate_preview','model':model})
        self.assertEqual(model,before)
        faces=original['face_meshes']
        self.assertEqual(len(faces),6)
        self.assertEqual({f['component'] for f in faces},{'a','b'})
        top=max((f for f in faces if f['component']=='a' and f['kind']=='PLANE'),
                key=lambda f:sum(p[2] for p in f['vertices'])/len(f['vertices']))
        self.assertTrue(all(abs(p[2]-22)<1e-7 for p in top['vertices']))
        def pick(i,k,sign=None):
            d=next(f['document'] for f in model['features'] if f['id']==i)
            fs=execute({'operation':'mechanical_face_datums','document':d})['faces']
            return next(f['datum'] for f in fs if f['kind']==k and (sign is None or sign*f['direction'][2]>.9))
        rows=[dict(kind='coaxial',a='a',b='b',datum_a=pick('a','CYLINDER'),datum_b=pick('b','CYLINDER'),offset_mm=0),
              dict(kind='mate',a='a',b='b',datum_a=top['datum'],datum_b=pick('b','PLANE',-1),offset_mm=2)]
        model['mechanical_relationships']={'axes':[],'dimensions':[],'simultaneous':{'grounded':['a'],'constraints':rows}}
        before=copy.deepcopy(model)
        out=execute({'operation':'mechanical_assembly_mate_preview','model':model})
        self.assertEqual(model,before)
        self.assertEqual(out['relationship_receipts'][0]['remaining_dof'],1)
        zs=[p[2] for f in out['face_meshes'] if f['component']=='b' for p in f['vertices']]
        self.assertAlmostEqual(min(zs),24,places=6)
        self.assertAlmostEqual(max(zs),34,places=6)
        self.assertAlmostEqual(out['mesh']['properties']['volume'],math.pi*1500,places=5)
        self.assertAlmostEqual(rebuild(model).Volume(),out['mesh']['properties']['volume'],places=5)
        mobility={m['component']:m for m in out['relationship_receipts'][0]['component_mobility']}
        self.assertEqual(mobility['a']['state'],'grounded')
        self.assertEqual(mobility['a']['local_dof'],0)
        self.assertEqual(mobility['b']['local_dof'],1)
        self.assertEqual(mobility['b']['translation_directions'],[])
        self.assertAlmostEqual(abs(mobility['b']['rotation_axes'][0][2]),1,places=7)
        self.assertEqual(out['interferences'],[])
        model['mechanical_relationships']['simultaneous']['constraints']=rows[:1]
        coaxial=execute({'operation':'mechanical_assembly_mate_preview','model':model})
        m=coaxial['relationship_receipts'][0]['component_mobility'][1]
        self.assertEqual(m['local_dof'],2)
        self.assertEqual(len(m['translation_directions']),1)
        self.assertEqual(len(m['rotation_axes']),1)
        self.assertAlmostEqual(abs(m['translation_directions'][0][2]),1,places=7)
        rows[1]['offset_mm']=-5
        model['mechanical_relationships']['simultaneous']['constraints']=rows
        overlap=execute({'operation':'mechanical_assembly_mate_preview','model':model})
        self.assertEqual(len(overlap['interferences']),1)
        self.assertAlmostEqual(overlap['interferences'][0]['volume_mm3'],math.pi*25*5,places=5)


    def test_insert_native_rims_offset_flip_and_conflict(self):
        import numpy as np
        from scipy.spatial.transform import Rotation
        from ezcad.mechanical_relationships import apply
        from ezcad.mechanical_face_datums import geometry,select
        from ezcad.parameters import resolve
        model=fixture()
        # A grounded plate with a through hole and a smaller cylindrical pin.
        a,b=model['features']
        a['document']['features']=[
            {'id':'s','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':40,'h':40},
            {'id':'e','type':'extrude','sketch':'s','distance':12,'operation':'join'},
            {'id':'h','type':'hole','plane':'XY','x':0,'y':0,'offset':12,
             'diameter':12,'depth':12,'hole_kind':'plain','start':'surface','extent':'through_all'}]
        b['document']['features'][0]['r']=5
        b.update(rx=0,ry=0,rz=0)
        initial=execute({'operation':'mechanical_assembly_mate_preview','model':model})
        rims=initial['circular_rims']
        self.assertEqual(len(rims),4)
        entry=max((r for r in rims if r['component']=='a'),key=lambda r:r['points'][0][2])
        pin=min((r for r in rims if r['component']=='b'),key=lambda r:r['points'][0][2])
        row=dict(kind='insert',a='a',b='b',datum_a=entry['datum'],datum_b=pin['datum'],offset_mm=3.175,flip=False)
        model['mechanical_relationships']={'axes':[],'dimensions':[],
            'simultaneous':{'grounded':['a'],'constraints':[row]}}
        def verify():
            before=copy.deepcopy(model)
            out=execute({'operation':'mechanical_assembly_mate_preview','model':model})
            self.assertEqual(model,before)
            self.assertEqual(out['relationship_receipts'][0]['remaining_dof'],1)
            solved,_=apply(model)
            frames=[]
            for f,d in zip(solved['features'],(row['datum_a'],row['datum_b'])):
                p,n=select(geometry(f['document'],rebuild,resolve),d,'insert')
                rotation=Rotation.from_euler('xyz',[f.get(k,0) for k in ('rx','ry','rz')],degrees=True)
                frames.append((rotation.apply(p)+[f.get(k,0) for k in ('tx','ty','tz')],rotation.apply(n)))
            (pa,na),(pb,nb)=frames
            np.testing.assert_allclose(pb-pa,row['offset_mm']*na,atol=1e-6)
            np.testing.assert_allclose(nb,(-1 if row['flip'] else 1)*na,atol=1e-8)
            self.assertTrue(rebuild(model).isValid())
        verify()
        row['flip']=True
        verify()
        row['offset_mm']=-2
        verify()
        conflict=dict(row,offset_mm=5)
        model['mechanical_relationships']['simultaneous']['constraints'].append(conflict)
        before=copy.deepcopy(model)
        with self.assertRaisesRegex(ValueError,'Conflicting or unresolved'):
            execute({'operation':'mechanical_assembly_mate_preview','model':model})
        self.assertEqual(model,before)

    def test_finite_motion_preview_and_interference_sampling(self):
        model=fixture()
        b=model['features'][1];b.update(tx=10,ty=5,tz=32,rx=0,ry=0,rz=0)
        def pick(i,k,sign=None):
            d=next(f['document'] for f in model['features'] if f['id']==i)
            fs=execute({'operation':'mechanical_face_datums','document':d})['faces']
            return next(f['datum'] for f in fs if f['kind']==k and (sign is None or sign*f['direction'][2]>.9))
        rows=[dict(kind='coaxial',a='a',b='b',datum_a=pick('a','CYLINDER'),datum_b=pick('b','CYLINDER'),offset_mm=0)]
        model['mechanical_relationships']={'axes':[],'dimensions':[],'simultaneous':{'grounded':['a'],'constraints':rows}}
        before=copy.deepcopy(model)
        def motion(kind,amount,samples):
            return execute({'operation':'mechanical_assembly_motion_preview','model':model,
                            'motion':{'component':'b','kind':kind,'amount':amount,'samples':samples}})
        out=motion('translation',-30,7)
        self.assertEqual(model,before)
        self.assertTrue(out['motion']['sampled_only'])
        self.assertEqual(out['motion']['interfering_samples'],4)
        self.assertAlmostEqual(out['model']['features'][1]['tz'],2,places=6)
        self.assertAlmostEqual(out['motion']['frames'][3]['interferences'][0]['volume_mm3'],math.pi*25*5,places=5)
        self.assertTrue(rebuild(out['model']).isValid())
        rows.append(dict(kind='mate',a='a',b='b',datum_a=pick('a','PLANE',1),datum_b=pick('b','PLANE',-1),offset_mm=2))
        out=motion('rotation',90,5)
        self.assertEqual(out['motion']['interfering_samples'],0)
        self.assertAlmostEqual(out['model']['features'][1]['rz'],90,places=5)
        with self.assertRaisesRegex(ValueError,'unique local motion direction'):motion('translation',5,3)
