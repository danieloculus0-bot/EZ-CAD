"""Persistent rectangular extrusion references through native CAD edits."""
import copy
import json
import unittest
from ezcad.kernel import rebuild, preview
from ezcad.topology import prism_context, resolve_persistent


def part():
    return {'version':1,'units':'in','features':[
        {'id':'s','type':'sketch','kind':'rectangle','x':0,'y':0,'w':40,'h':20},
        {'id':'e','type':'extrude','sketch':'s','distance':10}]}


class PersistentPrismReferences(unittest.TestCase):
    def test_chamfer_survives_driving_dimensions_and_save_reopen(self):
        doc = part()
        data = preview(doc)
        self.assertTrue(all('topology' in r for r in data['edge_refs']))
        self.assertTrue(all('topology' in f['ref'] for f in data['face_meshes']))
        refs = data['edge_refs']
        edge = next(r for r in refs if r['topology']['role'] == ['min','max','mid'])
        doc['features'].append({'id':'c','type':'chamfer','size':2,'edge_refs':[edge]})
        self.assertAlmostEqual(rebuild(doc).Volume(),7980)
        doc['parameters'] = {'width':{'feature':'s','field':'w','expression':'2'},
                             'depth':{'feature':'e','field':'distance','expression':'0.5'}}
        doc['features'][0]['x'] = 12
        reopened = json.loads(json.dumps(doc))
        shape = rebuild(reopened)
        self.assertTrue(shape.isValid())
        self.assertAlmostEqual(shape.Volume(),50.8*20*12.7-2*12.7,places=5)
        # Verify the selected corner, not just volume (other corners remove
        # the same amount). A point inside the old corner is now outside.
        from cadquery import Vector
        self.assertFalse(shape.isInside(Vector(12-25.4+.2,10-.2,6),1e-6))
        self.assertTrue(shape.isInside(Vector(12+25.4-.2,10-.2,6),1e-6))

    def test_face_shell_survives_width_height_and_offset_edit(self):
        doc = part()
        face = next(x['ref'] for x in preview(doc)['face_meshes']
                    if x['ref']['topology']['role'] == ['mid','mid','max'])
        doc['features'].append({'id':'sh','type':'shell','size':1,'face_ref':face})
        doc['features'][0].update(w=50,h=30,offset=5)
        doc['features'][1]['distance']=12
        shape=rebuild(doc)
        self.assertAlmostEqual(shape.Volume(),50*30*12-48*28*11,places=5)
        from cadquery import Vector
        self.assertTrue(shape.isInside(Vector(0,0,5.5),1e-6))
        self.assertFalse(shape.isInside(Vector(0,0,16.5),1e-6))

    def test_changed_provenance_and_tampered_signature_fail_closed(self):
        doc=part()
        edge=preview(doc)['edge_refs'][0]
        f={'id':'c','type':'chamfer','size':1,'edge_refs':[edge]}
        changed=copy.deepcopy(doc)
        changed['features'][1]['id']='replacement'
        changed['features'].append(f)
        with self.assertRaisesRegex(ValueError,'provenance changed'):
            rebuild(changed)
        changed=copy.deepcopy(doc)
        changed['features'][1]['distance']=-10
        changed['features'].append(f)
        with self.assertRaisesRegex(ValueError,'provenance changed'):
            rebuild(changed)
        changed=copy.deepcopy(doc)
        changed['features'].append(dict(f,edge_refs=[dict(edge,measure=1)]))
        with self.assertRaisesRegex(ValueError,'provenance changed'):
            rebuild(changed)
        changed=copy.deepcopy(doc)
        changed['features'].append({'id':'scale','type':'scale','factor':2})
        changed['features'].append(f)
        with self.assertRaisesRegex(ValueError,'provenance changed'):
            rebuild(changed)
        shape=rebuild(doc)
        context=prism_context(doc['features'],shape)
        obj=resolve_persistent(shape.Edges(),edge,context)
        with self.assertRaisesRegex(ValueError,'ambiguous'):
            resolve_persistent([obj,obj],edge,context)

    def test_legacy_exact_reference_and_other_shapes_unchanged(self):
        doc=part()
        old={k:v for k,v in preview(doc)['edge_refs'][0].items() if k!='topology'}
        doc['features'].append({'id':'c','type':'chamfer','size':1,'edge_refs':[old]})
        self.assertTrue(rebuild(doc).isValid())
        doc['features'][0]['x']=100
        with self.assertRaisesRegex(ValueError,'reselect'):
            rebuild(doc)
        doc=part()
        doc['features'][0].update(kind='ellipse',w=20,h=10)
        self.assertTrue(all('topology' not in r for r in preview(doc)['edge_refs']))


class PersistentCylinderReferences(unittest.TestCase):
    def cylinder(self,plane='XY',distance=10):
        doc=part()
        doc['features'][0].update(kind='circle',r=5,plane=plane)
        doc['features'][1]['distance']=distance
        return doc

    def test_cap_and_ring_roles_all_planes_and_signs(self):
        for plane in ('XY','XZ','YZ'):
            for distance in (-10,10):
                with self.subTest(plane=plane,distance=distance):
                    doc=self.cylinder(plane,distance)
                    data=preview(doc)
                    refs=[r for r in data['edge_refs'] if 'topology' in r]
                    self.assertEqual({r['topology']['role'][0] for r in refs},{'ring-min','ring-max'})
                    self.assertEqual({f['ref']['topology']['role'][0] for f in data['face_meshes']},{'cap-min','cap-max','wall'})
                    self.assertEqual(len(data['edge_refs']),3)

    def test_ring_chamfer_survives_radius_length_and_translation(self):
        import math
        from cadquery import Vector
        doc=self.cylinder()
        ring=next(r for r in preview(doc)['edge_refs']
                  if r.get('topology',{}).get('role')==['ring-max'])
        doc['features'].append({'id':'c','type':'chamfer','size':1,'edge_refs':[ring]})
        doc['features'][0].update(r=8,x=2,y=3,offset=4)
        doc['features'][1]['distance']=12
        shape=rebuild(json.loads(json.dumps(doc)))
        removed=math.pi*(8**2-(8**2+8*7+7**2)/3)
        self.assertAlmostEqual(shape.Volume(),math.pi*8**2*12-removed,places=5)
        self.assertTrue(shape.isInside(Vector(9.8,3,4.2),1e-6))
        self.assertFalse(shape.isInside(Vector(9.8,3,15.8),1e-6))

    def test_cylinder_cap_shell_survives_edit(self):
        import math
        doc=self.cylinder()
        cap=next(f['ref'] for f in preview(doc)['face_meshes']
                 if f['ref']['topology']['role']==['cap-max'])
        doc['features'].append({'id':'sh','type':'shell','size':1,'face_ref':cap})
        doc['features'][0]['r']=8
        doc['features'][1]['distance']=12
        self.assertAlmostEqual(rebuild(doc).Volume(),math.pi*(8**2*12-7**2*11),places=5)

    def test_profile_change_fails_closed(self):
        doc=self.cylinder()
        ring=next(r for r in preview(doc)['edge_refs'] if 'topology' in r)
        doc['features'][0].update(kind='rectangle',w=10,h=10)
        doc['features'].append({'id':'c','type':'chamfer','size':1,'edge_refs':[ring]})
        with self.assertRaisesRegex(ValueError,'provenance changed'):
            rebuild(doc)
