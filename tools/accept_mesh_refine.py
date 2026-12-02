"""Apply bounded smoothing to the exact topology-repaired neural artifact."""
import argparse
import json
from pathlib import Path
from ezcad.mesh_refine import refine
from ezcad.mesh_repair import digest

def accept(directory):
    source=directory/'repaired.glb'
    raw=source.read_bytes()
    repaired=json.loads((directory/'repair-receipt.json').read_text())
    if repaired.get('passed') is not True or repaired.get('output_sha256')!=digest(raw):
        raise ValueError('Missing or mismatched repair receipt')
    data,receipt=refine(raw)
    if source.read_bytes()!=raw:raise ValueError('Refinement modified the repaired source')
    (directory/'refined.glb').write_bytes(data)
    (directory/'refinement-receipt.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt,indent=2))
    return receipt

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--directory',type=Path,required=True)
    accept(p.parse_args().directory)
