import copy
import unittest
from ezcad.drawing_export import execute
from ezcad.drawing_fair import native_rows
from test_drawing_native_export import model


class PointDimensionsTests(unittest.TestCase):
    def test_endpoint_midpoint_physical_length_and_stale_reference(self):
        m=model()
        request={'model':m,'drawing':{'scale':1}}
        result=execute(dict(request,format='DRAWING_PREVIEW'))
        refs=[r for r in result['point_targets'] if r['view']=='TOP']
        endpoint=next(r for r in refs if r['t']==0 and abs(r['edge'][1][0]-r['edge'][0][0]-25.4)<1e-6)
        mid=next(r for r in refs if r['edge']==endpoint['edge'] and r['t']==.5)
        ref=lambda r:{k:r[k] for k in ('edge','t')}
        request['drawing']['point_dimensions']=[dict(id='p',view='TOP',first=ref(endpoint),second=ref(mid),
            direction='aligned',at=[3,2.8],plus=.005,minus=.002)]
        before=copy.deepcopy(request)
        result=execute(dict(request,format='DRAWING_PREVIEW'))
        d=result['dimensions'][0]
        self.assertEqual((d['nominal_text'],d['lower_text'],d['upper_text']),('0.500','0.498','0.505'))
        self.assertEqual(native_rows(result)[0][0]['type'],'LINEAR')
        self.assertNotIn('point_targets',result['svg'])
        self.assertEqual(request,before)
        m['features'][0]['w']=30
        with self.assertRaisesRegex(ValueError,'Stale projected edge'):
            execute(dict(request,format='DRAWING_PREVIEW'))
