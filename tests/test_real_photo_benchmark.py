"""Synthetic data-isolation checks; not a real-photo fidelity result."""
import hashlib
import tempfile
from pathlib import Path
import unittest
import numpy as np
from PIL import Image, PngImagePlugin
import trimesh
from tools.real_photo_benchmark import prepare,heldout_scores


class BenchmarkIsolation(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.mesh=trimesh.creation.box(extents=[20,15,10])
        from ezcad.body_region_coverage import raster
        self.manifest={'schema':1,'authorized':True,'independent_scan_reviewed':True,
            'scope':'body','stable_labels':['b'+str(i) for i in range(12)],'train':[],'holdout':[]}
        for i in range(6):
            angle=i*np.pi/3;C=80*np.array([np.cos(angle),np.sin(angle),.1]);z=-C/np.linalg.norm(C)
            x=np.cross([0.,0,1],z);x/=np.linalg.norm(x);y=np.cross(z,x);R=np.stack([x,y,z])
            K=np.array([[200.,0,64],[0,200.,64],[0,0,1.]])
            P=K@np.column_stack((R,-R@C));m=raster(self.mesh,P,(128,128))
            g=np.where(m,70+i,10).astype(np.uint8)
            photo=self.write('p'+str(i)+'.png',g);mask=self.write('m'+str(i)+'.png',m.astype(np.uint8)*255)
            self.manifest['train' if i<3 else 'holdout'].append({'photo':photo,'mask':mask,'projection_mm':P.tolist()})

    def write(self,name,pixels,meta=None):
        path=self.root/name;Image.fromarray(pixels).save(path,pnginfo=meta)
        return {'path':name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}

    def test_split_isolation_and_scores(self):
        req,views,hashes=prepare(self.root,self.manifest)
        self.assertEqual(len(req['images']),3);self.assertEqual(len(views),3)
        self.assertNotIn('projection_mm',req);self.assertNotIn('scan',req)
        self.assertFalse(set(x['photo_sha256'] for x in hashes['train'])&set(x['photo_sha256'] for x in hashes['holdout']))
        exact=heldout_scores(self.mesh,views);smaller=self.mesh.copy();smaller.vertices*=.8
        wrong=heldout_scores(smaller,views)
        self.assertEqual(exact['mean_iou'],1.)
        self.assertLess(wrong['mean_iou'],.8)
        print('synthetic heldout IoU',exact['mean_iou'],wrong['mean_iou'])

    def test_reencoded_photo_leakage(self):
        meta=PngImagePlugin.PngInfo();meta.add_text('note','different file bytes')
        path=self.root/self.manifest['train'][0]['photo']['path']
        self.manifest['holdout'][0]['photo']=self.write('duplicate.png',np.asarray(Image.open(path)),meta)
        with self.assertRaisesRegex(ValueError,'Duplicate photo'):prepare(self.root,self.manifest)

    def test_checksum_and_authorization(self):
        self.manifest['authorized']=False
        with self.assertRaisesRegex(ValueError,'authorized'):prepare(self.root,self.manifest)
        self.manifest['authorized']=True;self.manifest['train'][0]['photo']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'checksum'):prepare(self.root,self.manifest)

    def test_repeated_heldout_camera_rejected(self):
        self.manifest['holdout'][1]['projection_mm']=self.manifest['holdout'][0]['projection_mm']
        with self.assertRaisesRegex(ValueError,'Repeated held-out'):prepare(self.root,self.manifest)

if __name__=='__main__':unittest.main()
