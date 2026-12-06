"""The capability manifest must match the headless contract exactly (axiom-capability/1)."""
import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ezcad.agent import execute
from ezcad.capabilities import manifest

ROOT = Path(__file__).resolve().parents[1]
BLOCK = {'version': 1, 'units': 'in', 'features': [
    {'id': 's', 'type': 'sketch', 'kind': 'rectangle', 'plane': 'XY', 'x': 0, 'y': 0, 'w': 20, 'h': 10},
    {'id': 'e', 'type': 'extrude', 'sketch': 's', 'distance': 5}]}


def dispatched_operations():
    """Operation names the dispatcher compares against, read from agent.py source."""
    tree = ast.parse((ROOT / 'ezcad' / 'agent.py').read_text(encoding='utf-8'))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == 'op':
            for comp in node.comparators:
                if isinstance(comp, ast.Constant) and isinstance(comp.value, str):
                    names.add(comp.value)
                elif isinstance(comp, ast.Tuple):
                    names |= {e.value for e in comp.elts if isinstance(e, ast.Constant)}
    return names


class CapabilityManifest(unittest.TestCase):
    def test_manifest_and_dispatcher_declare_the_same_operations(self):
        declared = {op['id'] for op in manifest()['operations']}
        self.assertEqual(declared, dispatched_operations())

    def test_shape_and_effects(self):
        m = manifest()
        self.assertEqual(m['contract'], 'axiom-capability/1')
        ids = [op['id'] for op in m['operations']]
        self.assertEqual(len(ids), len(set(ids)))
        for op in m['operations']:
            self.assertIn(op['effect'], m['effects'])
            self.assertIn(op['status'], ('qualified', 'experimental'))
            self.assertTrue(op['summary'] and op['receipt'])
        json.dumps(m, allow_nan=False)

    def test_qualified_operations_return_declared_receipts(self):
        ops = {op['id']: op for op in manifest()['operations']}
        inspect = execute({'version': 1, 'operation': 'inspect', 'model': BLOCK})
        self.assertTrue(set(ops['inspect']['receipt']) <= set(inspect))
        self.assertAlmostEqual(inspect['properties']['volume_mm3'], 1000, places=6)
        verify = execute({'version': 1, 'operation': 'verify', 'model': BLOCK,
                          'expect': {'volume_mm3': {'value': 1000, 'tolerance': 1e-6}}})
        self.assertTrue(set(ops['verify']['receipt']) <= set(verify) and verify['passed'])
        with tempfile.TemporaryDirectory() as out:
            exported = execute({'version': 1, 'operation': 'export', 'model': BLOCK, 'format': 'STEP'}, out)
            self.assertTrue(set(ops['export']['receipt']) <= set(exported))
            self.assertTrue(Path(exported['artifact']['path']).is_relative_to(Path(out)))

    def test_unknown_operation_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'Unknown operation'):
            execute({'version': 1, 'operation': 'format_disk', 'model': BLOCK})

    def test_cli_publishes_manifest(self):
        out = subprocess.run([sys.executable, '-m', 'ezcad.agent', '--capabilities'], cwd=ROOT,
                             capture_output=True, text=True, timeout=120, check=True).stdout
        self.assertEqual(json.loads(out)['contract'], 'axiom-capability/1')


if __name__ == '__main__':
    unittest.main()
