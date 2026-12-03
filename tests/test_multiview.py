import base64,io,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import cv2
import numpy as np
from PIL import Image
from ezcad.multiview import execute,frame_extract,sha,registered

class MultiView(unittest.TestCase):
    def test_video_frames(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);video=root/'fixture.avi';out=root/'frames';out.mkdir()
            writer=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*'MJPG'),12,(128,96))
            self.assertTrue(writer.isOpened())
            try:
                for i in range(24):
                    f=np.zeros((96,128,3),dtype=np.uint8);cv2.circle(f,(12+i*4,45),10,(60,220,170),-1);writer.write(f)
            finally:writer.release()
            before=sha(video.read_bytes());rows=frame_extract(video,out,12)
            self.assertEqual(len(rows),12);self.assertEqual(rows[0]['frame'],0);self.assertEqual(rows[-1]['frame'],23)
            self.assertTrue(all(sha((out/r['name']).read_bytes())==r['sha256'] for r in rows));self.assertEqual(sha(video.read_bytes()),before)
            with self.assertRaises(ValueError):frame_extract(video,out,3)
            result=execute({'operation':'inspect','source_kind':'video','extension':'avi','video':base64.b64encode(video.read_bytes()).decode(),'frame_count':12})
            self.assertEqual(result['count'],12);self.assertEqual(result['source_hashes'],[before])
            req={'operation':'inspect','source_kind':'video','extension':'avi','video':base64.b64encode(video.read_bytes()).decode(),'frame_count':8,'start_seconds':.5,'end_seconds':1.5}
            ranged=execute(req)
            self.assertEqual(ranged['count'],8)
            self.assertEqual(ranged['views'][0]['frame'],6)
            self.assertEqual(ranged['views'][-1]['frame'],18)
            self.assertTrue(all(.5<=v['seconds']<=1.5 for v in ranged['views']))
            self.assertEqual(ranged['source_hashes'],[before])
            for start,end in [(-1,1),(1,1),(0,3),(0,.1),(float('nan'),1),(True,1)]:
                with self.assertRaises(ValueError):
                    execute({**req,'start_seconds':start,'end_seconds':end})

    def test_photos(self):
        data=[];hashes=[]
        for i in range(8):
            im=Image.new('RGB',(32,32),(i*20,30,40));b=io.BytesIO();im.save(b,format='PNG');raw=b.getvalue()
            data.append(base64.b64encode(raw).decode());hashes.append(sha(raw))
        r=execute({'operation':'inspect','source_kind':'photos','images':data})
        self.assertEqual(r['count'],8);self.assertEqual(r['source_hashes'],hashes);self.assertEqual([x['sha256'] for x in r['views']],hashes)
        with self.assertRaisesRegex(ValueError,'distinct'):execute({'operation':'inspect','source_kind':'photos','images':[data[0]]*8})
    def test_no_fake_reconstruction(self):
        with self.assertRaisesRegex(ValueError,'Confirm'):execute({'operation':'reconstruct'})
        with patch('ezcad.multiview.engine',return_value=None):
            with self.assertRaisesRegex(ValueError,'COLMAP'):execute({'operation':'reconstruct','allow_estimate':True})
    def test_registered_count(self):
        import struct
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);self.assertEqual(registered(p),0)
            (p/'images.bin').write_bytes(struct.pack('<Q',17))
            self.assertEqual(registered(p),17)

    def test_assessment_and_selection(self):
        data=[]
        for i in range(10):
            im=Image.new('RGB',(64,64),(i, i, i))
            b=io.BytesIO();im.save(b,format='PNG')
            data.append(base64.b64encode(b.getvalue()).decode())
        req={'operation':'inspect','source_kind':'photos','images':data,'thumbnails':True}
        r=execute(req)
        self.assertEqual(r['coverage'],'unverified')
        self.assertEqual(r['flagged_views'],10)
        self.assertTrue(all('predominantly_dark' in v['quality_flags'] for v in r['views']))
        self.assertTrue(all(base64.b64decode(v['thumbnail_jpeg']).startswith(b'\xff\xd8') for v in r['views']))
        chosen=[v['sha256'] for v in r['views'][1:9]]
        selected=execute({**req,'selected_views':chosen})
        self.assertEqual([v['sha256'] for v in selected['views']],chosen)
        self.assertEqual(selected['source_hashes'],r['source_hashes'])
        with self.assertRaisesRegex(ValueError,'no longer match'):
            execute({**req,'selected_views':chosen[:-1]+['stale']})
        with self.assertRaisesRegex(ValueError,'distinct'):
            execute({**req,'selected_views':chosen[:7]})


    def test_feature_overlap(self):
        from ezcad.multiview import assess_overlap
        rng=np.random.default_rng(12)
        a=rng.integers(0,256,(480,640),dtype=np.uint8)
        b=cv2.warpAffine(a,np.float32([[1,0,20],[0,1,12]]),(640,480))
        c=np.zeros_like(a)
        d=rng.integers(0,256,a.shape,dtype=np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);rows=[]
            for i,img in enumerate([a,b,c,d]):
                name=f'{i}.png'
                self.assertTrue(cv2.imwrite(str(p/name),img))
                rows.append({'name':name,'sha256':sha((p/name).read_bytes()),'quality_flags':[]})
            before=[sha((p/r['name']).read_bytes()) for r in rows]
            result=assess_overlap(p,rows)
            self.assertEqual(result['coverage'],'unverified')
            self.assertEqual(result['pairs_considered'],6)
            self.assertEqual(len(result['links']),1)
            self.assertEqual(result['isolated_views'],2)
            self.assertEqual(len(result['components']),3)
            self.assertGreaterEqual(result['links'][0]['inliers'],12)
            self.assertEqual([r['linked_views'] for r in rows],[1,1,0,0])
            self.assertEqual(before,[sha((p/r['name']).read_bytes()) for r in rows])


    def test_sparse_registration_contract_and_cleanup(self):
        import struct
        from ezcad.multiview import RUN_LOCK
        images=[]
        for i in range(8):
            b=io.BytesIO()
            Image.new('RGB',(32,32),(i*20,30,40)).save(b,format='PNG')
            images.append(base64.b64encode(b.getvalue()).decode())
        req={'operation':'register','source_kind':'photos','images':images}
        roots=[]
        stages=[]
        def stage(exe,root,name,args):
            roots.append(root)
            stages.append(name)
            if name=='mapper':
                for index,count in enumerate((3,6)):
                    p=root/'sparse'/str(index)
                    p.mkdir()
                    records=[]
                    for i,image in enumerate(sorted((root/'images').iterdir())[:count]):
                        records.append(struct.pack('<i7di',i+1,1.,0.,0.,0.,0.,0.,0.,1)+image.name.encode()+b'\0'+struct.pack('<Q',1)+struct.pack('<ddq',0.,0.,i))
                    (p/'images.bin').write_bytes(struct.pack('<Q',count)+b''.join(records))
        with patch('ezcad.multiview.engine',return_value='colmap'), patch('ezcad.multiview.option',side_effect=lambda exe,stage,old,new:new), patch('ezcad.multiview.run',side_effect=stage):
            result=execute(req)
        self.assertEqual(stages,['feature_extractor','exhaustive_matcher','mapper'])
        self.assertEqual(result['registered_views'],6)
        self.assertEqual(result['registered_fraction'],.75)
        self.assertEqual([v['registered'] for v in result['views']],[True]*6+[False]*2)
        self.assertEqual(result['triangulated_observations'],6)
        self.assertAlmostEqual(result['max_optical_axis_separation_deg'],0.)
        self.assertTrue(result['dense_ready'])
        self.assertEqual(result['coverage'],'unverified')
        self.assertTrue(all(not p.exists() for p in roots))
        def fail(exe,root,name,args):
            roots.append(root)
            raise ValueError('synthetic engine failure')
        with patch('ezcad.multiview.engine',return_value='colmap'), patch('ezcad.multiview.option',return_value='--FeatureExtraction.use_gpu'), patch('ezcad.multiview.run',side_effect=fail):
            with self.assertRaisesRegex(ValueError,'synthetic engine failure'):
                execute(req)
        self.assertTrue(all(not p.exists() for p in roots))
        self.assertFalse(RUN_LOCK.locked())
        with patch('ezcad.multiview.engine',return_value=None):
            with self.assertRaisesRegex(ValueError,'COLMAP'):
                execute(req)
        self.assertFalse(RUN_LOCK.locked())

    def test_sparse_registration_binary_evidence(self):
        import math,struct
        from ezcad.registration import registration_details
        rows=[{'name':f'view-{i:03}.png','sha256':str(i)} for i in range(8)]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);f=p/'images.bin'
            def record(i,q):
                return struct.pack('<i7di',i+1,*q,0.,0.,0.,1)+rows[i]['name'].encode()+b'\0'+struct.pack('<Q',2)+struct.pack('<ddqddq',1.,2.,5,3.,4.,-1)
            raw=struct.pack('<Q',2)+record(0,(1,0,0,0))+record(3,(math.sqrt(.5),0,math.sqrt(.5),0))
            f.write_bytes(raw);result=registration_details(p,rows)
            self.assertEqual(result['registered_views'],2)
            self.assertEqual(result['triangulated_observations'],2)
            self.assertAlmostEqual(result['max_optical_axis_separation_deg'],90.)
            self.assertEqual([r['sha256'] for r in result['views'] if r['registered']],['0','3'])
            self.assertEqual(result['coverage'],'unverified')
            for invalid in (raw[:-1],raw+b'junk',struct.pack('<Q',2)+record(0,(1,0,0,0))*2,struct.pack('<Q',1)+record(0,(2,0,0,0))):
                f.write_bytes(invalid)
                with self.assertRaises(ValueError):registration_details(p,rows)
            self.assertEqual(registration_details(None,rows)['registered_views'],0)


    def test_geometry_matching_under_changed_lighting(self):
        from ezcad.multiview import assess_overlap,normalize_geometry_luminance
        rng=np.random.default_rng(12)
        a=rng.integers(0,256,(480,640),dtype=np.uint8)
        shifted=cv2.warpAffine(a,np.float32([[1,0,20],[0,1,12]]),(640,480))
        gain=np.linspace(.15,1.1,640)[None,:]
        b=np.clip(shifted.astype(float)*gain+18,0,255).astype(np.uint8)
        blank=np.zeros_like(a)
        self.assertTrue(np.array_equal(normalize_geometry_luminance(blank),blank))
        self.assertEqual(normalize_geometry_luminance(a).shape,a.shape)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);rows=[]
            for i,img in enumerate([a,b,blank]):
                name=f'{i}.png';self.assertTrue(cv2.imwrite(str(p/name),img))
                rows.append({'name':name,'sha256':sha((p/name).read_bytes()),'quality_flags':[]})
            before=[sha((p/r['name']).read_bytes()) for r in rows]
            result=assess_overlap(p,rows)
            self.assertEqual(len(result['links']),1)
            self.assertEqual(result['links'][0]['photometric_mode'],'local_illumination_normalized')
            self.assertGreaterEqual(result['links'][0]['inliers'],30)
            self.assertEqual(result['isolated_views'],1)
            self.assertEqual(before,[sha((p/r['name']).read_bytes()) for r in rows])
