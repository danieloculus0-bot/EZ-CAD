import base64
import tempfile
import unittest
from pathlib import Path
import cadquery as cq
from ezcad.interchange import execute
from ezcad.motion import Assembly
from ezcad.kernel import rebuild
from ezcad.drawing_bom import assembly_bom

class StepAssemblyPatterns(unittest.TestCase):
    def test_nested_step(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.step'
            part=cq.Workplane('XY').box(2,3,4)
            sub=cq.Assembly(name='sub')
            sub.add(part,name='first',loc=cq.Location((10,0,0)))
            sub.add(part,name='second',loc=cq.Location((20,0,0)))
            root=cq.Assembly(name='root')
            root.add(sub,name='sub1',loc=cq.Location((0,30,0)))
            root.add(part,name='base')
            root.export(str(p))
            data=execute({'format':'step','source':base64.b64encode(p.read_bytes()).decode()})
            model=data['model']
            self.assertEqual(len(model['features']),3)
            self.assertTrue(any(len(f['source_path'])==3 for f in model['features']))
            posed=Assembly(model,rebuild).pose()
            centers=sorted(tuple(round(v,5) for v in s.Center().toTuple()) for s in posed.values())
            self.assertEqual(centers,[(0,0,0),(10,30,0),(20,30,0)])
            self.assertEqual(sum(r['quantity'] for r in assembly_bom(model)['rows']),3)
            model['step_assembly']['source_sha256']='wrong'
            with self.assertRaisesRegex(ValueError,'checksum'):rebuild(model)

    def test_patterns_follow_motion_and_bom(self):
        part={'version':1,'units':'in','features':[{'id':'s','type':'sketch','plane':'XY','kind':'rectangle','x':0,'y':0,'w':2,'h':2},{'id':'e','type':'extrude','sketch':'s','distance':2,'operation':'join'}]}
        root={'id':'root','type':'component','document':part,'tx':-20}
        seed={'id':'seed','type':'component','document':part,'parent':'root','joint':{'kind':'slider','axis':[1,0,0],'min':0,'max':100,'value':0}}
        model={'version':1,'units':'in','features':[root,seed],'component_patterns':[{'id':'p','source':'seed','kind':'rectangular','axis':'X','count':3,'spacing':10}]}
        assembly=Assembly(model,rebuild)
        self.assertEqual(set(assembly.pose()),{'root','seed','p:1:0','p:2:0'})
        self.assertAlmostEqual(assembly.pose({'seed':5})['p:2:0'].Center().x-assembly.pose({'seed':0})['p:2:0'].Center().x,5)
        self.assertEqual(sorted(r['quantity'] for r in assembly_bom(model)['rows']),[1,3])
        model['component_patterns'][0].update(kind='circular',axis='Z',count=4,angle=360,center=[5,0,0])
        self.assertEqual(len(Assembly(model,rebuild).pose()),5)
        self.assertEqual(sorted(r['quantity'] for r in assembly_bom(model)['rows']),[1,4])
