import copy
import unittest
from ezcad.region_arrangement import detect_regions
from ezcad.kernel import rebuild

def lines():
    return [[[0,0],[10,0]],[[10,0],[10,10]],[[10,10],[0,10]],[[0,10],[0,0]],[[5,0],[5,10]]]

class RegionArrangement(unittest.TestCase):
    def test_noded_cells_and_stable_ids(self):
        rows=detect_regions(lines())
        self.assertEqual(len(rows),2)
        self.assertEqual(rows,detect_regions([list(reversed(s)) for s in reversed(lines())]))
        m={'version':1,'units':'in','features':[{'id':'s','type':'sketch','kind':'regions','plane':'XY','regions':rows,'region_partition':True},
           {'id':'e','type':'extrude','sketch':'s','distance':3,'region_ids':[rows[0]['id']]}]}
        self.assertAlmostEqual(rebuild(m).Volume(),150,places=5)
        m['features'][1]['region_ids']=[r['id'] for r in rows]
        shape=rebuild(m)
        self.assertTrue(shape.isValid())
        self.assertEqual(len(shape.Solids()),1)
        self.assertAlmostEqual(shape.Volume(),300,places=5)
        changed=lines();changed[-1]=[[4,0],[4,10]]
        m['features'][0]['regions']=detect_regions(changed)
        with self.assertRaisesRegex(ValueError,'Selected region is missing'):
            rebuild(m)

    def test_dangling_and_open(self):
        with self.assertRaisesRegex(ValueError,'Open or unused'):
            detect_regions(lines()+[[[0,0],[-2,0]]])
        with self.assertRaises(ValueError):
            detect_regions(lines()[:3])
