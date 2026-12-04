"""Actual native four-bar geometry and transactional sampled drive regression."""
import math
import unittest
from copy import deepcopy
from ezcad.assembly_mates import faces
from ezcad.closed_loop import solve_loop
from ezcad.loop_drive import drive,info
from ezcad.kernel import rebuild

def link(span,z,ident,tx=0,ty=0,rz=0):
    doc={'version':1,'features':[
        {'id':'s','type':'sketch','kind':'rectangle','plane':'XY','x':span/2,'y':0,'w':span+6,'h':6},
        {'id':'e','type':'extrude','sketch':'s','distance':2},
        {'id':'h0','type':'hole','plane':'XY','x':0,'y':0,'offset':2,'diameter':2,'depth':2},
        {'id':'h1','type':'hole','plane':'XY','x':span,'y':0,'offset':2,'diameter':2,'depth':2}]}
    return {'id':ident,'type':'component','document':doc,'tx':tx,'ty':ty,'tz':z,'rz':rz}

def fixture():
    m={'version':1,'features':[link(40,0,'ground'),link(20,2,'a',rz=60),
          link(40,4,'b',tx=10,ty=20*math.sin(math.pi/3)),link(20,2,'c',tx=40,rz=60)]}
    rows={f['id']:faces(m,f['id'])['faces'] for f in m['features']}
    def cyl(ident,x):
        matches=[r for r in rows[ident] if r['geometry']['kind']=='cylinder' and abs(r['geometry']['point'][0]-x)<1e-6]
        if len(matches)!=1:raise AssertionError('Expected unique native cylinder')
        return matches[0]['reference']
    def top(ident):
        return next(r['reference'] for r in rows[ident] if r['geometry']['kind']=='plane' and r['geometry']['axis'][2]>.99)
    specs=[{'kind':'coaxial','moving_id':i,'moving_ref':cyl(i,x),'fixed_id':j,'fixed_ref':cyl(j,y)}
           for i,x,j,y in [('a',0,'ground',0),('b',0,'a',20),('c',20,'b',40),('c',0,'ground',40)]]
    specs.extend({'kind':'offset','moving_id':i,'moving_ref':top(i),'fixed_id':'ground',
                  'fixed_ref':top('ground'),'offset_mm':z} for i,z in [('a',2),('b',4),('c',2)])
    return m,specs

class NativeDrivenLoop(unittest.TestCase):
    def test_drive_and_rollback(self):
        m,specs=fixture()
        r=solve_loop(m,['ground'],specs,True)
        self.assertTrue(r['passed']);self.assertIsNotNone(r['model'])
        self.assertEqual(r['remaining_dof'],1)
        m=r['model'];old=deepcopy(m)
        candidate=next(x for x in info(m)['drivers'] if x['moving_id']=='a')
        index=candidate['mate_index']
        r=drive(m,index,'rotate',10)
        self.assertTrue(r['passed'],r.get('reason'))
        self.assertEqual(r['sample_count'],3)
        self.assertTrue(r['collision_verified_at_samples'])
        self.assertEqual(m,old)
        self.assertEqual(r['model']['closed_loop'],m['closed_loop'])
        self.assertEqual(len(rebuild(r['model']).Solids()),4)
        self.assertAlmostEqual(abs(r['model']['features'][1]['rz']-m['features'][1]['rz']),10,places=5)
        bad=drive(m,index,'slide',2)
        self.assertFalse(bad['passed']);self.assertIsNone(bad['model'])
        self.assertEqual(m,old)
