"""Prevent the parameter UI from silently dropping supported dimensions."""
import re
import unittest
from pathlib import Path
from ezcad.parameters import FIELDS


class ParameterUIContract(unittest.TestCase):
    def test_all_server_dimension_fields_have_ui_entries(self):
        js = (Path(__file__).resolve().parents[1] / 'ezcad' / 'workbenches.js').read_text(encoding='utf-8')
        match = re.search(r'const available=\{([^\n]+)\};', js)
        self.assertIsNotNone(match)
        actual = {name: set(re.findall(r"'([^']+)'", fields))
                  for name, fields in re.findall(r'(\w+):\[([^\]]*)\]', match.group(1))}
        self.assertEqual(actual, FIELDS)
