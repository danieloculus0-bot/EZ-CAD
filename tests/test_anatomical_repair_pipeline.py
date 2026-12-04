import unittest
import numpy as np
from ezcad.anatomical_repair_pipeline import _run
from ezcad.body_region_coverage import raster
from test_anatomical_gap_removal import solid


class RepairPipeline(unittest.TestCase):
    def fixture(self):
        axes=[[-10,-4,-2,2,4,10],[-10,-1,1,10],[-10,10,10.3]]
        base={(i,j,0) for i in range(5) for j in range(3)}
        excess={(1,1,1)};missing={(3,1,1)}
        original=solid(base|excess,axes);removed=solid(base,axes);target=solid(base|missing,axes)
        K=np.array([[600.,0,256],[0,600.,256],[0,0,1.]])
        P=[]
        for C in ([0,-70,10],[0,70,10],[10,-70,10]):
            C=np.asarray(C,float);z=-C/np.linalg.norm(C);x=np.cross([0.,0,1],z);x/=np.linalg.norm(x);y=np.cross(z,x);R=np.stack([x,y,z]);P.append(K@np.column_stack((R,-R@C)))
        masks=[raster(target,p,(512,512)) for p in P]
        return original,removed,target,masks,P

    def test_combination_and_rollback(self):
        original,removed,target,masks,P=self.fixture();v=original.vertices.copy();f=original.faces.copy()
        def add(current):
            self.assertAlmostEqual(current.volume,removed.volume)
            return target.copy(),{'accepted':True,'feature':'digit'}
        def bad(current):return original.copy(),{'accepted':True,'gap':'regression'}
        out,r=_run(original,masks,P,[('subtract',lambda m:(removed.copy(),{'accepted':True,'gap':'bridge'})),('add',add),('subtract',bad)])
        self.assertEqual(r['accepted_stages'],['subtract','add'],r)
        self.assertEqual(r['attempts'][-1]['reason'],'cumulative_silhouette_regression')
        self.assertEqual(r['final_view_error_pixels'],[0,0,0]);self.assertTrue(out.is_volume)
        np.testing.assert_array_equal(original.vertices,v);np.testing.assert_array_equal(original.faces,f)
        print('combined',r['initial_view_error_pixels'],r['final_view_error_pixels'],r['cumulative_absolute_net_volume_change_fraction'])

    def test_cumulative_volume_and_local_rejection(self):
        m,_,_,masks,P=self.fixture()
        def enlarge(current):
            trial=current.copy();trial.vertices*=1.1
            return trial,{'accepted':True}
        out,r=_run(m,masks,P,[('surface',enlarge),('add',lambda current:(current,{'accepted':False,'reason':'local_conflict'}))])
        self.assertIs(out,m);self.assertEqual(r['attempts'][0]['reason'],'cumulative_volume_budget')
        self.assertEqual(r['attempts'][1]['reason'],'local_conflict')

    def test_exception_and_no_change(self):
        m,_,_,masks,P=self.fixture()
        def fail(current):raise ValueError('fixture failure')
        out,r=_run(m,masks,P,[('subtract',fail),('surface',lambda current:(current,{'accepted':True}))])
        self.assertIs(out,m);self.assertEqual(r['attempts'][0]['reason'],'fixture failure')
        self.assertEqual(r['attempts'][1]['reason'],'unchanged_geometry')

if __name__=='__main__':unittest.main()
