"""Actual native CAD + pinned EZ-CAM end-to-end, no mock solver."""
import json
from ezcad.workbenches import cam
from ezcad.fea_handoff import handle

def main():
    model={"version":1,"features":[{"id":"s","type":"sketch","kind":"rectangle","x":0,"y":0,"w":100,"h":10},{"id":"e","type":"extrude","sketch":"s","distance":10}]}
    original=json.dumps(model,sort_keys=True)
    setup={"axis":"X","load_axis":"Z","force_n":100,"youngs_mpa":200000,"yield_mpa":250}
    beam=handle({"operation":"beam","model":model,"setup":setup})
    assert abs(beam["tip_displacement_mm"]-.2)<1e-6, beam
    assert abs(beam["root_bending_stress_mpa"]-60)<1e-6, beam
    c=cam({"model":model,"setup":{"width_mm":110,"height_mm":20,"facing_allowance_mm":1,"origin":"center"},"tool":{"diameter_mm":10,"stepover_ratio":.6,"stepdown_mm":.5,"feed_mm_min":450,"plunge_mm_min":100,"clearance_mm":5}})
    assert c["stock_xy_mm"]==[-55,-10,110,20], c
    assert c["passes"]==2 and c["feed_minutes"]>0 and c["rapid_distance_mm"]>0
    assert "g54_x_mm" in c["move_csv"]
    assert not json.loads(c["plan_json"])["machine_verified"]
    assert json.dumps(model,sort_keys=True)==original
    print(json.dumps({"beam":beam,"cam":{k:c[k] for k in ("passes","feed_minutes","feed_distance_mm","rapid_distance_mm","stock_xy_mm")}},allow_nan=False))
if __name__=="__main__":
    main()
