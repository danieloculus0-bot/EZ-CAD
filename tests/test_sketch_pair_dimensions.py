import math
import unittest

from ezcad.entity_constraints import solve_entities


class SketchPairDimensionTests(unittest.TestCase):
    def test_rectangle_intrinsic_relations_and_driving_equations(self):
        import copy
        from ezcad.parameters import resolve

        corners = [[-20,-12],[20,-12],[20,12],[-20,12]]
        entities = [[corners[i],corners[(i+1)%4]] for i in range(4)]
        relations = []
        for i in range(4):
            relations.extend([
                {'type':'vertical' if i%2 else 'horizontal','a':i},
                {'type':'coincident','a':i,'b':(i+1)%4,'point_a':'end','point_b':'start'}])
        self.assertEqual(solve_entities(entities,relations)[1]['degrees_of_freedom'],4)
        rows = relations + [
            {'type':'length','a':0,'value':50.8,'parameter_id':'width'},
            {'type':'length','a':1,'value':25.4,'parameter_id':'height'}]
        doc = {'version':1,'units':'in','features':[
            {'id':'frame','type':'sketch','kind':'regions',
             'region_entities':entities,'region_constraints':rows}],
            'parameters':{
                'frame_width':{'feature':'frame','field':'constraint/width/value','expression':''},
                'frame_height':{'feature':'frame','field':'constraint/height/value','expression':'=frame_width/2'}}}
        original = copy.deepcopy(doc)
        for width in (2,3,1.5):
            candidate = copy.deepcopy(doc)
            candidate['features'][0]['region_constraints'][-2]['value'] = width*25.4
            resolved, receipt = resolve(candidate)
            sketch = resolved['features'][0]
            solved, report = solve_entities(sketch['region_entities'],sketch['region_constraints'])
            self.assertEqual(report['degrees_of_freedom'],2)
            self.assertAlmostEqual(receipt['frame_height']['mm'],width*25.4/2)
            for i,(a,b) in enumerate(solved):
                self.assertEqual(b,solved[(i+1)%4][0])
                j = 0 if i%2 else 1
                self.assertAlmostEqual(a[j],b[j],places=6)
                self.assertAlmostEqual(math.dist(a,b),width*25.4/(2 if i%2 else 1),places=5)
        self.assertEqual(doc,original)
        with self.assertRaises(ValueError):
            solve_entities(entities,rows+[{'type':'length','a':2,'value':60}])
        self.assertEqual(doc,original)

    def test_distance_between_centers(self):
        entities = [{'circle': [0, 0, 3]}, {'circle': [8, 6, 2]}]
        row = {'type': 'distance', 'a': 0, 'b': 1, 'point_a': 'center',
               'point_b': 'center', 'value': 18}
        solved, report = solve_entities(entities, [row])
        a, b = [e['circle'] for e in solved]
        self.assertAlmostEqual(math.dist(a[:2], b[:2]), 18, places=5)
        self.assertLessEqual(report['max_residual'], 1e-6)

    def test_signed_components_and_same_line_endpoints(self):
        e = [[[1, 2], [-5, 8]]]
        rows = [{'type': t, 'a': 0, 'b': 0, 'point_a': 'start',
                 'point_b': 'end', 'value': value, 'side': side}
                for t, value, side in [('distance_x', 12, -1), ('distance_y', 9, 1)]]
        solved, _ = solve_entities(e, rows)
        a, b = solved[0]
        self.assertAlmostEqual(b[0]-a[0], -12, places=5)
        self.assertAlmostEqual(b[1]-a[1], 9, places=5)

    def test_zero_positional_dimension_preserves_nonzero_geometry(self):
        entities = [{'circle': [0, 0, 3]}, {'circle': [8, 6, 2]}]
        rows = [{'type': 'distance_x', 'a': 0, 'b': 1, 'point_a': 'center',
                 'point_b': 'center', 'value': 0, 'side': 1},
                {'type': 'distance_y', 'a': 0, 'b': 1, 'point_a': 'center',
                 'point_b': 'center', 'value': 6, 'side': 1}]
        solved, _ = solve_entities(entities, rows)
        a, b = [e['circle'] for e in solved]
        self.assertAlmostEqual(a[0], b[0], places=5)
        self.assertAlmostEqual(b[1]-a[1], 6, places=5)
        self.assertGreater(a[2], 0)
        self.assertGreater(b[2], 0)
        with self.assertRaises(ValueError):
            solve_entities(entities, [{**rows[0], 'type': 'distance'}])

    def test_point_line_dimension_preserves_side_and_supports_zero(self):
        from ezcad.parameters import resolve
        # Sloped reference line, fixed endpoints, center outside the finite segment.
        entities = [[[0, 0], [3, 4]], {'circle': [12, 20, 2]}]
        fixed = [{'type': 'fixed', 'a': 0, 'point_a': role, 'target': p}
                 for role, p in [('start', [0, 0]), ('end', [3, 4])]]
        for side, value in [(1, 5), (-1, 5), (1, 0)]:
            row = {'type': 'point_line_distance', 'a': 1, 'b': 0,
                   'point_a': 'center', 'value': value, 'side': side,
                   'parameter_id': 'offset1'}
            solved, report = solve_entities(entities, fixed + [row])
            x, y, radius = solved[1]['circle']
            self.assertAlmostEqual((3*y-4*x)/5, side*value, places=5)
            self.assertGreater(radius, 0)
            self.assertEqual(report['degrees_of_freedom'], 2)
            self.assertLessEqual(report['max_residual'], 1e-6)
        row = {'type': 'point_line_distance', 'a': 1, 'b': 0,
               'point_a': 'center', 'value': 5, 'side': 1,
               'parameter_id': 'offset1'}
        doc = {'version': 1, 'units': 'in', 'features': [
            {'id': 's', 'type': 'sketch', 'kind': 'regions',
             'region_entities': entities, 'region_constraints': [row]}],
            'parameters': {'edge_offset': {'feature': 's',
                'field': 'constraint/offset1/value', 'expression': '=1/4'}}}
        resolved, receipt = resolve(doc)
        self.assertAlmostEqual(receipt['edge_offset']['mm'], 6.35)
        self.assertAlmostEqual(resolved['features'][0]['region_constraints'][0]['value'], 6.35)
        self.assertEqual(doc['features'][0]['region_constraints'][0]['value'], 5)

    def test_centerline_diameter_full_value_side_and_formula(self):
        from ezcad.parameters import resolve
        # A wineglass-style radial profile point beside a sloped fixed centerline.
        axis = [[0, 0], [3, 4]]
        entities = [[[12, 20], [14, 22]]]
        row = {'type': 'centerline_diameter', 'a': 0, 'point_a': 'start',
               'axis': axis, 'axis_index': 0, 'value': 20, 'side': 1,
               'parameter_id': 'rim'}
        for side in (1, -1):
            solved, report = solve_entities(entities, [{**row, 'side': side}])
            x, y = solved[0][0]
            self.assertAlmostEqual((3*y-4*x)/5, side*10, places=5)
            self.assertEqual(report['degrees_of_freedom'], 3)
        for invalid in [{'axis': [[0, 0], [0, 0]]}, {'value': 0},
                        {'value': -2}, {'side': 0}]:
            with self.assertRaises(ValueError):
                solve_entities(entities, [{**row, **invalid}])
        with self.assertRaises(ValueError):
            solve_entities(entities, [row, {**row, 'value': 25}])
        doc = {'version': 1, 'units': 'in', 'features': [
            {'id': 's', 'type': 'sketch', 'kind': 'regions',
             'region_entities': entities, 'region_construction': [axis],
             'region_constraints': [row]}],
            'parameters': {'rim_dia': {'feature': 's',
                'field': 'constraint/rim/value', 'expression': '=1 1/2 in'}}}
        resolved, receipt = resolve(doc)
        self.assertAlmostEqual(receipt['rim_dia']['mm'], 38.1)
        result = resolved['features'][0]['region_constraints'][0]
        self.assertAlmostEqual(result['value'], 38.1)
        solved, _ = solve_entities(entities, [result])
        x, y = solved[0][0]
        self.assertAlmostEqual((3*y-4*x)/5, 19.05, places=5)
        self.assertEqual(doc['features'][0]['region_constraints'][0]['value'], 20)

    def test_point_line_invalid_and_conflicting_inputs(self):
        e = [[[0, 0], [10, 0]], {'circle': [4, 5, 1]}]
        row = {'type': 'point_line_distance', 'a': 1, 'b': 0,
               'point_a': 'center', 'value': 5, 'side': 1}
        for invalid in [{'value': -1}, {'side': 0}, {'b': 1}, {'point_a': 'start'}]:
            with self.assertRaises(ValueError):
                solve_entities(e, [{**row, **invalid}])
        with self.assertRaises(ValueError):
            solve_entities(e, [row, {**row, 'value': 8}])

    def test_absolute_line_angle_and_length(self):
        from ezcad.parameters import resolve
        e = [[[0, 0], [8, 6]]]
        length = {'type': 'length', 'a': 0, 'value': 25.4, 'parameter_id': 'l'}
        angle = {'type': 'line_angle', 'a': 0, 'value': 270, 'parameter_id': 'a'}
        fixed = {'type': 'fixed', 'a': 0, 'point_a': 'start', 'target': [0, 0]}
        # Start near the intended branch; direction is not a modulo-180 angle.
        for deg in (0, 45, 90, 180, 270, 359):
            rad = math.radians(deg)
            seed = [[[0, 0], [8*math.cos(rad), 8*math.sin(rad)]]]
            solved, report = solve_entities(seed, [fixed, length, {**angle, 'value': deg}])
            a, b = solved[0]
            self.assertAlmostEqual(b[0]-a[0], 25.4*math.cos(rad), places=5)
            self.assertAlmostEqual(b[1]-a[1], 25.4*math.sin(rad), places=5)
            self.assertEqual(report['degrees_of_freedom'], 0)
        reversed_line, _ = solve_entities([[[0, 0], [25.4, 0]]],
                                         [fixed, length, {**angle, 'value': 180}])
        self.assertAlmostEqual(reversed_line[0][1][0], -25.4, places=5)
        self.assertAlmostEqual(reversed_line[0][1][1], 0, places=5)
        with self.assertRaises(ValueError):
            solve_entities(e, [{**angle, 'value': 360}])
        doc = {'version': 1, 'units': 'in', 'features': [
            {'id': 's', 'type': 'sketch', 'kind': 'regions',
             'region_entities': e, 'region_constraints': [length, angle]}],
            'parameters': {'direction': {'feature': 's',
                'field': 'constraint/a/value', 'expression': '=360-90'}}}
        resolved, receipt = resolve(doc)
        self.assertEqual(receipt['direction']['mm'], 270)
        self.assertEqual(resolved['features'][0]['region_constraints'][1]['value'], 270)

    def test_dimensioned_construction_reference_and_live_centerline(self):
        from ezcad.entity_constraints import solve_sketch_entities
        from ezcad.parameters import resolve
        axes=[[[0,0],[0,20]]]
        entities=[{'circle':[10,5,2]}]
        rows=[
            {'type':'construction_length','axis_index':0,'value':40,'parameter_id':'axis_len'},
            {'type':'construction_angle','axis_index':0,'value':0,'parameter_id':'axis_angle'},
            {'type':'centerline_diameter','a':0,'point_a':'center','axis_index':0,
             'axis':axes[0],'value':12,'side':1,'parameter_id':'dia'}]
        result, construction, report=solve_sketch_entities(entities,rows,axes)
        self.assertEqual(construction,[[[0,0],[40,0]]])
        self.assertAlmostEqual(result[0]['circle'][1],6,places=5)
        self.assertEqual(len(result),1)
        self.assertEqual(report['degrees_of_freedom'],2)
        self.assertEqual(axes,[[[0,0],[0,20]]])
        doc={'version':1,'units':'in','features':[
             {'id':'s','type':'sketch','kind':'regions','region_entities':entities,
              'region_construction':axes,'region_constraints':rows}],
             'parameters':{'axis_size':{'feature':'s','field':'constraint/axis_len/value','expression':'=2'},
                           'axis_direction':{'feature':'s','field':'constraint/axis_angle/value','expression':'=90'}}}
        resolved, receipt=resolve(doc)
        self.assertAlmostEqual(receipt['axis_size']['mm'],50.8)
        self.assertEqual(receipt['axis_direction']['mm'],90)
        sketch=resolved['features'][0]
        result, construction, _=solve_sketch_entities(entities,sketch['region_constraints'],axes)
        self.assertAlmostEqual(construction[0][1][0],0,places=6)
        self.assertAlmostEqual(construction[0][1][1],50.8,places=6)
        self.assertAlmostEqual(result[0]['circle'][0],-6,places=5)
        with self.assertRaises(ValueError):
            solve_sketch_entities(entities,rows+[rows[0]],axes)
        with self.assertRaises(ValueError):
            solve_sketch_entities(entities,rows,[])

    def test_parallel_spacing_preserves_direction_and_side(self):
        entities = [[[0,0],[12,5]], [[0,10],[-12,5]]]
        fixed = [{'type':'fixed','a':0,'point_a':role,'target':p}
                 for role,p in [('start',[0,0]),('end',[12,5])]]
        for value in (0, 3, 11):
            row = {'type':'parallel_distance','a':0,'b':1,'value':value,'side':1}
            solved, report = solve_entities(entities, fixed+[row])
            a,b = solved[1]
            self.assertAlmostEqual((12*a[1]-5*a[0])/13,value,places=5)
            self.assertAlmostEqual((12*(b[1]-a[1])-5*(b[0]-a[0]))/13,0,places=5)
            self.assertLessEqual(report['max_residual'],1e-6)
        with self.assertRaises(ValueError):
            solve_entities(entities,[{'type':'parallel_distance','a':0,'b':1,'value':-1}])

    def test_angle_both_orientations(self):
        for sign in (-1, 1):
            e = [[[0, 0], [10, 0]], [[20, 0], [25, sign*5]]]
            row = {'type': 'angle', 'a': 0, 'b': 1, 'side': sign, 'value': 70}
            solved, _ = solve_entities(e, [row])
            u, v = [[b[0]-a[0], b[1]-a[1]] for a, b in solved]
            angle = math.degrees(math.atan2(u[0]*v[1]-u[1]*v[0], u[0]*v[0]+u[1]*v[1]))
            self.assertAlmostEqual(angle, sign*70, places=5)

    def test_invalid_and_conflicting_dimensions(self):
        e = [[[0, 0], [10, 0]], [[20, 0], [25, 5]]]
        row = {'type': 'angle', 'a': 0, 'b': 1, 'value': 60, 'side': 1}
        with self.assertRaises(ValueError):
            solve_entities(e, [{**row, 'value': 180}])
        with self.assertRaises(ValueError):
            solve_entities(e, [row, {**row, 'value': 40}])
