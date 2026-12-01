import json, tempfile, unittest, subprocess, sys
from pathlib import Path
from ezcad.agent import execute

def block():return {'version':1,'features':[{'id':'s','type':'sketch','kind':'rectangle','x':0,'y':0,'w':20,'h':10},{'id':'e','type':'extrude','sketch':'s','distance':5}]}
def req(op='inspect',**kw):return {'version':1,'operation':op,'model':block(),**kw}
class Agent(unittest.TestCase):
    def test_inspect(self):
        r=execute(req());self.assertAlmostEqual(r['properties']['volume_mm3'],1000);self.assertEqual(len(r['document_sha256']),64);self.assertTrue(r['properties']['valid'])
    def test_verify(self):
        self.assertTrue(execute(req('verify',expect={'bounds_mm':{'value':[20,10,5]}}))['passed'])
        self.assertFalse(execute(req('verify',expect={'volume_mm3':{'value':900}}))['passed'])
    def test_interference(self):
        model={'version':1,'features':[{'id':'a','type':'component','document':block()},{'id':'b','type':'component','document':block(),'tx':10}]}
        r=execute(req('interference',model=model));self.assertAlmostEqual(r['interferences'][0]['volume_mm3'],500);self.assertFalse(r['passed'])
        model['features'][1]['tx']=20;self.assertTrue(execute(req('interference',model=model))['passed'])
    def test_export(self):
        with tempfile.TemporaryDirectory() as d:
            a=execute(req('export',format='STEP'),d)['artifact'];self.assertGreater(a['bytes'],100);self.assertTrue(Path(a['path']).is_file())
    def test_reject(self):
        for r in [req('verify'),req('bogus'),req('export',format='../../x'),req('verify',expect={'volume_mm3':{'value':1000,'tolerance':-1}})]:
            with self.assertRaises(ValueError):execute(r)
    def test_cli(self):
        r=subprocess.run([sys.executable,'-m','ezcad.agent'],input=json.dumps(req('verify',expect={'volume_mm3':{'value':900}})),text=True,capture_output=True);self.assertEqual(r.returncode,2);self.assertFalse(json.loads(r.stdout)['passed'])
