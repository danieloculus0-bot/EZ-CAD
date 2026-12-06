import unittest
import numpy as np
import trimesh
from ezcad.anatomical_gap_removal import validate,gap_bounds
from ezcad.body_region_coverage import raster

def solid(occupied,axes=None):
 if axes is None:axes=[[-10,-.8,.8,10],[-10,-.8,.8,10],[-10,10,12]]
 v=[];f=[];lookup={}
 for cell in sorted(occupied):
  for axis in range(3):
   for sign in (-1,1):
    neighbor=list(cell);neighbor[axis]+=sign
    if tuple(neighbor) in occupied:continue
    u=(axis+1)%3;w=(axis+2)%3;face=[]
    for a,b in [(0,0),(1,0),(1,1),(0,1)]:
     q=list(cell);q[axis]+=int(sign>0);q[u]+=a;q[w]+=b
     pt=tuple(axes[k][q[k]] for k in range(3))
     if pt not in lookup:lookup[pt]=len(v);v.append(pt)
     face.append(lookup[pt])
    if sign<0:face=face[::-1]
    f.extend([[face[0],face[1],face[2]],[face[0],face[2],face[3]]])
 return trimesh.Trimesh(vertices=v,faces=f,process=False)

class GapRemoval(unittest.TestCase):
 def fixture(self):
  cells={(i,j,0) for i in range(3) for j in range(3)}
  m=solid(cells|{(1,1,1)});trial=solid(cells);cut=solid({(1,1,1)})
  bounds=np.array([[-1,-1,9.9],[1,1,12.1]])
  K=np.array([[600.,0,256],[0,600.,256],[0,0,1.]])
  P=[]
  for C in ([0,-70,10],[70,0,10],[0,70,10]):
   C=np.asarray(C,float);z=-C/np.linalg.norm(C);x=np.cross([0.,0,1],z);x/=np.linalg.norm(x);y=np.cross(z,x);R=np.stack([x,y,z]);P.append(K@np.column_stack((R,-R@C)))
  masks=[raster(trial,p,(512,512)) for p in P]
  return m,trial,cut,bounds,masks,P
 def test_excess_removal(self):
  m,t,c,b,masks,P=self.fixture();r=validate(m,t,c,b,masks,P,22.)
  print(r);self.assertTrue(r['accepted'],r)
 def test_foreground_loss_and_repeated_views(self):
  m,t,c,b,masks,P=self.fixture()
  self.assertEqual(validate(m,t,c,b,[raster(m,p,(512,512)) for p in P],P,22.)['reason'],'observed_silhouette_regression')
  self.assertEqual(validate(m,t,c,b,[masks[0]]*3,[P[0]]*3,22.)['reason'],'insufficient_independent_free_space')
 def test_fused_digit_bridge(self):
  axes=[[-10,-2,-.8,.8,2,10],[-10,-.15,.15,10],[-10,8,10,12]]
  base={(i,j,0) for i in range(5) for j in range(3)}|{(i,1,k) for i in (1,3) for k in (1,2)}
  bridge={(2,1,2)};m=solid(base|bridge,axes);t=solid(base,axes);c=solid(bridge,axes)
  b=np.array([[-.81,-.16,9.99],[.81,.16,12.01]])
  K=np.array([[600.,0,256],[0,600.,256],[0,0,1.]])
  P=[]
  for theta in (-8,8,0):
   angle=np.deg2rad(theta);C=np.array([70*np.sin(angle),-70*np.cos(angle),11]);z=np.array([0.,0,11])-C;z/=np.linalg.norm(z);x=np.cross([0.,0,1],z);x/=np.linalg.norm(x);y=np.cross(z,x);R=np.stack([x,y,z]);P.append(K@np.column_stack((R,-R@C)))
  masks=[raster(t,p,(512,512)) for p in P];r=validate(m,t,c,b,masks,P,22.)
  self.assertTrue(r['accepted'],r);self.assertEqual((m.euler_number,t.euler_number),(0,2))
  self.assertTrue(m.is_volume and t.is_volume);self.assertEqual(m.body_count,t.body_count)
  self.assertTrue(all(v['foreground_pixels_lost']==0 for v in r['views']))
  print('bridge',r)
 def test_bounds_and_locality(self):
  m,t,c,b,masks,P=self.fixture();self.assertEqual(validate(m,t,c,b+5,masks,P,22.)['reason'],'removed_volume_outside_gap')
  gap=gap_bounds([[0,0,0],[0,0,10]],[[3,0,0],[3,0,10]],100.)
  self.assertGreater(gap[0,2],4.)
  with self.assertRaises(ValueError):gap_bounds([[0,0,0],[0,0,10]],[[0,0,0],[0,0,10]],100.)
if __name__=='__main__':unittest.main()
