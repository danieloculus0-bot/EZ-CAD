import base64
import io
import unittest
from openpyxl import load_workbook
from ezcad.workspaces import execute
from ezcad.agent import document_digest

class ManufacturingWorkspaces(unittest.TestCase):
    def test_bundled_fair_workbook(self):
        rows=[{'reference_location':'A2','raw_text':'1.000 +/- .005','type':'LINEAR',
               'nominal':1,'lsl':.995,'usl':1.005,'limits_confirmed':True,'tooling':'CALIPER'} for _ in range(26)]
        result=execute({'operation':'fair_report','rows':rows,'reviewed':True})
        self.assertEqual(result['count'],26)
        self.assertFalse(result['actuals_entered'])
        wb=load_workbook(io.BytesIO(base64.b64decode(result['xlsx'])),data_only=False)
        try:
            self.assertIn('FAI FORM 2',wb.sheetnames)
            self.assertEqual(wb['FAI FORM']['A24'].value,1)
            self.assertEqual(wb['FAI FORM 2']['A24'].value,26)
            self.assertIsNone(wb['FAI FORM']['J24'].value)
        finally:wb.close()

    def test_unreviewed_rejected(self):
        with self.assertRaises(ValueError):execute({'operation':'fair_report','rows':[{}]})

    def test_native_cam_facing(self):
        doc={'version':1,'features':[{'id':'s','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':80,'h':50},
                 {'id':'e','type':'extrude','sketch':'s','distance':12}]}
        req={'operation':'cam_face','model':doc,'setup':{'width_mm':86,'height_mm':56,'facing_allowance_mm':1},'tool':{}}
        result=execute(req)
        self.assertEqual(result['source_sha256'],document_digest(doc))
        self.assertFalse(result['machine_verified'])
        self.assertGreater(result['stock']['target_coverage'],.99)
        self.assertEqual(result['bounds_mm'],[80,50,12])
        req['setup']['width_mm']=40
        with self.assertRaises(ValueError):execute(req)

if __name__=='__main__':unittest.main()
