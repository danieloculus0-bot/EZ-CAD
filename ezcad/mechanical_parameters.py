"""Bind explicitly shared reviewed measurements to native dimension equations."""
import math


def part_parameters(part, features):
    rows={}; masters={}; by_id={f['id']:f for f in features}
    def bind(name,fid,field,reference,factor=1.):
        value=by_id[fid][field]
        expression=''
        if reference in masters:
            master,master_factor,master_value=masters[reference]
            ratio=factor/master_factor
            if not math.isclose(value,master_value*ratio,rel_tol=1e-10,abs_tol=1e-9):
                raise ValueError('Shared measurement has inconsistent geometry')
            expression='='+master if ratio==1 else '='+master+'*'+str(ratio)
        else:
            masters[reference]=(name,factor,value)
        rows[name]={'feature':fid,'field':field,'expression':expression}
    d=part['dimensions']
    if part['kind']=='plate':
        bind('width','profile','w',d['width'])
        bind('length','profile','h',d['length'])
    else:
        bind('outer_radius','profile','r',d['diameter'],.5)
    bind('height','body','distance',d['height'])
    if part['kind']=='tube':
        bind('bore_diameter','bore','diameter',d['bore'])
        bind('bore_offset','bore','offset',d['height'])
        bind('bore_depth','bore','depth',d['height'])
    for i,hole in enumerate(part.get('holes',[]),1):
        fid='hole-'+str(i); prefix='hole'+str(i)+'_'
        for field in ('x','y','diameter','head_diameter','head_depth'):
            if field in hole:bind(prefix+field,fid,field,hole[field])
        bind(prefix+'offset',fid,'offset',d['height'])
        bind(prefix+'depth',fid,'depth',hole.get('depth',d['height']))
        if hole.get('kind')=='tapped':
            for field in ('major_diameter','pitch'):
                bind(prefix+field,fid,field,hole['thread'][field])
        if (hole.get('pattern') or {}).get('type')=='linear':
            bind(prefix+'spacing',fid+'-pattern','spacing',hole['pattern']['spacing'])
    return rows
