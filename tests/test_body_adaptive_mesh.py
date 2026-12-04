import unittest
import numpy as np
import trimesh
from ezcad.body_adaptive_mesh import choose_edges,split_edges,subdivide,edge_table


class AdaptiveBodyMesh(unittest.TestCase):
    def setUp(self):
        self.mesh=trimesh.creation.icosphere(subdivisions=2,radius=10)

    def test_all_conforming_edge_patterns(self):
        m=self.mesh;a,b,c=m.faces[0]
        edges=np.asarray([[a,b],[b,c],[c,a]])
        for mask in range(1,8):
            selected=edges[[bool(mask&(1<<i)) for i in range(3)]]
            with self.subTest(mask=mask):
                out=split_edges(m,selected)
                self.assertTrue(out.is_volume)
                self.assertTrue(np.all(edge_table(out)[2]==2))
                self.assertEqual(out.euler_number,m.euler_number)
                self.assertEqual(len(out.faces),len(m.faces)+2*len(selected))
                self.assertAlmostEqual(out.volume,m.volume)
                self.assertAlmostEqual(out.area,m.area)

    def test_local_deterministic_surface_preservation(self):
        m=self.mesh;v=m.vertices.copy()
        regions={'left_hand':[[10.,0.,0.]]}
        out,edges,report=subdivide(m,regions,20.)
        self.assertGreater(len(edges),0)
        self.assertLess(len(out.faces),len(m.faces)*1.5)
        np.testing.assert_array_equal(edges,choose_edges(m,regions,20.))
        np.testing.assert_array_equal(out.vertices[:len(v)],v)
        np.testing.assert_array_equal(out.vertices[len(v):],v[edges].mean(axis=1))
        np.testing.assert_array_equal(m.vertices,v)
        self.assertTrue(np.all(np.linalg.norm(v[edges].mean(axis=1)-[10,0,0],axis=1)<=1.8))
        self.assertFalse(report['surface_changed'])
        self.assertFalse(report['detail_accuracy_verified'])

    def test_budget_and_replay_on_aligned_reference(self):
        m=self.mesh
        regions={'head':[[0.,0.,10.]]}
        out,edges,_=subdivide(m,regions,20.,len(m.faces)+4)
        self.assertEqual(len(edges),2)
        self.assertEqual(len(out.faces),len(m.faces)+4)
        other=m.copy();other.vertices=other.vertices*np.array([1.1,.9,1.])
        replay=split_edges(other,edges)
        np.testing.assert_array_equal(replay.faces,out.faces)
        np.testing.assert_array_equal(replay.vertices[len(other.vertices):],other.vertices[edges].mean(axis=1))
        same,edges,_=subdivide(m,regions,20.,len(m.faces))
        self.assertIs(same,m);self.assertEqual(len(edges),0)

    def test_empty_region_and_invalid_edges(self):
        m=self.mesh
        out,edges,_=subdivide(m,{},20.)
        self.assertIs(out,m);self.assertEqual(len(edges),0)
        with self.assertRaises(ValueError):split_edges(m,[[0,0]])
        edge=m.edges_unique[0]
        with self.assertRaises(ValueError):split_edges(m,[edge,edge])
