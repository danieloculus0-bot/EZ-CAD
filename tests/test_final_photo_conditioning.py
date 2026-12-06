import io
import unittest
from PIL import Image
from ezcad.photo_conditioning import prepare_photo_input
class FinalPhotoConditioning(unittest.TestCase):
    def test_uniform_alpha_does_not_bypass_segmentation(self):
        raw=io.BytesIO();Image.new('RGBA',(80,64),(30,90,180,128)).save(raw,format='PNG')
        data,receipt=prepare_photo_input(raw.getvalue())
        self.assertTrue(receipt['requires_background_removal'])
        self.assertTrue(receipt['alpha_does_not_separate_foreground'])
        with Image.open(io.BytesIO(data)) as im:self.assertEqual(im.mode,'RGB')
    def test_explicit_mask_is_retained(self):
        im=Image.new('RGBA',(80,64),(0,0,0,0));im.paste((30,90,180,255),(15,15,60,50))
        b=io.BytesIO();im.save(b,format='PNG')
        _,receipt=prepare_photo_input(b.getvalue())
        self.assertFalse(receipt['requires_background_removal'])
        self.assertEqual(receipt['method'],'supplied_alpha_on_gray')
