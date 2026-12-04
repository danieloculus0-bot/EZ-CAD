from ezcad.dimension_association import associate

C=[{"id":"dim-1","kind":"linear","bbox_px":[40,5,60,15]}]
LINES=[[0,20,100,20],[0,16,0,60],[100,16,100,60]]

def test_supported_dimension_line():
    r=associate(C,LINES)[0]
    assert r["status"]=="candidate"
    assert r["line_candidates"][0]["line_px"]==LINES[0]
    assert r["review_required"]

def test_missing_extension():
    assert associate(C,LINES[:2])[0]["status"]=="unmatched"

def test_ambiguous_parallel():
    r=associate(C,LINES+[[0,23,100,23]])[0]
    assert r["status"]=="ambiguous"

def test_radius_not_linear():
    assert associate([{**C[0],"kind":"radius"}],LINES)[0]["status"]=="unmatched"
