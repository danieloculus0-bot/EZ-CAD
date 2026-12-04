"""Explicit offline high-resolution STL generation. Run from repository root."""
import argparse
import json
from pathlib import Path

from ezcad.generation import photo_mesh, MAX_SOURCE
from ezcad.high_detail import export_stl


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('image',type=Path)
    p.add_argument('output',type=Path,help='New STL file, never overwrites')
    size=p.add_mutually_exclusive_group(required=True)
    size.add_argument('--size-in',type=float,help='Longest extent in inches')
    size.add_argument('--size-mm',type=float,help='Longest extent in millimeters')
    p.add_argument('--device',choices=['auto','cpu','cuda:0'],default='auto')
    p.add_argument('--no-remove-background',action='store_true')
    p.add_argument('--adaptive-field',action='store_true',help='Experimental query reduction; may miss tiny isolated features. Uniform is default.')
    p.add_argument('--local-detail',action='store_true',help='Experimental local density-root subdivision within the export triangle ceiling.')
    p.add_argument('--density-threshold',type=float,default=25.)
    p.add_argument('--allow-estimate',action='store_true',required=True)
    a=p.parse_args()
    import math
    mm=a.size_mm if a.size_mm is not None else a.size_in*25.4
    if not math.isfinite(mm) or not 0<mm<=1e6:p.error('Invalid target size')
    if a.output.suffix.lower()!='.stl' or a.output.exists():p.error('Choose an unused .stl output path')
    if not a.output.parent.is_dir():p.error('Output directory must exist')
    if not a.image.is_file() or not 0<a.image.stat().st_size<=MAX_SOURCE:p.error('Invalid source file size')
    raw=a.image.read_bytes()
    data,prep=photo_mesh(raw,allow_estimate=a.allow_estimate,resolution=384,device=a.device,return_preparation=True,
        remove_background=not a.no_remove_background,density_threshold=a.density_threshold,geometry_only=True,export_only=True,adaptive_field=a.adaptive_field,local_detail=a.local_detail)
    stl,receipt=export_stl(data,mm)
    # Only the requested output is persisted. Exclusive creation protects existing files.
    with a.output.open('xb') as handle:
        try:handle.write(stl)
        except BaseException:
            handle.close();a.output.unlink();raise
    receipt.update(extraction=prep['extraction'])
    print(json.dumps(receipt,indent=2,allow_nan=False))


if __name__=='__main__':main()
