import struct
import unittest
from ezcad.spacemouse import Reports,select_devices,DEVICES

class SpaceMouseReports(unittest.TestCase):
    def test_split_report_padded_by_windows(self):
        r=Reports(False,2)
        r.feed(b'\x02'+struct.pack('<3h',-12,34,56),1.)
        r.feed(b'\x01'+struct.pack('<6h',100,-200,300,999,888,777),1.1)
        self.assertEqual(r.snapshot(1.1)['axes'],[100,-200,300,-12,34,56])
        self.assertEqual(r.snapshot(1.26)['axes'],[100,-200,300,0,0,0])
        self.assertEqual(r.snapshot(1.26)['fresh'],[True]*3+[False]*3)
        self.assertEqual(r.snapshot(1.36)['axes'],[0]*6)

    def test_combined_and_truncated_reports(self):
        r=Reports(True,2)
        r.feed(b'\x01'+struct.pack('<6h',1,-2,3,-4,5,-6),1.)
        self.assertEqual(r.snapshot(1.)['axes'],[1,-2,3,-4,5,-6])
        r.feed(b'\x01'+struct.pack('<3h',999,999,999),1.01)
        r.feed(b'\x02'+struct.pack('<3h',888,888,888),1.01)
        self.assertEqual(r.snapshot(1.02)['axes'],[1,-2,3,-4,5,-6])
        self.assertEqual(r.snapshot(1.26)['axes'],[0]*6)

    def test_buttons_edge_count_and_padding(self):
        r=Reports(False,2)
        r.feed([3,1,0,255,255,255],1)
        r.feed([3,1,0,255],1.01)
        r.feed([3,0,0],1.02)
        r.feed([3,3,0],1.03)
        self.assertEqual(r.snapshot(1.04)['buttons'],3)
        self.assertEqual(r.snapshot(1.04)['presses'],[2,1])

    def test_discovery_restricts_vendor_product_and_usage(self):
        good={'vendor_id':0x256f,'product_id':0xc635,'usage_page':1,'usage':8,'path':b'a'}
        self.assertEqual(select_devices([good,dict(good,usage=2),dict(good,product_id=0xc651),dict(good,path=None),dict(good,vendor_id=123)]),[good])
        self.assertEqual(DEVICES[(0x046d,0xc626)],(False,2))
        self.assertEqual(DEVICES[(0x256f,0xc635)],(True,2))

if __name__=='__main__':unittest.main()
