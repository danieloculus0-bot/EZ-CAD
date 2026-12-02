import unittest
from ezcad.agent import execute,document_digest
from ezcad.parameters import resolve_document
from ezcad.kernel import rebuild

def model():
    return {'version':1,'display_units':'in','features':[
        {'id':'s','type':'sketch','kind':'rectangle','x':0,'y':0,'w':25.4,'h':25.4},
        {'id':'e','type':'extrude','sketch':'s','distance':25.4}],
        'parameters':{'Width':{'unit':'in','equation':'1 in'},
        'd0':{'feature':'s','field':'w','unit':'in','equation':'=Width'},
        'd1':{'feature':'e','field':'distance','unit':'in','equation':'=d0/2'}}}

class Terminal(unittest.TestCase):
    def test_equations(self):
        m=model();d,v=resolve_document(m)
        self.assertAlmostEqual(v['d1'],12.7)
        self.assertAlmostEqual(rebuild(d).Volume(),25.4**3/2)
        self.assertEqual(m['features'][1]['distance'],25.4)
    def test_edit_candidate(self):
        m=model();sha=document_digest(m)
        r=execute({'version':1,'operation':'edit_model','model':m,'expected_sha256':sha,
                   'changes':[{'command':'set_parameter','name':'Width','equation':'2 in'}]})
        self.assertAlmostEqual(r['properties']['volume'],2*25.4**3)
        self.assertFalse(r['committed'])
        self.assertEqual(document_digest(m),sha)
        self.assertNotEqual(r['document_sha256'],sha)
    def test_stale_and_cycle(self):
        m=model();q={'version':1,'operation':'edit_model','model':m,'expected_sha256':'wrong',
                     'changes':[{'command':'set_parameter','name':'Width','equation':'=d1'}]}
        with self.assertRaisesRegex(ValueError,'revision'):execute(q)
        q['expected_sha256']=document_digest(m)
        with self.assertRaisesRegex(ValueError,'Circular'):execute(q)
    def test_capabilities(self):
        self.assertIn('edit_model',execute({'version':1,'operation':'capabilities'})['operations'])
    def test_reject_code_and_units(self):
        for equation in ('__import__("os")','2 deg'):
            m=model();m['parameters']['Width']['equation']=equation
            with self.assertRaises(ValueError):resolve_document(m)

if __name__=='__main__':unittest.main()
