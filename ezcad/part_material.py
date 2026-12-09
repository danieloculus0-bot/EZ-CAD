"""Part-level physical material and display appearance, independent of geometry.

Densities are nominal editing presets, not certified alloy/lot properties.
CAD kernel coordinates and volume are mm and mm^3.
"""
import math

PRESETS = {
    'steel': ('Steel (nominal)', 7850.0),
    'stainless_304': ('304 stainless (nominal)', 8000.0),
    'aluminum_6061': ('6061 aluminum (nominal)', 2700.0),
    'brass': ('Brass (nominal)', 8500.0),
    'copper': ('Copper (nominal)', 8960.0),
    'abs': ('ABS (nominal)', 1040.0),
    'petg': ('PETG (nominal)', 1270.0),
}

def material_info(model):
    raw=model.get('material')
    if raw is None:return None
    if not isinstance(raw,dict):raise ValueError('Material must be an assignment object')
    name=raw.get('name')
    density=raw.get('density_kg_m3')
    if not isinstance(name,str) or not name.strip() or len(name)>100:
        raise ValueError('Enter a material name')
    if type(density) not in (int,float) or not math.isfinite(density) or not 0<density<=100000:
        raise ValueError('Material density must be positive and at most 100,000 kg/m³')
    return {'name':name.strip(),'density_kg_m3':float(density)}

def appearance_info(model):
    raw=model.get('appearance')
    if raw is None:return None
    if not isinstance(raw,dict):raise ValueError('Appearance must be an assignment object')
    color=raw.get('color')
    if not isinstance(color,list) or len(color)!=3 or any(type(v) is not int or not 0<=v<=255 for v in color):
        raise ValueError('Appearance requires three RGB channels from 0 to 255')
    return {'color':list(color)}

def physical_properties(model,shape):
    """Uniform-density native part only; do not infer assembly or mesh mass."""
    material=material_info(model)
    appearance=appearance_info(model)
    receipt={'material':material,'appearance':appearance,'mass_kg':None,'center_of_mass_mm':None}
    if shape is None or not shape.Solids():return receipt
    if any(not f.get('suppressed') and f.get('type') in ('component','mesh_body','faceted_brep') for f in model.get('features',[])):
        return receipt
    if model.get('sheet_flat_view'):return receipt
    if material is not None:
        receipt['mass_kg']=shape.Volume()*material['density_kg_m3']/1e9
        receipt['center_of_mass_mm']=list(shape.Center().toTuple())
    return receipt
