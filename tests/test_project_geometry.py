import copy
import math
import tempfile
import unittest
from pathlib import Path
import cadquery as cq
from ezcad.kernel import rebuild, preview, export_model

class ProjectGeometry(unittest.TestCase):
    def base(self):
        return {'version':1,'units':'mm','features':[
            {'id':'s','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':40,'h':20},
            {'id':'e','type':'extrude','sketch':'s','distance':10}]}
    def test_actual_edges_project_to_offset_plane_and_drive_profile(self):
        doc=self.base()
        refs=[r for r in preview(doc)['edge_refs'] if r.get('topology',{}).get('role',[None]*3)[2]=='max']
        self.assertEqual(len(refs),4)
        doc['features'].extend([
            {'id':'d','type':'datum_plane','plane':'XY','offset':20},
            {'id':'p','type':'sketch','kind':'polygon','plane':'XY','offset':0,'datum_ref':'d',
             'points':[],'projection_source':'e','projected_edges':refs,'projection_profile':True},
            {'id':'e2','type':'extrude','sketch':'p','distance':5}])
        self.assertAlmostEqual(rebuild(doc).Volume(),12000)
        doc['features'][0]['w']=60
        self.assertAlmostEqual(rebuild(doc).Volume(),18000)
        data=preview(doc)
        self.assertEqual(len(data['projected_geometry']['p']),4)
        self.assertEqual(len(data['sketch_frames']['p']['points']),4)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'p.dxf'
            export_model(doc,path,'DXF','p')
            self.assertGreater(path.stat().st_size,100)
        bad=copy.deepcopy(doc);bad['features'][1]['suppressed']=True
        with self.assertRaisesRegex(ValueError,'Projection source'):
            rebuild(bad)
    def test_perpendicular_projection_has_exact_local_coordinates(self):
        doc=self.base()
        ref=next(r for r in preview(doc)['edge_refs'] if r.get('topology',{}).get('role')==['min','min','mid'])
        doc['features'].append({'id':'p','type':'sketch','kind':'circle','plane':'XZ','x':0,'y':0,'r':2,
                                'projection_source':'e','projected_edges':[ref]})
        points=preview(doc)['projected_geometry']['p'][0]['points']
        self.assertEqual(sorted(tuple(round(x,6) for x in p) for p in points),[(-20.,0.),(-20.,10.)])
    def test_circular_edge_link(self):
        doc=self.base();doc['features'][0].update(kind='circle',r=5)
        ref=next(r for r in preview(doc)['edge_refs'] if r.get('topology',{}).get('role')==['ring-max'])
        doc['features'].extend([{'id':'p','type':'sketch','kind':'circle','plane':'XY','offset':20,
                                 'x':0,'y':0,'r':1,'projection_source':'e','projected_edges':[ref],'projection_profile':True},
                                {'id':'e2','type':'extrude','sketch':'p','distance':5}])
        doc['features'][0]['r']=7
        self.assertAlmostEqual(rebuild(doc).Volume(),math.pi*49*15,places=5)

    def test_datum_after_source_preserves_projection_identity(self):
        doc=self.base()
        doc['features'].append({'id':'d','type':'datum_plane','plane':'XY','offset':20})
        data=preview(doc)
        self.assertEqual(data['projection_source'],'e')
        self.assertTrue(all('topology' in r for r in data['edge_refs']))
        refs=[r for r in data['edge_refs'] if r['topology']['role'][2]=='max']
        doc['features'].append({'id':'p','type':'sketch','kind':'polygon','plane':'XY','datum_ref':'d',
                                'points':[],'projection_source':'e','projected_edges':refs,'projection_profile':True})
        doc['features'][0]['w']=60
        pts=preview(doc)['sketch_frames']['p']['points']
        self.assertEqual(max(p[0] for p in pts)-min(p[0] for p in pts),60)
        # Detach the exact resolved polygon and verify its downstream geometry
        # remains unchanged when the upstream source is edited again.
        f=doc['features'][-1]
        f['points']=pts
        for key in ('projection_source','projected_edges','projection_profile'):del f[key]
        doc['features'][0]['w']=80
        doc['features'].append({'id':'e2','type':'extrude','sketch':'p','distance':5})
        self.assertAlmostEqual(rebuild(doc).Volume(),80*20*10+60*20*5)
