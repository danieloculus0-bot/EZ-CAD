import io
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ezcad import human_runtime as h


class Response(io.BytesIO):
    def geturl(self):return 'https://fixture.invalid/model'


class HumanRuntime(unittest.TestCase):
    def test_atomic_download_and_corruption(self):
        data=b'fixture model'; spec={'face_landmarker.task':('https://fixture.invalid/model',len(data),hashlib.sha256(data).hexdigest())}
        with tempfile.TemporaryDirectory() as tmp,patch.object(h,'MODELS',spec):
            root=Path(tmp)
            with patch.object(h.urllib.request,'urlopen',return_value=Response(b'wrong')):
                with self.assertRaisesRegex(ValueError,'checksum'):
                    h.provision(root)
            self.assertEqual(list(root.iterdir()),[])
            with patch.object(h.urllib.request,'urlopen',return_value=Response(data)) as get:
                self.assertEqual(h.provision(root),{'face_landmarker.task':spec['face_landmarker.task'][2]})
                self.assertEqual(h.verified('face_landmarker.task',root).read_bytes(),data)
                h.provision(root)
                self.assertEqual(get.call_count,1)

    def test_no_download_without_explicit_confirmation(self):
        from ezcad.multiview import execute
        with patch.object(h,'provision') as download:
            with self.assertRaisesRegex(ValueError,'Confirm'):
                execute({'operation':'human_provision'})
            download.assert_not_called()

    def test_foreground_preprocessing_and_mask_shape(self):
        import numpy as np
        from PIL import Image
        from types import SimpleNamespace
        class Session:
            def get_inputs(self):return [SimpleNamespace(name='input')]
            def run(self,outputs,inputs):
                self.input=inputs['input']
                pred=np.zeros((1,1,320,320),np.float32)
                pred[:,:,80:240,80:240]=1
                return [pred]
        s=Session(); mask=h.foreground_mask(s,Image.new('RGB',(160,80),(120,80,40)))
        self.assertEqual(s.input.shape,(1,3,320,320))
        self.assertEqual(s.input.dtype,np.float32)
        self.assertEqual(mask.shape,(80,160))
        self.assertTrue(mask[40,80]);self.assertFalse(mask[0,0])
