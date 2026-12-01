import io
import unittest
from PIL import Image
from ezcad.photo_prepare import prepare, auto_prepare, sha

def png(im):
    b=io.BytesIO();im.save(b,format='PNG');return b.getvalue()

class PhotoPreparation(unittest.TestCase):
    def test_alpha_and_gray_background(self):
        im=Image.new('RGBA',(120,80),(250,0,0,0))
        im.paste((10,100,200,255),(30,20,90,60))
        raw=png(im)
        data,r=prepare(raw)
        self.assertEqual(r['foreground_bounds_px'],[30,20,90,60])
        self.assertEqual(r['source_sha256'],sha(raw))
        self.assertEqual(r['prepared_sha256'],sha(data))
        self.assertEqual(prepare(raw)[0],data)
        out=Image.open(io.BytesIO(data))
        self.assertEqual(out.mode,'RGB')
        self.assertEqual(out.size,(512,512))
        self.assertEqual(out.getpixel((0,0)),(128,128,128))
        self.assertEqual(out.getpixel((256,256)),(10,100,200))
    def test_mask_and_aspect(self):
        raw=png(Image.new('RGB',(120,80),'red'))
        mask=Image.new('L',(120,80),0);mask.paste(255,(20,10,80,70))
        _,r=prepare(raw,mode='mask',mask=png(mask))
        self.assertEqual(r['foreground_bounds_px'],[20,10,80,70])
        with self.assertRaises(ValueError):prepare(raw,mode='mask',mask=png(Image.new('L',(3,3))))
    def test_no_invented_mask(self):
        raw=png(Image.new('RGB',(80,80),'white'))
        with self.assertRaisesRegex(ValueError,'No transparent'):prepare(raw)
        self.assertEqual(prepare(raw,mode='framed')[1]['foreground_bounds_px'],[0,0,80,80])
        with self.assertRaisesRegex(ValueError,'No visible'):prepare(png(Image.new('RGBA',(80,80),(0,0,0,0))))

    def test_auto_uses_embedded_alpha_without_engine(self):
        image=Image.new('RGBA',(80,80),(0,0,0,0))
        image.paste((220,110,10,255),(10,10,70,70))
        raw=png(image)
        data,receipt=auto_prepare(raw,None)
        self.assertEqual(data,prepare(raw)[0])
        self.assertEqual(receipt['mask_source'],'embedded_alpha')
        self.assertEqual(receipt['requested_mode'],'auto')
        with self.assertRaisesRegex(ValueError,'configured TripoSR'):
            auto_prepare(png(Image.new('RGB',(80,80),'white')),None)

    def test_preview_api_receipt(self):
        import base64
        from ezcad.generation import execute
        raw=png(Image.new('RGB',(80,60),'blue'))
        result=execute({'operation':'photo_prepare','source':base64.b64encode(raw).decode(),'preparation':'framed'})
        self.assertEqual(result['preparation']['source_sha256'],sha(raw))
        self.assertEqual(result['preparation']['prepared_sha256'],sha(base64.b64decode(result['png'])))
