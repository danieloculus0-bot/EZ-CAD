"""Foreground framing regressions; no neural-weight quality claim."""
import io
import hashlib
import unittest
from PIL import Image, ImageDraw
from ezcad.photo_conditioning import prepare_photo_input


def encode(im):
    buf=io.BytesIO();im.save(buf,format='PNG');return buf.getvalue()


class AlphaFraming(unittest.TestCase):
    def test_faint_remote_pixels_do_not_shrink_object(self):
        im=Image.new('RGBA',(1000,1000))
        draw=ImageDraw.Draw(im)
        draw.rectangle((400,350,599,649),fill=(240,20,20,255))
        im.putpixel((0,0),(255,255,255,1))
        im.putpixel((999,999),(255,255,255,1))
        raw=encode(im)
        result,receipt=prepare_photo_input(raw)
        self.assertTrue(receipt['alpha_faint_extent_trimmed'])
        self.assertEqual(receipt['alpha_original_bounds_px'],[0,0,1000,1000])
        self.assertEqual(receipt['alpha_core_bounds_px'],[400,350,600,650])
        self.assertEqual(receipt['source_sha256'],hashlib.sha256(raw).hexdigest())
        with Image.open(io.BytesIO(result)) as prepared:
            import numpy as np
            pixels=np.asarray(prepared)
            red=(pixels[:,:,0]>200)&(pixels[:,:,1]<40)
            rows=np.flatnonzero(red.any(axis=1))
            self.assertGreater((rows[-1]-rows[0]+1)/prepared.height,.8)
            self.assertEqual(prepared.width,prepared.height)
        self.assertEqual(raw,encode(im))

    def test_visible_detached_components_and_faint_subject_survive(self):
        im=Image.new('RGBA',(400,300))
        draw=ImageDraw.Draw(im)
        draw.rectangle((30,80,150,220),fill=(220,20,20,100))
        draw.rectangle((300,100,320,120),fill=(220,20,20,30))
        _,r=prepare_photo_input(encode(im))
        self.assertEqual(r['alpha_core_bounds_px'],[30,80,321,221])
        self.assertFalse(r['alpha_faint_extent_trimmed'])
        im=Image.new('RGBA',(100,100))
        ImageDraw.Draw(im).rectangle((20,20,70,80),fill=(220,20,20,8))
        _,r=prepare_photo_input(encode(im))
        self.assertEqual(r['alpha_core_bounds_px'],[20,20,71,81])

    def test_empty_alpha_rejected(self):
        with self.assertRaisesRegex(ValueError,'no visible foreground'):
            prepare_photo_input(encode(Image.new('RGBA',(80,80))))
