import unittest
from xml.etree import ElementTree as ET
from ezcad.drawing_fair import _point_rect,_groups,_dimension_rect,NS
class FinalFAIRIntegrity(unittest.TestCase):
    def test_offsheet_anchor_fails_closed(self):
        self.assertEqual(_point_rect(0,0,(792,612)),(0,0,4,4))
        for p in ((-1,1),(12,1),(1,9),(float('nan'),1)):
            with self.assertRaisesRegex(ValueError,'outside'): _point_rect(*p,(792,612))
    def test_duplicate_dimension_ids_fail_closed(self):
        root=ET.Element(NS+'svg')
        for i in range(2):ET.SubElement(root,NS+'g',{'data-dimension':'same'})
        with self.assertRaisesRegex(ValueError,'Ambiguous'):_groups(root,'data-dimension')
    def test_missing_baseline_is_controlled_error(self):
        with self.assertRaisesRegex(ValueError,'baseline'):_dimension_rect(ET.Element(NS+'g'),(792,612))
