import struct
import unittest
from ezcad.spacemouse import decode_report,candidates,Reader

class TestSpaceMouse(unittest.TestCase):
    def test_split_legacy_reports(self):
        self.assertEqual(decode_report(bytes([1])+struct.pack("<3h",100,-200,300)),(0,(100,-200,300)))
        self.assertEqual(decode_report(bytes([2])+struct.pack("<3h",-100,200,-300)),(3,(-100,200,-300)))
    def test_padded_legacy_translation_does_not_overwrite_rotation(self):
        report=bytes([1])+struct.pack("<3h",11,22,33)+b"\0"*6
        self.assertEqual(decode_report(report,split_only=True),(0,(11,22,33)))
    def test_combined(self):
        self.assertEqual(decode_report(bytes([1])+struct.pack("<6h",1,2,3,4,5,6)),(0,(1,2,3,4,5,6)))
        self.assertIsNone(decode_report(b"\x03\xff"))
    def test_legacy_interface(self):
        class HID:
            def enumerate(self,vendor,product):
                return [{"product_id":0xc629,"usage_page":1,"usage":8,"path":b"motion"},
                        {"product_id":0xc629,"usage_page":1,"usage":2,"path":b"mouse"},
                        {"product_id":0xc52b,"usage_page":1,"usage":8,"path":b"other"}] if vendor==0x046d else []
        self.assertEqual([x["path"] for x in candidates(HID())],[b"motion"])
    def test_stale_and_stop(self):
        r=Reader();r.state="connected";r.axes=[100]*6
        self.assertEqual(r.snapshot()["axes"],[0]*6)
        self.assertEqual(r.stop()["state"],"disconnected")
