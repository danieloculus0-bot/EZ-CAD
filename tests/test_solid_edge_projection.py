import unittest
import json
from ezcad.kernel import rebuild
from ezcad.solid_edge_projection import edge_candidates,materialize_edge_projection

def base(width=10):
    return [{'id':'s','type':'sketch','kind':'rectangle','plane':'XY','x':0,'y':0,'w':width,'h':5},
            {'id':'e','type':'extrude','sketch':'s','distance':3}]

class SolidEdgeProjection(unittest.TestCase):
    def test_rectangle_selected_cap_edges(self):
        features=base()
        model={'version':1,'units':'mm','features':features}
        shape=rebuild(model)
        target={'id':'p','type':'sketch','kind':'regions','plane':'XY','offset':3,'regions':[]}
        candidates=edge_candidates(shape,features,target)
        refs=[r['ref'] for r in candidates if r['ref']['center'][2]>2.99]
        self.assertEqual(len(refs),4)
        target.update(region_edge_source='e',region_edge_refs=refs,region_edge_mode='profile')
        linked=materialize_edge_projection(shape,features,target)
        target.update(regions=linked['regions'],region_projected_entities=linked['region_projected_entities'])
        model['features'] += [target,{'id':'e2','type':'extrude','sketch':'p','region_ids':[linked['regions'][0]['id']],'distance':2}]
        self.assertAlmostEqual(rebuild(model).Volume(),250,places=5)
        model['features'][0]['w']=20
        self.assertAlmostEqual(rebuild(json.loads(json.dumps(model))).Volume(),500,places=5)
        model['features'][1]['suppressed']=True
        with self.assertRaises(ValueError):rebuild(model)

    def test_single_edge_is_reference_only(self):
        features=base();shape=rebuild({'version':1,'units':'mm','features':features})
        target={'id':'p','type':'sketch','kind':'regions','plane':'XY','regions':[{'id':'r','outer':[[20,0],[25,0],[25,5],[20,5]]}]}
        rows=edge_candidates(shape,features,target)
        target.update(region_edge_refs=[rows[0]['ref']],region_edge_mode='reference')
        linked=materialize_edge_projection(shape,features,target)
        self.assertEqual(linked['regions'],target['regions'])
        self.assertEqual(len(linked['region_projected_entities']),1)
