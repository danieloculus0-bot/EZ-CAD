"""Face-linked construction plane regeneration, independent of UI tessellation."""
import json
import unittest
from ezcad.kernel import preview, rebuild

def base():
    return {'version':1,'units':'in','features':[
        {'id':'s','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':40,'h':20,'offset':0},
        {'id':'e','type':'extrude','sketch':'s','distance':10}]}

def refs(doc):
    data=preview(doc)
    faces={tuple(f['ref']['topology']['role']):{'source':data['projection_source'],'ref':f['ref']} for f in data['face_meshes']}
    return faces

def datum(id,method,sources,offset=0):
    return {'id':id,'type':'datum_plane','name':id,'plane':'XY','offset':offset,'datum_method':method,'face_sources':sources}

class GraphicalWorkPlanes(unittest.TestCase):
    def test_offset_midplane_and_child_follow_parameter_edit(self):
        doc=base();r=refs(doc)
        top=r['mid','mid','max'];bottom=r['mid','mid','min']
        doc['features'] += [datum('off','face_offset',[top],6.35),datum('mid','midplane',[top,bottom]),
                            {'id':'child','type':'datum_plane','plane':'XY','datum_ref':'off','offset':2}]
        def origins(doc):
            return {f['id']:f['origin'][2] for f in preview(doc)['datums']}
        self.assertEqual({k:round(v,5) for k,v in origins(doc).items()},{'off':16.35,'mid':5,'child':18.35})
        doc=json.loads(json.dumps(doc))
        doc['parameters']={'thickness':{'feature':'e','field':'distance','expression':'1'}}
        self.assertEqual({k:round(v,5) for k,v in origins(doc).items()},{'off':31.75,'mid':12.7,'child':33.75})
        doc['features'].extend([{'id':'p','type':'sketch','kind':'rectangle','plane':'XY','datum_ref':'off','offset':0,'x':0,'y':0,'w':10,'h':5},
                                {'id':'pe','type':'extrude','sketch':'p','distance':2,'operation':'new_body'}])
        shape=rebuild(doc)
        self.assertEqual(len(shape.Solids()),2)
        self.assertAlmostEqual(shape.BoundingBox().zmax,33.75)

    def test_reject_invalid_midplanes_and_source(self):
        doc=base();r=refs(doc)
        top=r['mid','mid','max'];side=r['max','mid','mid']
        for sources,message in (([top,side],'parallel'),([top,top],'distinct')):
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError,message):
                    preview({**doc,'features':doc['features']+[datum('m','midplane',sources)]})
        bad={**top,'source':'missing'}
        with self.assertRaisesRegex(ValueError,'earlier active'):
            preview({**doc,'features':doc['features']+[datum('off','face_offset',[bad],2)]})

    def test_three_point_and_edge_angle_regenerate(self):
        import math
        doc=base();data=preview(doc);r=refs(doc)
        def edge(role):
            i=next(i for i,v in enumerate(data['edge_refs']) if v['topology']['role']==list(role))
            return {'source':'e','ref':data['edge_refs'][i]}
        a=edge(('mid','min','max'))
        b=edge(('min','mid','min'))
        pts=[dict(a,endpoint=0),dict(a,endpoint=1),dict(b,endpoint=1)]
        doc['features'] += [
            dict(datum('three','three_point',[]),point_sources=pts),
            dict(datum('angle','edge_angle',[r['mid','mid','max']]),edge_source=a,angle=30)]
        def check(doc,height):
            frames={f['id']:f for f in preview(doc)['datums']}
            n=frames['three']['normal']
            for p in [[-20,-10,height],[20,-10,height],[-20,10,0]]:
                self.assertAlmostEqual(sum((v-o)*w for v,o,w in zip(p,frames['three']['origin'],n)),0,places=6)
            f=frames['angle'];n=f['normal']
            self.assertAlmostEqual(n[2],math.cos(math.pi/6),places=6)
            self.assertAlmostEqual(n[1],-0.5,places=6)
            self.assertAlmostEqual(f['origin'][2],height,places=6)
        check(doc,10)
        doc=json.loads(json.dumps(doc));doc['features'][1]['distance']=20
        check(doc,20)
        bad=json.loads(json.dumps(doc))
        bad['features'][2]['point_sources'][2]=pts[0]
        with self.assertRaisesRegex(ValueError,'distinct'):
            preview(bad)
        bad=json.loads(json.dumps(doc))
        bad['features'][3]['edge_source']=b
        with self.assertRaisesRegex(ValueError,'lie in the reference plane'):
            preview(bad)

    def test_rib_on_associative_midplane(self):
        doc=base();r=refs(doc)
        doc['features'] += [
            datum('mid','midplane',[r['mid','mid','max'],r['mid','mid','min']]),
            {'id':'rib','type':'rib','datum_ref':'mid','plane':'XY','offset':0,
             'segments':[[[-10,0],[30,0]]],'thickness':2,'distance':15}]
        shape=rebuild(doc)
        self.assertEqual(len(shape.Solids()),1)
        self.assertAlmostEqual(shape.Volume(),8900,places=5)
        self.assertAlmostEqual(shape.BoundingBox().zmax,20,places=5)
        doc=json.loads(json.dumps(doc));doc['features'][1]['distance']=20
        shape=rebuild(doc)
        self.assertEqual(len(shape.Solids()),1)
        self.assertAlmostEqual(shape.Volume(),16600,places=5)
        self.assertAlmostEqual(shape.BoundingBox().zmax,25,places=5)

    def test_parallel_point_and_plane_offset_follow_parent(self):
        doc=base();r=refs(doc)
        data=preview(doc)
        edge=next(v for v in data['edge_refs'] if v['topology']['role']==['mid','min','max'])
        doc['features'] += [
            datum('parent','face_offset',[r['mid','mid','max']],2),
            dict(datum('offset','plane_offset',[],3),plane_source={'datum_ref':'parent'}),
            dict(datum('parallel','parallel_point',[]),plane_source={'origin_plane':'XY'},
                 point_source={'source':'e','ref':edge,'endpoint':0})]
        def check(doc,height):
            frames={f['id']:f for f in preview(doc)['datums']}
            self.assertAlmostEqual(frames['offset']['origin'][2],height+5)
            self.assertAlmostEqual(frames['parallel']['origin'][2],height)
            self.assertEqual(frames['parallel']['normal'],[0,0,1])
        check(doc,10)
        doc=json.loads(json.dumps(doc));doc['features'][1]['distance']=20
        check(doc,20)
        doc['features'][3]['plane_source']={'datum_ref':'missing'}
        with self.assertRaisesRegex(ValueError,'earlier active'):
            preview(doc)

    def test_coplanar_edges_regenerate_and_reject_skew(self):
        doc=base();data=preview(doc)
        def edge(role):
            ref=next(v for v in data['edge_refs'] if v['topology']['role']==list(role))
            return {'source':'e','ref':ref}
        a=edge(('mid','min','max'))
        b=edge(('mid','max','max'))
        c=edge(('min','mid','max'))
        skew=edge(('min','mid','min'))
        for second in (b,c):
            candidate=json.loads(json.dumps(doc))
            candidate['features'].append(dict(datum('edges','coplanar_edges',[]),edge_sources=[a,second]))
            for height in (10,20):
                candidate['features'][1]['distance']=height
                frame=next(x for x in preview(candidate)['datums'] if x['id']=='edges')
                self.assertAlmostEqual(frame['origin'][2],height)
                self.assertAlmostEqual(abs(frame['normal'][2]),1)
        for second,message in ((a,'distinct'),(skew,'skew')):
            candidate={**doc,'features':doc['features']+[dict(datum('edges','coplanar_edges',[]),edge_sources=[a,second])]}
            with self.assertRaisesRegex(ValueError,message):
                preview(candidate)

    def test_coplanar_supporting_lines(self):
        import cadquery as cq
        from ezcad.datum import coplanar_edge_plane
        v=cq.Vector
        with self.assertRaisesRegex(ValueError,'Collinear'):
            coplanar_edge_plane(v(0,0,0),v(1,0,0),v(2,0,0),v(3,0,0))
        p=coplanar_edge_plane(v(0,0,0),v(1,0,0),v(2,2,2),v(3,2,2))
        self.assertAlmostEqual(abs(p.zDir.y),2**-.5)
        self.assertAlmostEqual(abs(p.zDir.z),2**-.5)

    def test_curved_datums_follow_radius_and_height(self):
        import math
        doc=base()
        doc['features'][0].update(kind='circle',r=10)
        data=preview(doc)
        top=next(v for v in data['edge_refs'] if v.get('topology',{}).get('role')==['ring-max'])
        wall=next(v['ref'] for v in data['face_meshes'] if v['ref']['kind']=='CYLINDER')
        source={'source':'e','ref':top}
        doc['features'] += [
            dict(datum('normal','curve_normal',[]),curve_source=source,curve_fraction=.25),
            dict(datum('tangent','face_tangent',[]),curve_source=source,curve_fraction=.25,
                 tangent_face_source={'source':'e','ref':wall})]
        for radius,height in ((10,10),(15,20)):
            doc=json.loads(json.dumps(doc))
            doc['features'][0]['r']=radius;doc['features'][1]['distance']=height
            frames={f['id']:f for f in preview(doc)['datums']}
            normal,tangent=frames['normal'],frames['tangent']
            for f in (normal,tangent):
                self.assertAlmostEqual(math.hypot(*f['origin'][:2]),radius)
                self.assertAlmostEqual(f['origin'][2],height)
                self.assertAlmostEqual(f['normal'][2],0)
            self.assertAlmostEqual(sum(x*y for x,y in zip(normal['normal'],tangent['normal'])),0)
            self.assertAlmostEqual(sum(x*y for x,y in zip(tangent['origin'][:2],tangent['normal'][:2])),radius)
        doc['features'][2]['curve_fraction']=1.1
        with self.assertRaisesRegex(ValueError,'between 0 and 100'):
            preview(doc)

    def test_tangent_requires_boundary_and_curved_face(self):
        import cadquery as cq
        from ezcad.datum import tangent_face_plane
        shape=cq.Workplane('XY').circle(10).extrude(20).val()
        wall=next(f for f in shape.Faces() if f.geomType()=='CYLINDER')
        cap=next(f for f in shape.Faces() if f.geomType()=='PLANE')
        ring=next(e for e in wall.Edges() if e.geomType()=='CIRCLE')
        unrelated=cq.Edge.makeLine(cq.Vector(10,0,0),cq.Vector(10,0,20))
        with self.assertRaisesRegex(ValueError,'boundary edge'):
            tangent_face_plane(wall,unrelated,.5)
        with self.assertRaisesRegex(ValueError,'curved face'):
            tangent_face_plane(cap,ring,.5)

    def test_world_sketch_associative_plane_and_vertex_sources(self):
        doc=base();data=preview(doc)
        r=refs(doc)
        top=next(v for v in data['edge_refs'] if v['topology']['role']==['mid','min','max'])
        doc['features'] += [
            datum('plane','face_offset',[r['mid','mid','max']],5),
            {'id':'path1','type':'path','path_space':'world','curve':'polyline','path_sources':[
                {'id':'v1','origin_plane':'XY','position':[0,0,0]},
                {'id':'v2','datum_ref':'plane','position':[3,4,0]},
                {'id':'v3','source':'e','ref':top,'endpoint':0}]},
            {'id':'path2','type':'path','path_space':'world','curve':'polyline','path_sources':[
                {'id':'w1','path_ref':'path1','path_vertex':'v2'},
                {'id':'w2','origin_plane':'XZ','position':[60,50,0]}]}]
        for height in (10,20):
            doc=json.loads(json.dumps(doc))
            doc['features'][1]['distance']=height
            paths={p['id']:p for p in preview(doc)['spatial_paths']}
            a,b=paths['path1'],paths['path2']
            self.assertEqual(a['vertex_ids'],['v1','v2','v3'])
            self.assertAlmostEqual(a['points'][1][2],height+5)
            self.assertAlmostEqual(a['points'][2][2],height)
            self.assertEqual(b['points'][0],a['points'][1])
            self.assertEqual(b['points'][1],[60,0,50])
        doc['features'][-1]['path_sources'][0]['path_vertex']='missing'
        with self.assertRaisesRegex(ValueError,'earlier active'):
            preview(doc)

    def test_world_path_without_solid_and_legacy_local_compatibility(self):
        from ezcad.advanced import path_points,path_wire
        import cadquery as cq
        path={'id':'p','type':'path','path_space':'world','curve':'polyline','path_sources':[
            {'id':'a','origin_plane':'XY','position':[0,0,0]},
            {'id':'b','origin_plane':'XZ','position':[0,12,0]},
            {'id':'c','origin_plane':'YZ','position':[4,12,0]}]}
        doc={'version':1,'units':'in','features':[path]}
        receipt=preview(doc)
        self.assertEqual(receipt['spatial_paths'][0]['points'],[[0,0,0],[0,0,12],[0,4,12]])
        self.assertIsNone(receipt['properties'])
        world={'path_space':'world','path':receipt['spatial_paths'][0]['points']}
        self.assertAlmostEqual(path_wire(cq.Plane.named('XY'),world).Length(),16)
        local={'path':[[0,0,0],[0,0,12],[0,4,12]]}
        self.assertAlmostEqual(path_wire(cq.Plane.named('XY'),local).Length(),16)
        with self.assertRaisesRegex(ValueError,'local Z'):
            path_points({'path':[[0,0,0],[1,0,0]]})
        with self.assertRaisesRegex(ValueError,'profile origin'):
            path_wire(cq.Plane.named('YZ'),world)

    def test_associative_projected_point_on_moving_plane(self):
        doc=base();data=preview(doc);r=refs(doc)
        top=next(v for v in data['edge_refs'] if v['topology']['role']==['mid','min','max'])
        doc['features'] += [
            datum('mid','midplane',[r['mid','mid','max'],r['mid','mid','min']]),
            {'id':'path','type':'path','path_space':'world','curve':'polyline','path_sources':[
                {'id':'a','source':'e','ref':top,'endpoint':0,'project_plane':{'datum_ref':'mid'}},
                {'id':'b','origin_plane':'XY','position':[2,3,0]}]}]
        for height in (10,20):
            doc=json.loads(json.dumps(doc));doc['features'][1]['distance']=height
            p=preview(doc)['spatial_paths'][0]
            self.assertEqual(p['vertex_ids'],['a','b'])
            self.assertAlmostEqual(p['points'][0][0],-20)
            self.assertAlmostEqual(p['points'][0][1],-10)
            self.assertAlmostEqual(p['points'][0][2],height/2)
            self.assertEqual(p['points'][1],[2,3,0])
        doc['features'][-1]['path_sources'][0]['project_plane']={'datum_ref':'missing'}
        with self.assertRaisesRegex(ValueError,'earlier active'):
            preview(doc)

    def test_history_preview_reselects_pre_datum_geometry(self):
        doc=base();r=refs(doc)
        doc['features'] += [
            datum('off','face_offset',[r['mid','mid','min']],6.35),
            {'id':'s2','type':'sketch','kind':'rectangle','plane':'XY','offset':10,
             'x':0,'y':0,'w':20,'h':10},
            {'id':'e2','type':'extrude','sketch':'s2','distance':10,'operation':'join'}]
        before=json.dumps(doc,sort_keys=True)
        prefix=preview(doc,history_before='off')
        self.assertEqual(prefix['projection_source'],'e')
        self.assertAlmostEqual(prefix['properties']['volume'],8000)
        self.assertEqual(prefix['datums'],[])
        self.assertAlmostEqual(preview(doc)['properties']['volume'],10000)
        self.assertEqual(json.dumps(doc,sort_keys=True),before)
        face=next(f['ref'] for f in prefix['face_meshes']
                  if f['ref']['topology']['role']==['mid','mid','max'])
        doc['features'][2]['face_sources']=[{'source':'e','ref':face}]
        full=preview(doc)
        self.assertAlmostEqual(full['properties']['volume'],10000)
        self.assertAlmostEqual(full['datums'][0]['origin'][2],16.35)

    def test_history_preview_with_construction_only(self):
        doc={'version':1,'units':'in','features':[
            {'id':'p','type':'datum_point','position':[1,2,3]},
            {'id':'d','type':'datum_plane','plane':'XY','offset':5},
            {'id':'later','type':'datum_point','position':[9,9,9]}]}
        prefix=preview(doc,history_before='d')
        self.assertIsNone(prefix['properties'])
        self.assertEqual(prefix['datums'],[])
        self.assertEqual([p['id'] for p in prefix['construction']],['p'])

    def test_projected_whole_edges_and_linked_endpoints(self):
        doc=base();data=preview(doc);r=refs(doc)
        edge=lambda role:next(v for v in data['edge_refs'] if v.get('topology',{}).get('role')==role)
        line=edge(['mid','min','max'])
        upright=edge(['min','min','mid'])
        doc['features'] += [
            datum('mid','midplane',[r['mid','mid','max'],r['mid','mid','min']]),
            {'id':'proj','type':'path','path_space':'world','path_sources':[],'projected_sources':[
                {'id':'line','source':'e','ref':line,'project_plane':{'datum_ref':'mid'}},
                {'id':'point','source':'e','ref':upright,'project_plane':{'datum_ref':'mid'}}]},
            {'id':'linked','type':'path','path_space':'world','path_sources':[
                {'id':'a','path_ref':'proj','path_vertex':'line:0'},
                {'id':'b','origin_plane':'XY','position':[60,30,0]}]}]
        for height,width in ((10,40),(20,60)):
            doc=json.loads(json.dumps(doc))
            doc['features'][0]['w']=width;doc['features'][1]['distance']=height
            result=preview(doc)
            proj,linked=result['spatial_paths']
            self.assertEqual(proj['points'],[])
            a,b=proj['projected']
            self.assertEqual(a['kind'],'line')
            self.assertEqual(a['vertex_ids'],['line:0','line:1'])
            for actual,expected in zip(a['points'],[[-width/2,-10,height/2],[width/2,-10,height/2]]):
                for v,w in zip(actual,expected):self.assertAlmostEqual(v,w,places=6)
            self.assertEqual(b['kind'],'point')
            for actual in b['points']:
                for v,w in zip(actual,[-width/2,-10,height/2]):self.assertAlmostEqual(v,w,places=6)
            self.assertEqual(linked['points'][0],a['points'][0])
        doc['features'][3]['projected_sources'].pop(0)
        with self.assertRaisesRegex(ValueError,'earlier active'):
            preview(doc)

    def test_exact_circle_projection_to_parallel_and_edge_on_planes(self):
        import math
        doc=base()
        doc['features'][0].update(kind='circle',r=10)
        top=next(v for v in preview(doc)['edge_refs'] if v.get('topology',{}).get('role')==['ring-max'])
        doc['features'].append({'id':'inclined','type':'datum_plane','plane':'XY','offset':0,'tilt_x':30})
        doc['features'].append({'id':'proj','type':'path','path_space':'world','path_sources':[],
            'projected_sources':[{'id':plane,'source':'e','ref':top,'project_plane':{'origin_plane':plane}}
                                 for plane in ('XY','XZ')]+[
                {'id':'ellipse','source':'e','ref':top,'project_plane':{'datum_ref':'inclined'}}]})
        for radius,height in ((10,10),(15,20)):
            doc=json.loads(json.dumps(doc))
            doc['features'][0]['r']=radius;doc['features'][1]['distance']=height
            a,b,c=preview(doc)['spatial_paths'][0]['projected']
            self.assertEqual(a['kind'],'circle')
            self.assertEqual(a['center'],[0,0,0])
            self.assertAlmostEqual(math.hypot(*a['u']),radius)
            self.assertAlmostEqual(math.hypot(*a['v']),radius)
            self.assertEqual(b['kind'],'collapsed_circle')
            self.assertAlmostEqual(b['center'][2],height)
            self.assertAlmostEqual(b['center'][1],0)
            self.assertEqual(c['kind'],'ellipse')
            from cadquery import Vector
            self.assertAlmostEqual(Vector(*c['u']).cross(Vector(*c['v'])).Length,
                                   radius**2*math.cos(math.radians(30)),places=6)

    def test_driving_spatial_length_and_direction_regenerate(self):
        import math
        doc={'version':1,'units':'in','features':[
            {'id':'upper','type':'datum_plane','plane':'XY','offset':12},
            {'id':'path','type':'path','path_space':'world','path_sources':[
                {'id':'a','origin_plane':'XY','position':[0,0,0]},
                {'id':'b','datum_ref':'upper','position':[3,4,0],
                 'segment_constraint':{'from':'a','length':13,'direction':'free'}},
                {'id':'c','datum_ref':'upper','position':[10,10,0],
                 'segment_constraint':{'from':'b','length':7,'direction':'+U'}}]}]}
        for height in (12,5):
            doc=json.loads(json.dumps(doc));doc['features'][0]['offset']=height
            before=json.dumps(doc,sort_keys=True)
            path=preview(doc)['spatial_paths'][0]
            a,b,c=path['points']
            self.assertEqual(path['vertex_ids'],['a','b','c'])
            self.assertAlmostEqual(math.dist(a,b),13)
            self.assertAlmostEqual(b[2],height)
            self.assertAlmostEqual(b[0]/b[1],.75)
            self.assertAlmostEqual(c[0]-b[0],7)
            self.assertAlmostEqual(c[1],b[1])
            self.assertAlmostEqual(c[2],height)
            self.assertEqual(json.dumps(doc,sort_keys=True),before)
        doc['features'][1]['path_sources'][1]['segment_constraint']={'from':'a','direction':'+Z'}
        b=preview(doc)['spatial_paths'][0]['points'][1]
        self.assertEqual(b,[0,0,5])

    def test_driving_spatial_constraints_reject_conflicting_or_fixed_endpoints(self):
        doc={'version':1,'units':'in','features':[
            {'id':'upper','type':'datum_plane','plane':'XY','offset':12},
            {'id':'path','type':'path','path_space':'world','path_sources':[
                {'id':'a','origin_plane':'XY','position':[0,0,0]},
                {'id':'b','datum_ref':'upper','position':[3,4,0]}]}]}
        for constraint,message in [
            ({'from':'a','length':11},'cannot reach'),
            ({'from':'a','direction':'+X'},'parallel'),
            ({'from':'a','direction':'-Z'},'chosen sign'),
            ({'from':'a','direction':'+Z','length':13},'conflict'),
            ({'from':'missing','length':13},'start vertex changed')]:
            with self.subTest(constraint=constraint):
                bad=json.loads(json.dumps(doc))
                bad['features'][1]['path_sources'][1]['segment_constraint']=constraint
                with self.assertRaisesRegex(ValueError,message):
                    preview(bad)
        bad=json.loads(json.dumps(doc))
        bad['features'].insert(1,{'id':'fixed','type':'datum_point','position':[3,4,12]})
        bad['features'][2]['path_sources'][1]={'id':'b','point_ref':'fixed',
            'segment_constraint':{'from':'a','length':13}}
        with self.assertRaisesRegex(ValueError,'free endpoint'):
            preview(bad)

    def test_spatial_direction_in_inclined_datum_frame(self):
        import math
        doc={'version':1,'units':'mm','features':[
            {'id':'inclined','type':'datum_plane','plane':'XY','offset':0,'tilt_x':30},
            {'id':'path','type':'path','path_space':'world','path_sources':[
                {'id':'a','origin_plane':'XY','position':[0,0,0]},
                {'id':'b','datum_ref':'inclined','position':[5,5,0],
                 'segment_constraint':{'from':'a','direction':'+V','length':10}}]}]}
        data=preview(doc);p=data['spatial_paths'][0]['points'][1]
        frame=data['datums'][0]
        self.assertAlmostEqual(math.hypot(*p),10)
        for actual,expected in zip(p,[10*x for x in frame['y_dir']]):
            self.assertAlmostEqual(actual,expected)

    def test_spatial_equations_and_relative_segment_constraints(self):
        import math
        doc={'version':1,'units':'in','features':[
            {'id':'p','type':'path','path_space':'world','path_sources':[
                {'id':'a','origin_plane':'XY','position':[0,0,0]},
                {'id':'b','origin_plane':'XY','position':[20,0,0],
                 'segment_constraint':{'from':'a','direction':'+X','length':25.4}},
                {'id':'c','origin_plane':'XY','position':[20,30,0],
                 'segment_constraint':{'from':'b','direction':'perpendicular','reference':'b','length':50.8}},
                {'id':'d','origin_plane':'XY','position':[50,50,0],
                 'segment_constraint':{'from':'c','direction':'angle','reference':'b','angle':60,'length':25.4}}]}],
            'parameters':{
                'base_len':{'feature':'p','field':'spatial/b/length','expression':'1'},
                'leg_len':{'feature':'p','field':'spatial/c/length','expression':'base_len*2'},
                'angle_len':{'feature':'p','field':'spatial/d/length','expression':'leg_len/2'}}}
        for base_len in (1.,1.5):
            doc['parameters']['base_len']['expression']=str(base_len)
            before=json.dumps(doc,sort_keys=True)
            path=preview(doc)['spatial_paths'][0]
            a,b,c,d=path['points']
            L=base_len*25.4
            self.assertAlmostEqual(math.dist(a,b),L)
            self.assertAlmostEqual(math.dist(b,c),2*L)
            self.assertAlmostEqual(math.dist(c,d),L)
            self.assertAlmostEqual(b[0],L)
            self.assertAlmostEqual(c[0],b[0])
            self.assertAlmostEqual(c[1],2*L)
            self.assertAlmostEqual((d[0]-c[0])/L,.5)
            self.assertEqual(path['endpoint_dof'],[2,0,0,0])
            self.assertEqual(json.dumps(doc,sort_keys=True),before)
        bad=json.loads(json.dumps(doc))
        bad['parameters']['base_len']['expression']='leg_len'
        with self.assertRaisesRegex(ValueError,'Circular dimension'):
            preview(bad)
        bad=json.loads(json.dumps(doc))
        bad['features'][0]['path_sources'][2]['segment_constraint']['reference']='d'
        with self.assertRaisesRegex(ValueError,'earlier reference segment'):
            preview(bad)

    def test_relative_spatial_solver_branches_and_mobility(self):
        import math
        from cadquery import Vector, Plane
        from ezcad.datum import solve_spatial_segment
        origin=Vector(0,0,0);plane=Plane.named('XY');ref=Vector(1,0,0)
        for direction,angle in [('parallel',0),('antiparallel',180),('perpendicular',90),('angle',45)]:
            for sign in (-1,1):
                p,dof=solve_spatial_segment(origin,Vector(4,sign*4,0),plane,
                    {'direction':direction,'angle':angle,'length':10},ref,True)
                self.assertAlmostEqual(p.Length,10)
                self.assertAlmostEqual(p.normalized().dot(ref),math.cos(math.radians(angle)))
                self.assertEqual(dof,0)
                if direction in ('perpendicular','angle'):self.assertGreater(p.y*sign,0)
        p,dof=solve_spatial_segment(origin,Vector(3,4,0),plane,
            {'direction':'perpendicular','length':10},Vector(0,0,1),True)
        self.assertEqual(dof,1)
        self.assertAlmostEqual(p.Length,10)
        with self.assertRaisesRegex(ValueError,'conflict'):
            solve_spatial_segment(origin,Vector(3,4,0),plane,
                {'direction':'parallel','length':10},Vector(0,0,1),True)

    def test_coupled_closed_spatial_triangle_and_regeneration(self):
        import math
        doc={'version':1,'units':'mm','features':[
            {'id':'anchor','type':'datum_point','position':[0,0,0]},
            {'id':'upper','type':'datum_plane','plane':'XY','offset':12},
            {'id':'p','type':'path','path_space':'world','path_closed':True,'closing_length':13,
             'path_sources':[
                {'id':'a','point_ref':'anchor'},
                {'id':'b','origin_plane':'XY','position':[2.5,.3,0],
                 'segment_constraint':{'from':'a','length':3,'direction':'+X'}},
                {'id':'c','datum_ref':'upper','position':[4,3,0],
                 'segment_constraint':{'from':'b','direction':'perpendicular','reference':'b'}}]}]}
        for h in (12,5):
            doc['features'][1]['offset']=h
            before=json.dumps(doc,sort_keys=True)
            p=preview(doc)['spatial_paths'][0]
            a,b,c=p['points']
            self.assertTrue(p['closed'])
            self.assertEqual(p['vertex_ids'],['a','b','c'])
            self.assertEqual(p['network_dof'],0)
            self.assertEqual(a,[0,0,0])
            self.assertAlmostEqual(b[0],3,places=6)
            self.assertAlmostEqual(c[0],3,places=6)
            self.assertAlmostEqual(c[2],h,places=6)
            self.assertAlmostEqual(math.dist(a,c),13,places=6)
            self.assertAlmostEqual(c[1],math.sqrt(169-9-h*h),places=6)
            self.assertEqual(json.dumps(doc,sort_keys=True),before)
        doc['features'][2]['closing_length']=4
        with self.assertRaisesRegex(ValueError,'conflict|converge'):
            preview(doc)

    def test_closed_path_wire_implicit_edge(self):
        from cadquery import Plane
        from ezcad.advanced import path_wire
        p={'path_space':'world','path_closed':True,
           'path':[[0,0,0],[0,0,3],[0,4,3]]}
        wire=path_wire(Plane.named('XY'),p)
        self.assertAlmostEqual(wire.Length(),12)
        self.assertTrue(wire.IsClosed())
        self.assertEqual(len(wire.Edges()),3)

    def test_coupled_open_path_between_native_anchors(self):
        import math
        doc={'version':1,'units':'mm','features':[
            {'id':'left','type':'datum_point','position':[0,0,0]},
            {'id':'right','type':'datum_point','position':[6,0,0]},
            {'id':'p','type':'path','path_space':'world','path_solver':'coupled',
             'path_sources':[
                {'id':'a','point_ref':'left'},
                {'id':'b','origin_plane':'XY','position':[3,3,0],
                 'segment_constraint':{'from':'a','length':5}},
                {'id':'c','point_ref':'right','segment_constraint':{'from':'b','length':5}}]}],
            'parameters':{'span':{'feature':'p','field':'spatial/c/length','expression':'5'}}}
        for sign in (-1,1):
            doc['features'][2]['path_sources'][1]['position']=[3,sign*3,0]
            for target in (5,5.2,4.5,5):
                doc['parameters']['span']['expression']=str(target)
                before=json.dumps(doc,sort_keys=True)
                path=preview(doc)['spatial_paths'][0]
                a,b,c=path['points']
                self.assertEqual(a,[0,0,0])
                self.assertEqual(c,[6,0,0])
                self.assertFalse(path['closed'])
                self.assertEqual(path['network_dof'],0)
                self.assertAlmostEqual(math.dist(a,b),5,places=6)
                self.assertAlmostEqual(math.dist(b,c),target,places=6)
                self.assertGreater(b[1]*sign,0)
                self.assertEqual(json.dumps(doc,sort_keys=True),before)
                self.assertEqual(set(path['seed_positions']),{'b'})
                doc['features'][2]['path_sources'][1]['position']=path['seed_positions']['b']
        doc['parameters']['span']['expression']='12'
        with self.assertRaisesRegex(ValueError,'conflict|converge'):
            preview(doc)

    def test_coupled_open_relative_direction_at_fixed_endpoint(self):
        from cadquery import Plane, Vector as V
        from ezcad.spatial_closed import solve_spatial_network
        rows=[{'id':'a'},{'id':'b','segment_constraint':{'from':'a','direction':'+X','length':3}},
              {'id':'c','segment_constraint':{'from':'b','direction':'perpendicular','reference':'b'}}]
        p,dof=solve_spatial_network(rows,[V(0,0,0),V(2.5,.2,0),V(3,4,0)],[None,Plane.named('XY'),None])
        self.assertAlmostEqual(p[1].x,3,places=6)
        self.assertAlmostEqual(p[1].y,0,places=6)
        self.assertEqual(dof,0)
        rows[2]['segment_constraint']={'from':'b','direction':'+U'}
        with self.assertRaisesRegex(ValueError,'Local direction'):
            solve_spatial_network(rows,p,[None,Plane.named('XY'),None])

    def test_curve_interior_point_reference_regenerates(self):
        doc=base()
        top=next(v for v in preview(doc)['edge_refs'] if v.get('topology',{}).get('role')==['mid','min','max'])
        doc['features'] += [
            {'id':'projection','type':'path','path_space':'world','path_sources':[],
             'projected_sources':[{'id':'edge','source':'e','ref':top,'project_plane':{'origin_plane':'XY'}}]},
            {'id':'dependent','type':'path','path_space':'world','path_sources':[
                {'id':'a','path_ref':'projection','path_curve':'edge','fraction':.25},
                {'id':'b','origin_plane':'XY','position':[0,40,0]}]}]
        for width in (40,80):
            doc['features'][0]['w']=width
            result=preview(doc)['spatial_paths'][1]['points'][0]
            for actual,expected in zip(result,[-width/4,-10,0]):
                self.assertAlmostEqual(actual,expected,places=6)
        doc['features'][-1]['path_sources'][0]['fraction']=1.1
        with self.assertRaisesRegex(ValueError,'fraction'):
            preview(doc)

    def test_exact_projected_ellipse_point_and_invalid_reference(self):
        from ezcad.datum import projected_curve_point
        import math
        curve={'kind':'ellipse','center':[1,2,3],'u':[4,0,0],'v':[0,2,2]}
        for t in (0,.125,.25,.5,1):
            p=projected_curve_point(curve,t)
            expected=[1+4*math.cos(2*math.pi*t),2+2*math.sin(2*math.pi*t),3+2*math.sin(2*math.pi*t)]
            for actual,want in zip(p.toTuple(),expected):self.assertAlmostEqual(actual,want)
        for t in (-.1,1.1,float('nan'),None):
            with self.assertRaisesRegex(ValueError,'fraction'):
                projected_curve_point(curve,t)

    def test_preserved_bend_side_and_explicit_release(self):
        from ezcad.spatial_closed import solve_spatial_network
        from cadquery import Vector as V, Plane
        frames=[None,Plane.named('XY'),None]
        for sign in (-1,1):
            seeds=[V(0,0,0),V(3,sign*3,0),V(6,0,0)]
            for target in (5.,7.,2.,5.):
                rows=[{'id':'a'},{'id':'b','segment_constraint':{'from':'a','length':5.}},
                      {'id':'c','segment_constraint':{'from':'b','length':target}}]
                p,dof=solve_spatial_network(rows,seeds,frames,preserve_branch=True)
                self.assertGreater(p[1].y*sign,0)
                self.assertAlmostEqual((p[1]-p[0]).Length,5.,places=6)
                self.assertAlmostEqual((p[2]-p[1]).Length,target,places=6)
                self.assertEqual(dof,0)
                seeds=p
        rows=[{'id':'a'},{'id':'b','segment_constraint':{'from':'a','length':4.,'direction':'+Y'}},{'id':'c'}]
        seeds=[V(0,0,0),V(1,-3,0),V(6,0,0)]
        with self.assertRaisesRegex(ValueError,'preserved bend'):
            solve_spatial_network(rows,seeds,frames,preserve_branch=True)
        p,dof=solve_spatial_network(rows,seeds,frames,preserve_branch=False)
        self.assertAlmostEqual(p[1].x,0,places=6)
        self.assertAlmostEqual(p[1].y,4,places=6)
        self.assertEqual(dof,0)
        p,dof=solve_spatial_network([{'id':'a'},{'id':'b'},{'id':'c'}],seeds,frames,preserve_branch=True)
        self.assertEqual(dof,2)
        self.assertLess((p[1]-seeds[1]).Length,1e-9)
