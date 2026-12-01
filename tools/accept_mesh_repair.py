"""Repair the exact inferred mesh and preserve its original artifact."""
import argparse
import json
from pathlib import Path
from ezcad.mesh_repair import repair,digest
from ezcad.mesh_components import inspect

def accept(directory):
    source=directory/'reconstructed.glb'
    raw=source.read_bytes()
    receipt=json.loads((directory/'receipt.json').read_text())
    if receipt.get('actual_neural_inference') is not True or receipt.get('output_sha256')!=digest(raw):
        raise ValueError('Original inference artifact integrity mismatch')
    data,report=repair(raw)
    if source.read_bytes()!=raw:
        raise ValueError('Original inference artifact changed')
    (directory/'repaired.glb').write_bytes(data)
    (directory/'repair-receipt.json').write_text(json.dumps(report,indent=2))
    components=inspect(data)
    (directory/'component-report.json').write_text(json.dumps(components,indent=2))
    print(json.dumps(report,indent=2))
    print('Connected shells:',components['count'],'single closed shell:',components['single_closed_shell'])
    if not report['passed'] or not report['native_import']:
        raise ValueError('Conservative mesh repair did not meet native import topology requirements')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--directory',type=Path,required=True)
    accept(p.parse_args().directory)
