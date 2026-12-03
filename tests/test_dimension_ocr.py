import io,unittest,shutil
from PIL import Image,ImageDraw,ImageFont
from ezcad.dimension_ocr import parse_annotation,candidates_from_tsv,inspect

class Dimensions(unittest.TestCase):
    def test_values(self):
        for text,mm in [('1 1/2 in',38.1),('1-1/2"',38.1),('1½ in',38.1),('3/8 in',9.525),('25.4 mm',25.4),('2.54 cm',25.4),('Ø 6 mm',6),('4X DIA 6 mm',6),('R .5 in',12.7)]:
            self.assertAlmostEqual(parse_annotation(text)['value_mm'],mm,places=8)
        self.assertEqual(parse_annotation('4X DIA 6 mm')['quantity'],4)
        self.assertEqual(parse_annotation('R .5 in')['kind'],'radius')
        self.assertEqual(parse_annotation('25.4 mm (1 in)')['status'],'candidate')
        self.assertEqual(parse_annotation('28 mm (1 in)')['status'],'dual_unit_disagreement')
        self.assertEqual(parse_annotation('12.5')['status'],'unit_unknown')
        for s in ('3/0 in','0 mm','12 x 4 mm','M8','12 +/- 0.1 mm','model 15 mm','1,000 mm'):
            self.assertIsNone(parse_annotation(s),s)
    def test_tsv(self):
        header='level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
        raw=header+'5\t1\t1\t1\t1\t1\t10\t20\t40\t10\t96\t25.4\n5\t1\t1\t1\t1\t2\t55\t20\t20\t10\t91\tmm\n5\t1\t2\t1\t1\t1\t10\t70\t30\t10\t98\t12\n'
        c=candidates_from_tsv(raw,100,100)
        self.assertEqual(len(c),2);self.assertEqual(c[0]['bbox_px'],[10,20,75,30]);self.assertEqual(c[0]['ocr_min_word_confidence'],91);self.assertEqual(c[1]['status'],'unit_unknown')
    @unittest.skipUnless(shutil.which('tesseract'),'Local Tesseract unavailable')
    def test_real_ocr(self):
        image=Image.new('RGB',(1000,560),'white');d=ImageDraw.Draw(image)
        font=ImageFont.load_default(size=48)
        for xy,t in [((50,30),'25.4 mm'),((50,190),'1.5 in'),((50,350),'12.5')]:d.text(xy,t,font=font,fill='black')
        b=io.BytesIO();image.save(b,format='PNG');raw=b.getvalue();r=inspect(raw)
        print(r)
        self.assertEqual(r['image_size_px'],[1000,560]);self.assertTrue(r['review_required'])
        values=[c['value_mm'] for c in r['candidates'] if c['value_mm'] is not None]
        self.assertTrue(any(abs(v-25.4)<1e-6 for v in values));self.assertTrue(any(abs(v-38.1)<1e-6 for v in values));self.assertTrue(any(c['status']=='unit_unknown' for c in r['candidates']))
        self.assertEqual(r['source_sha256'],__import__('hashlib').sha256(raw).hexdigest())
if __name__=='__main__':unittest.main()
