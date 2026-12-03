import base64,io,unittest
from PIL import Image
from ezcad.generation import execute

class ScaleAPI(unittest.TestCase):
    def test_reviewed_native_compile(self):
        b=io.BytesIO();Image.new('RGB',(2000,500),'white').save(b,format='PNG')
        source=base64.b64encode(b.getvalue()).decode()
        result=execute({'operation':'mechanical_scale_inference','source':source,'reviewed_planar_geometry':True,'anchors':[{'id':'reference','value':10,'unit':'in','endpoints_px':[[100,100],[1100,100]],'endpoint_error_px':.75}],'targets':[{'id':'length','endpoints_px':[[100,200],[1308.4237,200]],'endpoint_error_px':.75}]})
        proposal=result['measurements'][0]['measurement_proposal']
        self.assertEqual(proposal['value'],12.0625)
        def m(v):return {'value':v,'unit':'in','basis':'observed','note':'Reviewed synthetic dimension'}
        plan={'operation':'mechanical_assembly_plan','source':source,'reviewed':True,'measurements':{'width':proposal,'length':m(4),'height':m(.5),'zero':m(0)},'parts':[{'id':'plate','kind':'plate','dimensions':{'width':'width','length':'length','height':'height'}}],'instances':[{'id':'part','part':'plate','translation':['zero','zero','zero'],'rotation_deg':[0,0,0],'placement_basis':'observed','placement_note':'Reviewed origin'}]}
        compiled=execute(plan)
        self.assertEqual(compiled['native_solids'],1)
        self.assertAlmostEqual(compiled['bounds_mm'][0],306.3875,places=6)
        self.assertEqual(compiled['measurements']['width']['basis'],'inferred')
        self.assertEqual(compiled['source_sha256'],result['source_sha256'])
