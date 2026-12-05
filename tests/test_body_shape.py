"""Analytic whole-body silhouette fixture, independent of learned detectors."""
import unittest
import numpy as np
from ezcad.human_generate import build_surface
from ezcad.body_observations import joint_candidates


def figure():
    # Synthetic engineering mannequin in a fixed A-pose. Ellipsoids define
    # exact input silhouettes, not a template used by production reconstruction.
    shapes=[]
    def ellipsoid(center,radii,R=None):
        R=np.eye(3) if R is None else R
        shapes.append((np.asarray(center,float),R@np.diag(1/np.square(radii))@R.T))
    def limb(a,b,width):
        a,b=np.asarray(a,float),np.asarray(b,float);v=b-a;length=np.linalg.norm(v)
        y=v/length;x=np.cross(y,[0,0,1.]);x/=np.linalg.norm(x);z=np.cross(x,y)
        ellipsoid((a+b)/2,[width,length/2+width*.6,width],np.column_stack((x,y,z)))
    ellipsoid([0,48,0],[40,55,24]);ellipsoid([0,0,0],[35,30,24])
    ellipsoid([0,95,0],[13,23,13]);ellipsoid([0,127,0],[23,29,23])
    anchors={'b0':[0,133,-19],'b7':[-19,128,0],'b8':[19,128,0]}
    for side,labels in ((-1,(11,13,15,19,23,25,27,31)),(1,(12,14,16,20,24,26,28,32))):
        shoulder=[side*32,75,0];elbow=[side*57,28,0];wrist=[side*77,-12,0];hand=[side*81,-23,0]
        hip=[side*18,-9,0];knee=[side*23,-65,2];ankle=[side*25,-123,0];toe=[side*25,-133,-13]
        for label,point in zip(labels,(shoulder,elbow,wrist,hand,hip,knee,ankle,toe)):anchors['b'+str(label)]=point
        limb(shoulder,elbow,13);limb(elbow,wrist,10);limb(wrist,hand,9)
        limb(hip,knee,17);limb(knee,ankle,13);ellipsoid([side*25,-132,-7],[13,11,23])
    return shapes,anchors


def capture():
    shapes,anchors=figure();w=h=320;f=440.
    K=np.array([[f,0,159.5],[0,f,159.5],[0,0,1.]])
    yy,xx=np.indices((h,w));pix=np.stack(((xx-159.5)/f,(yy-159.5)/f,np.ones_like(xx)),axis=-1)
    rows=[];views=[];estimates=[]
    for i,angle in enumerate(np.arange(12)*2*np.pi/12):
        C=np.array([650*np.cos(angle),80*(-1)**i,650*np.sin(angle)])
        z=-C/np.linalg.norm(C);x=np.cross([0,1.,0],z);x/=np.linalg.norm(x);y=np.cross(z,x)
        R=np.stack([x,y,z]);P=K@np.column_stack((R,-R@C))
        rays=pix@R;mask=np.zeros((h,w),bool)
        for center,Q in shapes:
            delta=C-center
            a=np.einsum('...i,ij,...j->...',rays,Q,rays)
            b=rays@(Q@delta);c=float(delta@Q@delta-1)
            disc=b*b-a*c
            mask|=(disc>=0)&((-b+np.sqrt(np.maximum(disc,0)))>0)
        rows.append({'gray':np.zeros((h,w),np.uint8),'mask':mask})
        views.append({'view':i,'accepted':True,'projection':P.tolist()})
        estimates.append({'view':i,'accepted':True,'intrinsics':K.tolist()})
    return rows,{'fixed_anchors':anchors,'views':views,'camera_estimates':estimates}


class BodyShape(unittest.TestCase):
    def test_full_figure_proportions_and_separate_lower_legs(self):
        rows,report=capture()
        mesh,receipt=build_surface(rows,report,list(range(12)),128,False,True,scope='body')
        self.assertTrue(mesh.is_volume)
        self.assertEqual(mesh.body_count,1)
        allocation=receipt['hull']['grid_allocation']
        self.assertTrue(allocation['applied'],allocation)
        self.assertLess(allocation['final_spacing'][2],allocation['initial_spacing'][2]*.5)
        self.assertLess(allocation['final_spacing'][1],allocation['initial_spacing'][1])
        self.assertEqual(receipt['hull']['triangles'],len(mesh.faces))
        regions=receipt['hull']['regional_silhouette_coverage']
        self.assertEqual(regions.get('regressed_regions',[]),[])
        self.assertTrue(all(row['views']>=2 and row['recall']>.70 for row in regions['final'].values()),regions)
        self.assertTrue(all(s['triangles']<=12 for s in allocation['removed_subvoxel_shells']))
        # Real overall anatomical geometry checks, not only mesh validity.
        self.assertGreater(mesh.extents[1],280)
        self.assertLess(mesh.extents[1],315)
        self.assertGreater(mesh.extents[0],165)
        self.assertLess(mesh.extents[0],200)
        self.assertLess(mesh.extents[2],85)
        section=mesh.section(plane_origin=[0,-101,0],plane_normal=[0,1,0])
        self.assertIsNotNone(section)
        loops=section.discrete
        self.assertEqual(len(loops),2)
        self.assertLess(min(p[:,0].mean() for p in loops),-15)
        self.assertGreater(max(p[:,0].mean() for p in loops),15)
        self.assertEqual(len(joint_candidates(report)),12)
        print('synthetic_body_extent',mesh.extents.tolist(),'leg_sections',len(loops),'triangles',len(mesh.faces))
