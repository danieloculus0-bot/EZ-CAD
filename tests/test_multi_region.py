import copy
import json
import tempfile
import unittest
from pathlib import Path
import cadquery as cq
from ezcad.kernel import rebuild, export_model
from ezcad.regions import validate_regions

def square(x,y,size):
    return [[x,y],[x+size,y],[x+size,y+size],[x,y+size]]

def model(ids):
    return {'version':1,'units':'in','features':[
        {'id':'s','type':'sketch','kind':'regions','plane':'XY','offset':0,'regions':[
            {'id':'frame','outer':square(0,0,20),'holes':[square(5,5,10)]},
            {'id':'island','outer':square(7,7,3)},
            {'id':'other','outer':square(30,0,8)}]},
        {'id':'e','type':'extrude','sketch':'s','distance':5,'region_ids':ids}]}

class MultiRegion(unittest.TestCase):
    def test_selected_regions_and_internal_island(self):
        for ids,volume,count in [(['frame'],1500,1),(['island'],45,1),(['other'],320,1),(['frame','island','other'],1865,3)]:
            with self.subTest(ids=ids):
                shape=rebuild(model(ids))
                self.assertTrue(shape.isValid())
                self.assertAlmostEqual(shape.Volume(),volume,places=5)
                self.assertEqual(len(shape.Solids()),count)

    def test_reorder_reopen_and_step(self):
        m=model(['island','other'])
        m['features'][0]['regions'].reverse()
        m=json.loads(json.dumps(m))
        self.assertAlmostEqual(rebuild(m).Volume(),365,places=5)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'regions.step'
            export_model(m,path,'STEP')
            self.assertAlmostEqual(cq.importers.importStep(str(path)).val().Volume(),365,places=5)
        m['features'][0]['regions']=[r for r in m['features'][0]['regions'] if r['id']!='island']
        with self.assertRaisesRegex(ValueError,'Selected region is missing'):
            rebuild(m)

    def test_invalid_selection_and_touching(self):
        for ids in ([],['frame','frame'],['missing'],None):
            with self.assertRaises(ValueError):rebuild(model(ids))
        for origin in ((20,0),(19,0)):
            m=model(['frame'])
            m['features'][0]['regions'][2]['outer']=square(*origin,8)
            with self.assertRaisesRegex(ValueError,'overlap or touch'):rebuild(m)

    def test_cut_selected_only(self):
        m=model(['island','other'])
        s={'id':'base','type':'sketch','kind':'rectangle','plane':'XY','x':20,'y':10,'w':60,'h':40}
        m['features'][:0]=[s,{'id':'plate','type':'extrude','sketch':'base','distance':5}]
        m['features'][-1]['operation']='cut'
        self.assertAlmostEqual(rebuild(m).Volume(),12000-365,places=5)

    def extent_fixture(self, offset=0):
        m={'version':1,'units':'in','features':[
            {'id':'base','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':40,'h':20},
            {'id':'plate','type':'extrude','sketch':'base','distance':10},
            {'id':'holes','type':'sketch','kind':'regions','plane':'XY','offset':offset,'regions':[
                {'id':'left','outer':square(-15,-2,4)},
                {'id':'right','outer':square(7,-2,4)},
                {'id':'unused','outer':square(-2,-2,4)}]}]}
        return m

    def test_through_all_selected_regions_survive_thickness_edits(self):
        for direction,offset in [('forward',0),('reverse',20),('both',5)]:
            with self.subTest(direction=direction):
                m=self.extent_fixture(offset)
                m['features'].append({'id':'cut','type':'extrude','sketch':'holes',
                    'operation':'cut','extent':'through_all','direction':direction,
                    'region_ids':['left','right']})
                for thickness in (10,16):
                    m['features'][1]['distance']=thickness
                    reopened=json.loads(json.dumps(m))
                    shape=rebuild(reopened)
                    self.assertTrue(shape.isValid())
                    self.assertEqual(len(shape.Solids()),1)
                    self.assertAlmostEqual(shape.Volume(),(800-32)*thickness,places=5)
                    for z in (.1,thickness-.1):
                        self.assertFalse(shape.isInside(cq.Vector(-13,0,z),1e-6))
                        self.assertFalse(shape.isInside(cq.Vector(9,0,z),1e-6))
                        self.assertTrue(shape.isInside(cq.Vector(0,0,z),1e-6))

    def test_to_face_tracks_native_parallel_cap(self):
        from ezcad.kernel import preview
        m=self.extent_fixture()
        cap=next(f['ref'] for f in preview(m)['face_meshes']
                 if f['ref']['topology']['role']==['mid','mid','max'])
        m['features'].append({'id':'cut','type':'extrude','sketch':'holes',
            'operation':'cut','extent':'to_face','termination_face':cap,
            'region_ids':['left','right']})
        for thickness in (10,18):
            m['features'][1]['distance']=thickness
            shape=rebuild(json.loads(json.dumps(m)))
            self.assertTrue(shape.isValid())
            self.assertAlmostEqual(shape.Volume(),768*thickness,places=5)
        # The opposite cap lies on the profile plane; it is not an extent.
        m=self.extent_fixture()
        bottom=next(f['ref'] for f in preview(m)['face_meshes']
                    if f['ref']['topology']['role']==['mid','mid','min'])
        m['features'].append({'id':'cut','type':'extrude','sketch':'holes',
            'operation':'cut','extent':'to_face','termination_face':bottom,
            'region_ids':['left','right']})
        with self.assertRaisesRegex(ValueError,'lies on the sketch plane'):
            rebuild(m)

    def test_termination_validation_and_multiregion_taper(self):
        for fields,message in [
            ({'operation':'join','extent':'through_all'},'cuts only'),
            ({'operation':'cut','extent':'through_all','direction':'sideways'},'Unknown Through All direction'),
            ({'operation':'join','extent':'symmetric','distance':3,'taper':5},'one-sided distance only'),
        ]:
            with self.subTest(fields=fields):
                m=self.extent_fixture()
                m['features'].append({'id':'e','type':'extrude','sketch':'holes',
                    'region_ids':['left','right'],**fields})
                with self.assertRaisesRegex(ValueError,message):
                    rebuild(m)

    def test_signed_tapered_closed_regions(self):
        import math
        for distance in (10,-10):
            for angle in (5,-5):
                with self.subTest(distance=distance,angle=angle):
                    m=model(['other'])
                    m['features'][0]['regions']=[
                        {'id':'other','outer':square(0,0,20)},
                        {'id':'second','outer':square(40,0,20)}]
                    m['features'][1].update(distance=distance,taper=angle,region_ids=['other','second'])
                    height=abs(distance)
                    end=20-2*height*math.tan(math.radians(angle))
                    expected=2*height*(400+20*end+end*end)/3
                    # OCCT's outward draft uses circular joins at convex corners.
                    if angle<0:
                        delta=height*math.tan(math.radians(angle))
                        expected-=2*(4-math.pi)*delta*delta*height/3
                    shape=rebuild(m)
                    self.assertTrue(shape.isValid())
                    self.assertEqual(len(shape.Solids()),2)
                    self.assertAlmostEqual(shape.Volume(),expected,places=5)
        m=model(['frame'])
        m['features'][1]['taper']=5
        with self.assertRaisesRegex(ValueError,'inner loops'):
            rebuild(m)
