
import copy
import importlib.util
import io
import unittest
from xml.etree import ElementTree as ET
import ezdxf
from ezcad.drawing_export import execute
from ezcad.drawing_vector_export import drawing_dxf
from test_drawing_native_export import model


class DrawingVectorExportTests(unittest.TestCase):
    def request(self, sheet='A'):
        return {'model':model(),'drawing':{'sheet':sheet,'scale':1,'display_mode':'hidden',
            'title':'SYNTHETIC PART','dimensions':[dict(id='width',axis='X',plus=.005,minus=.002),
             dict(id='height',axis='Z',notation='stacked',plus=.003,minus=.003)],
            'annotations':[dict(id='g',kind='frame',characteristic='position',tolerance=.01,at=[3,.35])]}}
    def test_dxf_readback(self):
        for sheet in ('A','B'):
            request=self.request(sheet)
            original=copy.deepcopy(request)
            payload,mime,name=execute(dict(request,format='ANSI_'+sheet+'_DXF'))
            self.assertEqual((mime,name),('application/dxf','drawing-ansi-'+sheet.lower()+'.dxf'))
            doc=ezdxf.read(io.StringIO(payload.decode('utf-8')))
            self.assertEqual(doc.units,1)
            self.assertFalse(doc.audit().errors)
            msp=doc.modelspace()
            for layer in ('VISIBLE','HIDDEN','DIMENSIONS','GDT','TITLE_BLOCK','SHEET'):
                self.assertTrue(msp.query('*[layer=="'+layer+'"]'),layer)
            texts=[e.dxf.text for e in msp.query('TEXT')]
            self.assertIn('SYNTHETIC PART',texts)
            self.assertIn('1.000 +0.005/-0.002',texts)
            self.assertTrue(any(abs(e.dxf.rotation-90)<1e-6 for e in msp.query('TEXT[layer=="DIMENSIONS"]')))
            self.assertEqual(doc.layers.get('HIDDEN').dxf.linetype,'EZ_HIDDEN')
            border=msp.query('LWPOLYLINE[layer=="SHEET"]').first
            xy=list(border.get_points('xy'))
            self.assertAlmostEqual(max(x for x,y in xy)-min(x for x,y in xy),(11 if sheet=='A' else 17)-.5)
            self.assertEqual(request,original)

    @unittest.skipUnless(importlib.util.find_spec('pymupdf'), 'Bundled PDF engine unavailable')
    def test_pdf_readback(self):
        import pymupdf
        for sheet, size in [('A',(792,612)),('B',(1224,792))]:
            payload,mime,name=execute(dict(self.request(sheet),format='ANSI_'+sheet+'_PDF'))
            self.assertEqual((mime,name),('application/pdf','drawing-ansi-'+sheet.lower()+'.pdf'))
            with pymupdf.open(stream=payload,filetype='pdf') as doc:
                self.assertEqual(len(doc),1)
                page=doc[0]
                self.assertEqual((page.rect.width,page.rect.height),size)
                self.assertIn('SYNTHETIC PART',page.get_text())
                self.assertTrue(page.get_drawings())
                self.assertFalse(page.get_images())
                pix=page.get_pixmap()
                self.assertEqual((pix.width,pix.height),size)

    def test_dxf_embedded_image_rejected(self):
        result={'sheet':'A','svg':'<svg xmlns="http://www.w3.org/2000/svg"><image href="data:image/png;base64,AA"/></svg>'}
        with self.assertRaisesRegex(ValueError,'raster logo'):
            drawing_dxf(result)

    def test_dwg_and_wrong_sheet_rejected(self):
        for fmt in ('DWG','ANSI_B_DXF','ANSI_B_PDF'):
            with self.assertRaises(ValueError):
                execute(dict(self.request(),format=fmt))
