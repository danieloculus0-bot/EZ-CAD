import math
import unittest
from ezcad.vector_hole_patterns import pattern_from_centers,proposals,native_plate_plan
from ezcad.mechanical_reconstruct import compile_assembly
from ezcad.kernel import rebuild


class VectorHolePatterns(unittest.TestCase):
    def test_linear_and_centered_bolt_circle(self):
        p=pattern_from_centers([[4,5],[-4,5],[0,5]])
        self.assertEqual((p['type'],p['axis'],p['count'],p['spacing_mm']),('linear','X',3,4))
        p=pattern_from_centers([[20,0],[0,20],[-20,0],[0,-20]])
        self.assertEqual((p['type'],p['count'],p['radius_mm']),('circular',4,20))
        self.assertEqual(pattern_from_centers([[0,0],[1,2],[3,4]])['status'],'no_supported_pattern')
        self.assertEqual(pattern_from_centers([[0,0],[0,0]])['status'],'ambiguous_duplicate_centers')

    def fixture(self):
        profiles=[{'id':0,'kind':'rectangle','bounds_pt':[0,0,100,80]}]
        for i,x in enumerate([20,40,60,80],1):
            profiles.append({'id':i,'kind':'circle','bounds_pt':[x-3,37,x+3,43]})
        return profiles

    def test_callout_to_native_pattern_and_exact_volume(self):
        p=proposals(self.fixture(),'4X DIA 6 THRU',0,100,'mm')
        self.assertEqual(p['proposals'][0]['status'],'candidate_count_match')
        self.assertEqual(p['proposals'][0]['pattern']['spacing_mm'],20)
        with self.assertRaises(ValueError):native_plate_plan(p,5)
        req=native_plate_plan(p,5,True)
        out=compile_assembly(req,'fixture')
        part=out['part_definitions']['plate']
        self.assertEqual(part['features'][-1]['type'],'linear_pattern')
        self.assertAlmostEqual(rebuild(part).Volume(),100*80*5-4*math.pi*3**2*5,places=5)

    def test_conflicting_or_missing_counts_never_auto_compile(self):
        for text in ('3X DIA 6 THRU','4X DIA 6 THRU\n4X DIA 6 THRU'):
            p=proposals(self.fixture(),text,0,100,'mm')
            with self.assertRaises(ValueError):native_plate_plan(p,5,True)


    def test_second_dimension_detects_nonuniform_scale(self):
        good=proposals(self.fixture(),'4X DIA 6 THRU',0,100,'mm',reference_length_mm=80)
        self.assertEqual(good['scale_check']['status'],'consistent')
        self.assertEqual(good['scale_check']['residual_mm'],0)
        native_plate_plan(good,5,True)
        bad=proposals(self.fixture(),'4X DIA 6 THRU',0,100,'mm',reference_length_mm=75)
        self.assertEqual(bad['scale_check']['status'],'conflicting_references')
        self.assertEqual(bad['scale_check']['residual_mm'],5)
        with self.assertRaisesRegex(ValueError,'references disagree'):
            native_plate_plan(bad,5,True)
        for invalid in (True,0,-1,float('nan')):
            with self.assertRaises(ValueError):
                proposals(self.fixture(),'4X DIA 6 THRU',0,100,'mm',reference_length_mm=invalid)

    def test_pdf_bytes_to_reviewed_native_plate_and_step(self):
        import base64
        import hashlib
        import tempfile
        from pathlib import Path
        from ezcad.generation import execute
        from ezcad.kernel import export_model
        import cadquery as cq
        # Synthetic PDF, actual vector paths and embedded text, no OCR or mock.
        stream=b'20 20 100 80 re S\n'
        for x in (40,60,80,100):
            y=60;r=3;k=r*.552284749831
            stream+=f'{x+r} {y} m {x+r} {y+k} {x+k} {y+r} {x} {y+r} c {x-k} {y+r} {x-r} {y+k} {x-r} {y} c {x-r} {y-k} {x-k} {y-r} {x} {y-r} c {x+k} {y-r} {x+r} {y-k} {x+r} {y} c h S\n'.encode()
        stream+=b'BT /F1 10 Tf 20 110 Td (4X DIA 6 THRU) Tj ET\n'
        objs=[b'<< /Type /Catalog /Pages 2 0 R >>',
              b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
              b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 160 140] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',
              b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'endstream',
              b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
        raw=b'%PDF-1.4\n';offsets=[]
        for i,obj in enumerate(objs,1):
            offsets.append(len(raw));raw+=f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n'
        xref=len(raw)
        raw+=b'xref\n0 6\n0000000000 65535 f \n'+b''.join(f'{o:010d} 00000 n \n'.encode() for o in offsets)+b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+str(xref).encode()+b'\n%%EOF\n'
        src=base64.b64encode(raw).decode()
        info=execute({'operation':'pdf_inspect','source':src})
        outer=next(p['id'] for p in info['profiles'] if p['kind']=='rectangle')
        opts=dict(outer_id=outer,reference_width_mm=100,reference_length_mm=80,drawing_units='mm')
        inspected=execute({'operation':'pdf_inspect','source':src,'hole_patterns':opts})
        group=inspected['hole_patterns']['proposals'][0]
        self.assertEqual(group['pattern']['count'],4)
        self.assertAlmostEqual(group['pattern']['spacing_mm'],20)
        req=dict(operation='pdf_native_plate',source=src,thickness_mm=5,reviewed=True,**opts)
        out=execute(req)
        self.assertEqual(out['source_sha256'],hashlib.sha256(raw).hexdigest())
        self.assertEqual(out['vector_evidence']['scale_check']['status'],'consistent')
        part=out['part_definitions']['plate']
        expected=40000-4*math.pi*9*5
        self.assertAlmostEqual(rebuild(part).Volume(),expected,places=5)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'plate.step'
            export_model(part,path,'STEP')
            imported=cq.importers.importStep(str(path)).val()
            self.assertAlmostEqual(imported.Volume(),expected,places=4)
            self.assertTrue(imported.isValid())
        with self.assertRaisesRegex(ValueError,'references disagree'):
            execute({**req,'reference_length_mm':75})


    def test_reviewed_same_diameter_groups_preserve_counts_and_positions(self):
        profiles=[{'id':0,'kind':'rectangle','bounds_pt':[0,0,100,80]}]
        for i,(x,y) in enumerate([(20,20),(40,20),(60,60),(80,60)],1):
            profiles.append({'id':i,'kind':'circle','bounds_pt':[x-3,y-3,x+3,y+3]})
        text='2X DIA 6 THRU\n2X DIA 6 THRU'
        ambiguous=proposals(profiles,text,0,100,'mm')
        with self.assertRaises(ValueError):native_plate_plan(ambiguous,5,True)
        selected=[{'callout_index':0,'profile_ids':[1,2]},
                  {'callout_index':1,'profile_ids':[3,4]}]
        p=proposals(profiles,text,0,100,'mm',reviewed_associations=selected)
        self.assertEqual(p['unassigned_circle_candidates'],[])
        self.assertEqual([r['association_basis'] for r in p['proposals']],['reviewed_selection']*2)
        self.assertEqual([r['pattern']['seed_mm'] for r in p['proposals']],[[-30.,20.],[10.,-20.]])
        out=compile_assembly(native_plate_plan(p,5,True),'fixture')
        part=out['part_definitions']['plate']
        self.assertEqual(sum(f['type']=='linear_pattern' for f in part['features']),2)
        self.assertAlmostEqual(rebuild(part).Volume(),40000-4*math.pi*9*5,places=5)
        # A single reviewed group can disambiguate the remaining one.
        partial=proposals(profiles,text,0,100,'mm',reviewed_associations=selected[:1])
        self.assertEqual([r['status'] for r in partial['proposals']],['candidate_count_match']*2)
        for bad in ([{'callout_index':0,'profile_ids':[1,1]}],
                    [{'callout_index':0,'profile_ids':[1]}],
                    [{'callout_index':0,'profile_ids':[1,99]}],
                    [{'callout_index':0,'profile_ids':[1,2]},{'callout_index':1,'profile_ids':[2,3]}],
                    [{'callout_index':True,'profile_ids':[1,2]}]):
            with self.assertRaises(ValueError):
                proposals(profiles,text,0,100,'mm',reviewed_associations=bad)
        profiles[1]['bounds_pt']=[16,16,24,24]
        with self.assertRaisesRegex(ValueError,'quantity and diameter'):
            proposals(profiles,text,0,100,'mm',reviewed_associations=selected)
