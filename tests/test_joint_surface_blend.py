import copy
import unittest
import numpy as np
import trimesh
from scipy.spatial import cKDTree
from ezcad.joint_surface_blend import blend


class JointSurfaceBlend(unittest.TestCase):
    def fixture(self):
        mesh=trimesh.creation.icosphere(subdivisions=4,radius=1)
        mesh.vertices*=np.array([10.,2.,2.])
        v=mesh.vertices.copy();tree=cKDTree(v)
        anchors={'b11':[-10.,0,0],'b13':[0.,0,0],'b15':[10.,0,0]}
        records=[]
        for name,sign in [('left_upper_arm',-1),('left_forearm',1)]:
            _,ids=tree.query([[sign*.7,2,0],[sign*.4,2,.4],[sign*1.3,2,-.3]])
            samples={str(i):(v[j]+[0,.04,0]).tolist() for i,j in enumerate(ids)}
            records.append({'accepted':True,'surface_blend_reviewed':True,'segment':name,
                            'canonical_surface_samples':copy.deepcopy(samples),'normalized_samples':copy.deepcopy(samples)})
        return mesh,records,anchors

    def test_continuous_blend_and_independent_holdouts(self):
        m,r,a=self.fixture();original=m.vertices.copy()
        out,report=blend(m,r,a,20.)
        self.assertTrue(report['accepted'],report)
        self.assertGreater(report['overlap_vertex_count'],0)
        self.assertGreater(report['changed_vertices'],0)
        self.assertLessEqual(report['max_displacement_relative'],.005)
        np.testing.assert_array_equal(out.faces,m.faces)
        np.testing.assert_array_equal(m.vertices,original)
        self.assertTrue(out.is_volume)
        for row in report['holdouts']:self.assertLess(row['after_relative'],row['before_relative'])
        reversed_out,rr=blend(m,list(reversed(r)),a,20.)
        self.assertTrue(rr['accepted'],rr)
        np.testing.assert_allclose(out.vertices,reversed_out.vertices,atol=1e-12)

    def test_conflicting_adjacent_fields_rollback(self):
        m,r,a=self.fixture()
        for group,dy in zip(r,[.09,-.09]):
            for k,p in group['canonical_surface_samples'].items():
                p[1]+=(dy-.04);group['normalized_samples'][k]=p[:]
        out,report=blend(m,r,a,20.)
        self.assertIs(out,m)
        self.assertEqual(report['reason'],'adjacent_segment_displacement_conflict')

    def test_independent_holdout_rejects_wrong_direction(self):
        m,r,a=self.fixture()
        for group in r:
            group['canonical_surface_samples']['0'][1]-=.08
            group['normalized_samples']['0'][1]-=.08
        out,report=blend(m,r,a,20.)
        self.assertIs(out,m)
        self.assertEqual(report['reason'],'surface_holdout_regression')

    def test_confidence_weights_are_bounded_and_preserve_rollback(self):
        m,r,a=self.fixture()
        original=m.vertices.copy()
        for group in r:
            group['surface_sample_weights']={k:1. for k in group['normalized_samples']}
        out,report=blend(m,r,a,20.)
        self.assertTrue(report['accepted'],report)
        self.assertTrue(report['confidence_weighting_used'])
        np.testing.assert_array_equal(m.vertices,original)
        for group in r:
            group['surface_sample_weights']={k:.01 for k in group['normalized_samples']}
        out,report=blend(m,r,a,20.)
        self.assertFalse(report['accepted'])
        self.assertIs(out,m)
        r[0]['surface_sample_weights']['0']=1.01
        out,report=blend(m,r,a,20.)
        self.assertIs(out,m)
        self.assertEqual(report['reason'],'invalid_surface_sample_weights')

    def test_single_segment_and_duplicate_rejected(self):
        m,r,a=self.fixture()
        self.assertIs(blend(m,r[:1],a,20.)[0],m)
        out,report=blend(m,[r[0],r[0]],a,20.)
        self.assertIs(out,m)
        self.assertEqual(report['reason'],'duplicate_or_unknown_segment')
