import unittest
from unittest.mock import patch
from ezcad.triposg_adapter import parameters, config, run, LOCK
import io
from PIL import Image

class TripoSGAdapter(unittest.TestCase):
    def test_parameters(self):
        self.assertEqual(parameters(50,42),(50,42))
        for steps,seed in [(19,42),(101,42),(True,42),(50,-1),(50,2**32)]:
            with self.assertRaises(ValueError):parameters(steps,seed)
    def test_unconfigured_no_fallback(self):
        b=io.BytesIO();Image.new('RGB',(32,32),'white').save(b,format='PNG')
        with patch('ezcad.triposg_adapter.config',return_value=None):
            with self.assertRaisesRegex(ValueError,'not configured'):run(b.getvalue(),allow_estimate=True)
            with self.assertRaisesRegex(ValueError,'CUDA'):run(b.getvalue(),allow_estimate=True,device='cpu')
            with self.assertRaisesRegex(ValueError,'Confirm'):run(b.getvalue())
        self.assertFalse(LOCK.locked())
