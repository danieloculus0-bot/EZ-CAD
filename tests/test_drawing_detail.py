import unittest
from ezcad.drawing_detail import clip_paths, validate_detail, draw_detail


class DetailTests(unittest.TestCase):
    def test_clip_crossings_and_gaps(self):
        paths = [[(-3,0),(3,0)], [(0,-3),(0,3)], [(-3,2),(3,2)], [(2,0),(3,0)]]
        self.assertEqual(clip_paths(paths,(0,0),1), [[(-1,0),(1,0)],[(0,-1),(0,1)]])
        self.assertEqual(clip_paths([[(10,20),(13,20)]],(10,20),1), [[(10,20),(11,20)]])

    def test_scale_and_modes(self):
        spec = validate_detail(dict(view='TOP',center_in=[0,0],radius_in=.25,scale=2))
        projected = {'TOP': ([ [(-20,0),(20,0)] ], [ [(0,-20),(0,20)] ], (-20,-20),(20,20))}
        transforms = {'TOP': lambda p:(2+p[0]/25.4,2-p[1]/25.4)}
        slots = {'TOP':(0,0,4,4),'ISO':(4,0,3,3)}
        for mode in ('visible','hidden','wireframe'):
            elements=[]
            draw_detail(lambda tag,**attrs:elements.append((tag,attrs)),lambda *a,**k:None,
                        spec,projected,transforms,slots,1,mode)
            circles = [a for tag,a in elements if tag=='circle']
            self.assertEqual([a['r'] for a in circles],[.25,.5])
            lines = [a for tag,a in elements if tag=='polyline']
            self.assertEqual(len(lines),2 if mode=='hidden' else 1)
            self.assertEqual(lines[-1]['points'],'5.000000,1.500000 6.000000,1.500000')
            if mode=='hidden':
                self.assertIn('stroke_dasharray',lines[0])
        with self.assertRaisesRegex(ValueError,'scale does not fit'):
            draw_detail(lambda *a,**k:None,lambda *a,**k:None,dict(spec,scale=100),projected,transforms,slots,1,'visible')
        with self.assertRaisesRegex(ValueError,'no displayed model edges'):
            draw_detail(lambda *a,**k:None,lambda *a,**k:None,dict(spec,center_in=[10,10]),projected,transforms,slots,1,'visible')

    def test_invalid(self):
        base=dict(view='TOP',center_in=[0,0],radius_in=.25,scale=2)
        for change in ({'view':'ISO'},{'radius_in':0},{'scale':True},{'center_in':[0,float('nan')]},{'scale':float('inf')}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_detail(dict(base,**change))
