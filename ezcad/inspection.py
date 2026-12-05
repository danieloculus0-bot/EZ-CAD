"""Read-only exact B-rep inspection; body numbers are transient, not references."""
import math
def inspect(model,rebuild):
    shape=rebuild(model)
    if shape is None:raise ValueError('No native geometry to inspect')
    solids=shape.Solids()
    if len(solids)>20:raise ValueError('Inspection supports at most 20 bodies')
    from .topology import _bounds
    lo,hi=_bounds(shape)
    bodies=[]
    for i,s in enumerate(solids):
        low,high=_bounds(s)
        bodies.append({'body':i+1,'volume':s.Volume(),'area':s.Area(),'center':list(s.Center().toTuple()),'bounds':[b-a for a,b in zip(low,high)]})
    pairs=[]
    for i,a in enumerate(solids):
        for j,b in enumerate(solids[i+1:],i+1):
            overlap=a.intersect(b).Volume()
            distance=a.distance(b)
            pairs.append({'a':i+1,'b':j+1,'overlap':max(0,overlap),'distance':distance,
                          'status':'interference' if overlap>1e-7 else 'contact' if distance<1e-7 else 'separated'})
    return {'valid':shape.isValid(),'solid_count':len(solids),'face_count':len(shape.Faces()),'edge_count':len(shape.Edges()),
            'area':shape.Area(),'volume':sum(s.Volume() for s in solids),'bounds':[b-a for a,b in zip(lo,hi)],
            'edge_lengths':[{'edge':i+1,'kind':e.geomType(),'length':e.Length()} for i,e in enumerate(shape.Edges())],
            'face_areas':[{'face':i+1,'kind':f.geomType(),'area':f.Area()} for i,f in enumerate(shape.Faces())],
            'bodies':bodies,'pairs':pairs}
