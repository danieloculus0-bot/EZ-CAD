import copy
import unittest
import math
from ezcad.kernel import rebuild
from ezcad.sketch_reference import catalog
from ezcad.motion import Assembly

def master():
    return {'id':'s','name':'Master','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':20,'h':30}

def doc():
    return {'version':1,'features':[master(),{'id':'e','type':'extrude','sketch':'s','distance':10}]}

class SketchReferences(unittest.TestCase):
    def test_projected_center_regenerates(self):
        d=doc()
        f={'id':'b','type':'sketch','kind':'circle','plane':'XY','offset':10,'x':0,'y':0,'r':2}
        data=catalog(d,f)
        ref=next(c['ref'] for c in data['candidates'] if c['ref'].get('id')=='s' and c['ref']['entity']==0)
        f.update(projected=[ref],center_reference={'source':'projected','ref':0,'anchor':0})
        d['features'].append(f)
        results={};rebuild(d,sketch_results=results)
        self.assertEqual([results['b']['x'],results['b']['y']],[-10,-15])
        d['features'][0]['w']=40;results={};rebuild(d,sketch_results=results)
        self.assertEqual([results['b']['x'],results['b']['y']],[-20,-15])
        d['features'][0]['suppressed']=True
        with self.assertRaises(ValueError):rebuild(d)

    def test_linked_profile_extrusion_follows_source(self):
        d=doc()
        d['features'] += [
            {'id':'p','type':'sketch','kind':'rectangle','plane':'XY','offset':10,'profile_source':{'id':'s','kind':'rectangle'}},
            {'id':'extra','type':'extrude','sketch':'p','distance':5}]
        self.assertAlmostEqual(rebuild(d).Volume(),9000)
        d['features'][0]['w']=40
        self.assertAlmostEqual(rebuild(d).Volume(),18000)

    def test_construction_is_not_profile(self):
        d=doc();d['features'][0]['construction']=[{'a':[0,0],'b':[100,100]}]
        self.assertAlmostEqual(rebuild(d).Volume(),6000)
        d['features'].append({'id':'ref','type':'sketch','kind':'reference','construction':[{'a':[0,0],'b':[50,50]}]})
        self.assertAlmostEqual(rebuild(d).Volume(),6000)
        d['features'].append({'id':'bad','type':'extrude','sketch':'ref','distance':4})
        with self.assertRaisesRegex(ValueError,'no solid profile'):rebuild(d)

    def test_solid_edge_projection(self):
        d=doc();f={'id':'b','type':'sketch','kind':'reference','plane':'XY','offset':10}
        data=catalog(d,f)
        ref=next(c['ref'] for c in data['candidates'] if c['ref']['source']=='solid')
        f['projected']=[ref];d['features'].append(f)
        self.assertEqual(len(catalog(d,f)['projected']),1)
        self.assertAlmostEqual(rebuild(d).Volume(),6000)

    def test_reference_polygon_constraint(self):
        d=doc()
        f={'id':'b','type':'sketch','kind':'polygon','plane':'XY','offset':10,'points':[[0,0],[4,0],[4,4],[0,4]],
           'construction':[{'a':[2,3],'b':[8,3]}],
           'constraints':[{'type':'reference_point','source':'construction','ref':0,'anchor':0,'i':0}]}
        d['features'].append(f)
        results={};rebuild(d,sketch_results=results)
        self.assertAlmostEqual(results['b']['points'][0][0],2)
        self.assertAlmostEqual(results['b']['points'][0][1],3)

class ComponentPatterns(unittest.TestCase):
    def assembly(self):
        return {'version':1,'features':[{'id':'seed','type':'component','document':doc()},
        {'id':'pattern','type':'component_pattern','source':'seed','kind':'rectangular','axis':'X','count':3,'spacing':40,'axis2':'Y','count2':2,'spacing2':50}]}
    def test_rectangular_and_source_edit(self):
        d=self.assembly();a=Assembly(d,rebuild);p=a.pose()
        self.assertEqual(len(p),6);self.assertAlmostEqual(a.compound().Volume(),36000)
        self.assertAlmostEqual(p['pattern:2:1'].Center().x,80)
        self.assertAlmostEqual(p['pattern:2:1'].Center().y,50)
        d['features'][0]['document']['features'][0]['w']=24
        self.assertAlmostEqual(rebuild(d).Volume(),43200)

    def test_circular(self):
        d=self.assembly();d['features'][0]['tx']=50
        d['features'][1].update(kind='circular',axis='Z',angle=360,count=4,center=[0,0,0])
        p=Assembly(d,rebuild).pose()
        self.assertEqual(len(p),4)
        self.assertAlmostEqual(p['pattern:1'].Center().y,50,places=6)
        self.assertAlmostEqual(p['pattern:2'].Center().x,-50,places=6)

if __name__=='__main__':unittest.main()
