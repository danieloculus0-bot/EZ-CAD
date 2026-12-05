import base64
import hashlib
import io
import unittest
from PIL import Image,ImageDraw
from ezcad.mechanical_segment import inspect
from ezcad.generation import execute


def fixture():
    im=Image.new('RGBA',(640,240),(255,255,255,0))
    d=ImageDraw.Draw(im)
    d.rectangle((20,20,160,80),fill='black')
    d.ellipse((200,20,280,100),fill='black')
    d.ellipse((320,20,420,120),fill='black')
    d.ellipse((347,47,393,93),fill=(255,255,255,0))
    d.polygon([(480,60),(500,25),(540,25),(560,60),(540,95),(500,95)],fill='black')
    d.rectangle((20,150,220,180),fill='black')
    d.rectangle((0,200,70,239),fill='black')
    buf=io.BytesIO();im.save(buf,format='PNG');return buf.getvalue()


class MechanicalSegmentation(unittest.TestCase):
    def test_silhouettes_via_api(self):
        raw=fixture()
        result=execute({'operation':'mechanical_component_candidates','source':base64.b64encode(raw).decode()})
        self.assertEqual(result['source_sha256'],hashlib.sha256(raw).hexdigest())
        self.assertEqual(result['foreground'],'alpha')
        self.assertEqual(len(result['regions']),6)
        by_class={r['outline_class']:r for r in result['regions'] if not r['clipped']}
        self.assertIn('cylinder',by_class['round_outline']['primitive_candidates'])
        self.assertIn('tube',by_class['annular_outline']['primitive_candidates'])
        self.assertIn('hex_fastener',by_class['hexagonal_outline']['primitive_candidates'])
        self.assertTrue(any('shaft_side_view' in r['primitive_candidates'] for r in result['regions']))
        self.assertTrue(all(not r['depth_known'] for r in result['regions']))
        self.assertEqual([r['primitive_candidates'] for r in result['regions'] if r['clipped']],[[]])
        self.assertNotIn('model',result)
        self.assertEqual(result,inspect(raw))

    def test_connected_silhouettes_not_invented_as_parts(self):
        im=Image.new('RGB',(240,160),'white');d=ImageDraw.Draw(im)
        d.rectangle((20,30,110,100),fill='black')
        d.rectangle((110,50,200,120),fill='black')
        buf=io.BytesIO();im.save(buf,format='PNG')
        result=inspect(buf.getvalue())
        self.assertEqual(len(result['regions']),1)
        self.assertEqual(result['regions'][0]['outline_class'],'unclassified')
        self.assertEqual(result['regions'][0]['primitive_candidates'],[])
        with self.assertRaises(ValueError):inspect(buf.getvalue(),foreground='alpha')

    def test_equal_brightness_color_parts_through_api(self):
        im=Image.new('RGB',(320,180),(0,130,0))
        d=ImageDraw.Draw(im)
        d.rectangle((20,20,120,80),fill=(255,0,0))
        d.ellipse((180,30,250,100),fill=(255,0,0))
        buf=io.BytesIO();im.save(buf,format='PNG')
        raw=buf.getvalue()
        out=execute({'operation':'mechanical_component_candidates','source':base64.b64encode(raw).decode()})
        self.assertEqual(out['foreground'],'color')
        self.assertEqual(out['background_rgb'],[0.,130.,0.])
        self.assertEqual([r['outline_class'] for r in out['regions']],['rectangular_outline','round_outline'])
        self.assertTrue(all(r['review_required'] and not r['depth_known'] for r in out['regions']))
        with self.assertRaises(ValueError):inspect(raw,foreground='dark',threshold=76)
