import math
import unittest
from copy import deepcopy
from ezcad.agent import execute
from ezcad.hardware import starter_catalog,select_length,plan_hardware,place_hardware
from ezcad.kernel import rebuild
from test_fasteners import stack,plate

class HardwareTests(unittest.TestCase):
    def test_catalog_and_length(self):
        c=execute({'version':1,'operation':'hardware_catalog'})
        self.assertEqual(len(c['entries']),4)
        self.assertEqual(select_length([20,10,16],16),16)
        self.assertEqual(select_length([20,10,16],16.01),20)
        with self.assertRaisesRegex(ValueError,'No available'):
            select_length([10,16],17)
        c['entries'].clear()
        self.assertEqual(len(starter_catalog()['entries']),4)

    def test_inch_stack_and_geometry(self):
        m=stack(); old=deepcopy(m)
        r=execute({'version':1,'operation':'hardware_stack_place','model':m,'parameters':{
            'component_id':'top','feature_id':'h','hardware_prefix':'hw'}})
        self.assertEqual(m,old)
        self.assertEqual(r['hardware']['thread_label'],'1/4-20 UNC')
        self.assertAlmostEqual(r['length_mm'],22.225)
        self.assertGreaterEqual(r['protrusion_mm'],2*1.27)
        self.assertEqual(len(rebuild(r['model']).Solids()),6)
        self.assertEqual(len(r['hardware_ids']),4)
        self.assertTrue(r['collision_verified'])
        e=r['hardware']
        expected=math.pi/4*(e['washer_od_mm']**2-e['washer_bore_mm']**2)*e['washer_thickness_mm']
        self.assertAlmostEqual(r['volumes_mm3']['hw-head_washer'],expected,places=4)
        expected= (math.sqrt(3)/2*e['nut_flats_mm']**2-math.pi/4*e['diameter_mm']**2)*e['nut_height_mm']
        self.assertAlmostEqual(r['volumes_mm3']['hw-nut'],expected,places=4)
        self.assertFalse(r['modeled_threads'])

    def test_rotated_metric_without_washers(self):
        m=stack()
        for f in m['features']:
            f['document']=plate(diameter=6.6);f['ry']=90
        m['features'][1].update(tz=0,tx=5)
        r=place_hardware(m,'top','h','m6',system='metric',head_washer=False,nut_washer=False)
        self.assertEqual(r['hardware']['thread_label'],'M6x1')
        self.assertEqual(r['length_mm'],20)
        self.assertEqual(set(r['hardware_ids']),{'bolt','nut'})
        self.assertEqual(len(rebuild(r['model']).Solids()),4)
        self.assertAlmostEqual(r['direction'][0],-1)

    def test_collision_rollback(self):
        m=stack()
        # An unperforated plate above the entry interferes with the bolt head.
        blocker=plate();blocker['features'].pop()
        m['features'].append({'id':'blocker','type':'component','document':blocker,'tz':10})
        old=deepcopy(m)
        with self.assertRaisesRegex(ValueError,'interference'):
            place_hardware(m,'top','h','blocked')
        self.assertEqual(m,old)
        with self.assertRaisesRegex(ValueError,'protrusion'):
            plan_hardware(m,'top','h',protrusion_pitches=-1)
