import copy
import math
import unittest
from ezcad.generation import execute
from ezcad.kernel import rebuild
from ezcad.motion import Assembly
from ezcad.mechanical_relationships import apply


def doc(r,h):
    return {'version':1,'units':'in','features':[
        {'id':'s','type':'sketch','kind':'circle','plane':'XY','x':0,'y':0,'r':r},
        {'id':'e','type':'extrude','sketch':'s','distance':h,'operation':'join'}],
        'parameters':{'height':{'feature':'e','field':'distance','expression':''}}}


def select(d,kind,direction=None):
    faces=execute({'operation':'mechanical_face_datums','document':d})['faces']
    return next(f for f in faces if f['kind']==kind and (direction is None or direction*f['direction'][2]>.9))


def fixture():
    a,b=doc(5,20),doc(10,10)
    def f(i,d,t,r):return dict(id=i,type='component',document=d,tx=t[0],ty=t[1],tz=t[2],rx=r[0],ry=r[1],rz=r[2],joint={'kind':'fixed'})
    rows=[]
    for kind,da,db,off in [('coaxial',select(a,'CYLINDER'),select(b,'CYLINDER'),0),
                           ('mate',select(a,'PLANE',1),select(b,'PLANE',-1),2)]:
        assert da['persistent'] and db['persistent']
        rows.append(dict(kind=kind,a='a',b='b',datum_a=da['datum'],datum_b=db['datum'],offset_mm=off))
    return {'version':1,'units':'in','features':[f('a',a,[10,5,2],[0,0,0]),f('b',b,[55,30,30],[45,0,20])],
            'mechanical_relationships':{'axes':[],'dimensions':[],'simultaneous':{'grounded':['a'],'constraints':rows}}}


class NativeAssemblyFaces(unittest.TestCase):
    def test_provenance_survives_dimension_edit(self):
        model=fixture();before=copy.deepcopy(model)
        solved,receipts=apply(model)
        self.assertEqual(model,before)
        self.assertEqual(receipts[0]['remaining_dof'],1)
        self.assertAlmostEqual(solved['features'][1]['tz'],24,places=6)
        self.assertAlmostEqual(rebuild(model).Volume(),math.pi*1500,places=5)
        model['features'][0]['document']['parameters']['height']['expression']='=25 mm'
        self.assertAlmostEqual(Assembly(model,rebuild).pose()['b'].BoundingBox().zmin,29,places=6)

    def test_wrong_surface_and_removed_provenance_rejected(self):
        model=fixture();rows=model['mechanical_relationships']['simultaneous']['constraints']
        old=copy.deepcopy(rows[1]['datum_a'])
        rows[1]['datum_a']=rows[0]['datum_a']
        with self.assertRaisesRegex(ValueError,'Planar mate requires'):rebuild(model)
        rows[1]['datum_a']=old
        model['features'][0]['document']['features'][0]['id']='new'
        model['features'][0]['document']['features'][1]['sketch']='new'
        with self.assertRaisesRegex(ValueError,'Native face reference changed'):rebuild(model)

    def test_nonprism_exact_reference_is_document_bound(self):
        model=fixture();d=model['features'][0]['document']
        d['features'].append({'id':'hole','type':'hole','plane':'XY','offset':20,'x':0,'y':0,'diameter':2,'depth':20,'hole_kind':'plain'})
        face=select(d,'PLANE',1)
        self.assertFalse(face['persistent'])
        rows=model['mechanical_relationships']['simultaneous']['constraints']
        rows[:]=[dict(kind='mate',a='a',b='b',datum_a=face['datum'],datum_b=rows[1]['datum_b'],offset_mm=2)]
        self.assertTrue(rebuild(model).isValid())
        d['features'][-1]['diameter']=3
        with self.assertRaisesRegex(ValueError,'document changed'):rebuild(model)
