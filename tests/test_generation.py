import base64,io,json,math,struct,unittest
from PIL import Image,ImageDraw
from ezcad.generation import execute,photo_reference,sha
from ezcad.auto_sketch import trace
from ezcad.kernel import rebuild

def raster():
    im=Image.new('RGB',(200,120),'white');d=ImageDraw.Draw(im)
    d.rectangle((20,20,180,100),fill='black');d.rectangle((80,40,120,80),fill='white')
    b=io.BytesIO();im.save(b,format='PNG');return b.getvalue()

def drawing():
    stream=b'30 30 100 60 re S\n90 60 m 90 65.522847 85.522847 70 80 70 c 74.477153 70 70 65.522847 70 60 c 70 54.477153 74.477153 50 80 50 c 85.522847 50 90 54.477153 90 60 c h S\n'
    objs=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 160 120] /Resources << >> /Contents 4 0 R >>',b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'endstream']
    buf=b'%PDF-1.4\n';offs=[0]
    for i,obj in enumerate(objs,1):offs.append(len(buf));buf+=str(i).encode()+b' 0 obj\n'+obj+b'\nendobj\n'
    xref=len(buf);buf+=b'xref\n0 5\n0000000000 65535 f \n'+b''.join(f'{o:010d} 00000 n \n'.encode() for o in offs[1:])+b'trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n'+str(xref).encode()+b'\n%%EOF\n';return buf

class Generation(unittest.TestCase):
    def test_trace_native_extrude(self):
        raw=raster();r=trace(raw,100,'XZ',5);p=r['profiles'][0]
        self.assertEqual(len(p['holes']),1);self.assertEqual(len(p['points']),4)
        self.assertEqual(base64.b64decode(r['reference']['source']),raw)
        s={'id':'s','type':'sketch','kind':'polygon','plane':r['plane'],'offset':r['offset'],'points':p['points'],'holes':p['holes']}
        shape=rebuild({'version':1,'features':[s,{'id':'e','type':'extrude','sketch':'s','distance':5}]})
        self.assertTrue(shape.isValid());self.assertAlmostEqual(shape.Volume(),13897.5,places=5)
    def test_invalid_hole(self):
        s={'id':'s','type':'sketch','kind':'polygon','points':[[0,0],[10,0],[10,10],[0,10]],'holes':[[[8,8],[12,8],[12,12],[8,12]]]}
        with self.assertRaises(ValueError):rebuild({'version':1,'features':[s]})
    def test_pdf(self):
        raw=base64.b64encode(drawing()).decode();r=execute({'operation':'pdf_inspect','source':raw});p={p['kind']:p['id'] for p in r['profiles']}
        self.assertIn('rectangle',p);self.assertIn('circle',p)
        result=execute({'operation':'pdf_model','source':raw,'outer_id':p['rectangle'],'holes':[p['circle']],'reference_width_mm':100,'thickness_mm':5})
        self.assertTrue(result['review_required']);self.assertAlmostEqual(result['volume_mm3'],(6000-math.pi*100)*5,places=5)
    def test_original_bytes(self):
        raw=raster();glb=photo_reference(raw,100);length=struct.unpack_from('<I',glb,12)[0];g=json.loads(glb[20:20+length]);v=g['bufferViews'][g['images'][0]['bufferView']];start=20+length+8+v['byteOffset']
        self.assertEqual(glb[start:start+v['byteLength']],raw);self.assertEqual(g['asset']['extras']['source_sha256'],sha(raw))
    def test_no_implicit_estimate(self):
        with self.assertRaises(ValueError):execute({'operation':'photo_mesh','source':base64.b64encode(raster()).decode()})
    def test_empty_trace(self):
        with self.assertRaises(ValueError):trace(raster(),100,threshold=0)

    def test_sketch_relations(self):
        p=[[0,0],[10,1],[11,10],[0,10]]
        r=execute({'operation':'sketch_relations','points':p,'constraints':[{'type':'horizontal','i':0},{'type':'vertical','i':1},{'type':'length','i':0,'value':10}]})
        a,b,c,d=r['points'];self.assertAlmostEqual(a[1],b[1],places=5);self.assertAlmostEqual(b[0],c[0],places=5);self.assertAlmostEqual(math.dist(a,b),10,places=5)


    def test_text_edit_preserves_native_features(self):
        base=execute({'operation':'text_plan','prompt':'Create a plate 6 x 4 x 0.25 in'})['model']
        base['units']='in'
        base['parameters']={'plateWidth':{'feature':'text-s1','field':'w','expression':''}}
        before=json.dumps(base,sort_keys=True)
        result=execute({'operation':'text_edit_plan','prompt':'Set thickness to 1/2 in','model':base,'feature_id':'text-e1'})
        self.assertEqual(json.dumps(base,sort_keys=True),before)
        edited=result['model']
        self.assertEqual(edited['features'][0],base['features'][0])
        self.assertEqual(edited['parameters'],base['parameters'])
        self.assertEqual(edited['features'][1]['id'],'text-e1')
        self.assertEqual(edited['features'][1]['sketch'],'text-s1')
        self.assertAlmostEqual(edited['features'][1]['distance'],12.7)
        self.assertAlmostEqual(result['volume_mm3'],2*result['previous_volume_mm3'],places=5)
        self.assertTrue(rebuild(json.loads(json.dumps(edited))).isValid())

    def test_text_edit_circle_diameter_and_rejections(self):
        base=execute({'operation':'text_plan','prompt':'cylinder 30 x 50 mm'})['model']
        def edit(prompt,feature='text-s1'):
            return execute({'operation':'text_edit_plan','prompt':prompt,'model':base,'feature_id':feature})
        result=edit('Set diameter to 1 1/2 in')
        self.assertAlmostEqual(result['model']['features'][0]['r'],19.05)
        self.assertAlmostEqual(result['change']['before_mm'],30)
        self.assertAlmostEqual(result['change']['after_mm'],38.1)
        for prompt in ('Set width to 2 in','Set diameter to 0','Set diameter to 1/0 in','Set diameter to 2 in; execute code'):
            with self.assertRaises(ValueError):edit(prompt)
        with self.assertRaises(ValueError):edit('Set diameter to 2 in','missing')
        base['parameters']={'radius':{'feature':'text-s1','field':'r','expression':'15 mm'}}
        with self.assertRaisesRegex(ValueError,'equation-driven'):edit('Set diameter to 2 in')


    def test_text_hole_boss_and_cutout_native_volume(self):
        base=execute({'operation':'text_plan','prompt':'plate 100 x 80 x 10 mm'})['model']
        original=json.dumps(base,sort_keys=True)
        def edit(prompt,model=base):
            return execute({'operation':'text_edit_plan','prompt':prompt,'model':model,'feature_id':'text-e1'})
        hole=edit('Add a 10 mm through-hole at 20, 0 mm')
        self.assertAlmostEqual(hole['previous_volume_mm3']-hole['volume_mm3'],math.pi*25*10,places=5)
        boss=edit('Add a boss 20 x 5 mm at center',hole['model'])
        self.assertAlmostEqual(boss['volume_mm3']-hole['volume_mm3'],math.pi*100*5,places=5)
        self.assertEqual(boss['model']['features'][:-2],hole['model']['features'])
        self.assertEqual(boss['model']['features'][-1]['operation'],'join')
        # Test a through cutout separately on the original flat plate.
        cut=edit('Add a rectangular cutout 15 x 10 mm at -20, 0 mm')
        self.assertAlmostEqual(cut['previous_volume_mm3']-cut['volume_mm3'],1500,places=5)
        self.assertEqual(cut['model']['features'][-1]['operation'],'cut')
        self.assertTrue(rebuild(json.loads(json.dumps(cut['model']))).isValid())
        self.assertEqual(json.dumps(base,sort_keys=True),original)
        for prompt in ('Add a boss 20 x 5 mm at 100, 0 mm','Add a boss 20 x 5 mm at 48, 0 mm',
                       'Add a rectangular cutout 15 x 10 mm at 49, 0 mm',
                       'Add a 10 mm through-hole at 49, 0 mm'):
            with self.assertRaises(ValueError):edit(prompt)


    def test_reconstruction_quality_real_glb(self):
        import trimesh
        from ezcad.generation import reconstruction_quality
        raw=trimesh.creation.box(extents=[2,4,8]).export(file_type='glb')
        before=sha(raw)
        q=reconstruction_quality(raw)
        self.assertEqual(q['source_sha256'],before)
        self.assertEqual(sha(raw),before)
        self.assertEqual(q['triangles'],12)
        self.assertEqual(q['vertices'],8)
        self.assertEqual(q['components'],1)
        self.assertTrue(q['watertight'])
        self.assertTrue(q['winding_consistent'])
        self.assertEqual(q['degenerate_faces'],0)
        for actual, expected in zip(q['normalized_bounds_mm'], [25.,100.,50.]):
            self.assertAlmostEqual(actual, expected, places=9)
        self.assertAlmostEqual(q['volume_mm3'],125000.)
        self.assertFalse(q['physical_scale_verified'])

    def test_reconstruction_quality_rejects_reference_and_budget(self):
        from ezcad.generation import reconstruction_quality
        from ezcad.hybrid import MAX_MESH_BYTES
        with self.assertRaisesRegex(ValueError,'three-dimensional'):
            reconstruction_quality(photo_reference(raster(),100))
        with self.assertRaisesRegex(ValueError,'byte budget'):
            reconstruction_quality(b'0'*(MAX_MESH_BYTES+1))

    def test_reconstruction_quality_open_surface(self):
        import trimesh
        from ezcad.generation import reconstruction_quality
        mesh=trimesh.creation.box()
        mesh.update_faces(list(range(11)))
        raw=mesh.export(file_type='glb')
        q=reconstruction_quality(raw)
        self.assertFalse(q['watertight'])
        self.assertIsNone(q['volume_mm3'])
        self.assertEqual(q['triangles'],11)

    def test_inference_preparation_preserves_alpha_and_source(self):
        from ezcad.generation import prepare_photo_input
        im=Image.new('RGBA',(100,80),(255,0,0,0))
        ImageDraw.Draw(im).rectangle((30,20,69,59),fill=(0,200,0,255))
        buf=io.BytesIO();im.save(buf,format='PNG');raw=buf.getvalue()
        prepared,receipt=prepare_photo_input(raw)
        self.assertEqual(receipt['source_sha256'],sha(raw))
        self.assertEqual(receipt['inference_sha256'],sha(prepared))
        self.assertEqual(receipt['method'],'supplied_alpha_on_gray')
        with Image.open(io.BytesIO(prepared)) as out:
            self.assertEqual(out.mode,'RGB')
            self.assertEqual(out.size,(48,48))
            self.assertEqual(out.getpixel((0,0)),(128,128,128))
            self.assertEqual(out.getpixel((24,24)),(0,200,0))
        opaque=raster()
        self.assertEqual(prepare_photo_input(opaque)[0],opaque)
        blank=io.BytesIO();Image.new('RGBA',(10,10)).save(blank,format='PNG')
        with self.assertRaisesRegex(ValueError,'no visible foreground'):
            prepare_photo_input(blank.getvalue())

    def test_text_flange_native_revolve(self):
        result=execute({'operation':'text_plan','prompt':'Create a stepped flange 80 x 50 x 24 x 8 x 30 mm'})
        model=result['model']
        self.assertEqual(result['dimensions_mm'],[80,50,24,8,30])
        self.assertEqual([f['type'] for f in model['features']],['sketch','revolve'])
        self.assertEqual(model['features'][0]['plane'],'XZ')
        self.assertEqual(model['features'][1]['angle'],360)
        expected=math.pi*((40**2-12**2)*8+(25**2-12**2)*22)
        self.assertAlmostEqual(result['volume_mm3'],expected,places=6)
        reopened=json.loads(json.dumps(model))
        shape=rebuild(reopened)
        self.assertTrue(shape.isValid())
        self.assertEqual(len(shape.Solids()),1)
        box=shape.BoundingBox()
        for actual, target in zip((box.xlen,box.ylen,box.zlen),(80,80,30)):
            self.assertAlmostEqual(actual,target,places=6)
        # Change the editable radial sketch, not a tessellated output.
        for point in reopened['features'][0]['points']:
            if point[1]==30:point[1]=40
        edited=rebuild(reopened)
        self.assertTrue(edited.isValid())
        self.assertAlmostEqual(edited.Volume()-shape.Volume(),math.pi*(25**2-12**2)*10,places=6)
        self.assertEqual(model['features'][0]['points'][-1][1],30)

    def test_text_flange_units_and_rejections(self):
        r=execute({'operation':'text_plan','prompt':'flange 3 x 2 x 1 x 1/4 x 1 1/2'})
        for actual,target in zip(r['dimensions_mm'],[76.2,50.8,25.4,6.35,38.1]):
            self.assertAlmostEqual(actual,target)
        for bad in ('flange 80 x 50 x 50 x 8 x 30 mm',
                    'flange 80 x 90 x 24 x 8 x 30 mm',
                    'flange 80 x 50 x 24 x 30 x 30 mm',
                    'flange 80 x 50 x 0 x 8 x 30 mm',
                    'flange 80 x 50 x 24 x 1/0 x 30 mm',
                    'flange 80 x 50 x 24 x 8 mm',
                    'flange 80 x 50 x 24 x 8 x 30 mm; run code'):
            with self.assertRaises(ValueError):execute({'operation':'text_plan','prompt':bad})

    def test_text_flange_bolt_circle_native_pattern(self):
        result=execute({'operation':'text_plan','prompt':'flange 80 x 50 x 24 x 8 x 30 mm with 6 holes diameter 6 mm on 65 mm bolt circle'})
        features=result['model']['features']
        self.assertEqual([f['type'] for f in features],['sketch','revolve','hole','circular_pattern'])
        self.assertEqual(features[3]['source'],features[2]['id'])
        self.assertEqual(features[3]['count'],6)
        self.assertEqual(features[3]['axis'],'Z')
        self.assertEqual(features[2]['depth'],8)
        self.assertEqual(result['bolt_pattern']['minimum_ligament_mm'],4.5)
        expected=math.pi*((40**2-12**2)*8+(25**2-12**2)*22)-6*math.pi*3**2*8
        self.assertAlmostEqual(result['volume_mm3'],expected,places=6)
        reopened=json.loads(json.dumps(result['model']))
        reopened['features'][3]['count']=8
        edited=rebuild(reopened)
        self.assertTrue(edited.isValid())
        self.assertAlmostEqual(edited.Volume(),expected-2*math.pi*3**2*8,places=6)
        self.assertEqual(features[3]['count'],6)

    def test_text_flange_bolt_circle_units_and_validation(self):
        r=execute({'operation':'text_plan','prompt':'flange 3 x 1 1/2 x 1 x 1/4 x 1 with 4 holes diameter 1/4 on 2 1/4 bolt circle'})
        self.assertAlmostEqual(r['bolt_pattern']['diameter_mm'],6.35)
        self.assertAlmostEqual(r['bolt_pattern']['pitch_circle_diameter_mm'],57.15)
        mixed=execute({'operation':'text_plan','prompt':'flange 80 x 50 x 24 x 8 x 30 mm with 6 holes diameter 1/4 in on 65 bolt circle'})
        self.assertAlmostEqual(mixed['bolt_pattern']['diameter_mm'],6.35)
        self.assertAlmostEqual(mixed['bolt_pattern']['pitch_circle_diameter_mm'],65)
        for bad in ('1 holes diameter 6 on 65 bolt circle','33 holes diameter 6 on 65 bolt circle',
                    '6 holes diameter 8 on 74 bolt circle','6 holes diameter 8 on 55 bolt circle',
                    '32 holes diameter 7 on 65 bolt circle','6 holes diameter 1/0 on 65 bolt circle'):
            with self.assertRaises(ValueError):
                execute({'operation':'text_plan','prompt':'flange 80 x 50 x 24 x 8 x 30 mm with '+bad})

    def test_opaque_photo_preserves_aspect_and_exif(self):
        from ezcad.photo_conditioning import prepare_photo_input
        im=Image.new('RGB',(320,80),(12,34,56))
        b=io.BytesIO();im.save(b,format='PNG');raw=b.getvalue()
        self.assertEqual(prepare_photo_input(raw)[0],raw)
        data,receipt=prepare_photo_input(raw,remove_background=False)
        self.assertEqual(receipt['source_sha256'],sha(raw))
        self.assertEqual(receipt['content_dimensions'],[320,80])
        self.assertFalse(receipt['requires_background_removal'])
        with Image.open(io.BytesIO(data)) as output:
            self.assertEqual(output.size,(320,320))
            self.assertEqual(output.getpixel((0,0)),(128,128,128))
            self.assertEqual(output.getpixel((160,160)),(12,34,56))
        exif=Image.Exif();exif[274]=6
        b=io.BytesIO();im.save(b,format='JPEG',exif=exif);raw=b.getvalue()
        data,receipt=prepare_photo_input(raw)
        self.assertTrue(receipt['exif_orientation_applied'])
        self.assertTrue(receipt['requires_background_removal'])
        self.assertEqual(receipt['source_sha256'],sha(raw))
        self.assertEqual(receipt['inference_dimensions'],[80,320])
        data,receipt=prepare_photo_input(raw,remove_background=False)
        self.assertEqual(receipt['content_dimensions'],[80,320])
        self.assertEqual(receipt['inference_dimensions'],[320,320])
        for bad in (0,float('nan'),True):
            with self.assertRaises(ValueError):prepare_photo_input(raw,bad)


    def test_geometry_only_default_api_and_python(self):
        from unittest.mock import patch
        import inspect
        import trimesh
        from ezcad.generation import photo_mesh
        self.assertIs(inspect.signature(photo_mesh).parameters['geometry_only'].default,True)
        req={'operation':'photo_mesh','source':base64.b64encode(raster()).decode(),'allow_estimate':True}
        data=trimesh.creation.box().export(file_type='glb')
        with patch('ezcad.generation.photo_mesh',return_value=(data,{})) as infer:
            execute(req)
            self.assertIs(infer.call_args.kwargs['geometry_only'],True)
            execute({**req,'geometry_only':False})
            self.assertIs(infer.call_args.kwargs['geometry_only'],False)
