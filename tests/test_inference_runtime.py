"""Component tests only: never count these as neural inference acceptance."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from ezcad.generation import engine_config, probe_device, engine_env, photo_mesh

class InferenceRuntime(unittest.TestCase):
    def test_discover_installed_engine(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);engine=root/'.ezcad'/'triposr';engine.mkdir(parents=True)
            source=root/'source';source.mkdir();(source/'run.py').touch()
            weights=root/'weights';weights.mkdir()
            (weights/'config.yaml').touch();(weights/'model.ckpt').touch()
            config={'root':str(source),'python':sys.executable,'weights':str(weights)}
            (engine/'engine.json').write_text(json.dumps(config),encoding='utf-8')
            with patch.dict(os.environ,{'EZCAD_TRIPOSR_ROOT':'','EZCAD_TRIPOSR_PYTHON':'','EZCAD_TRIPOSR_WEIGHTS':''}),patch('ezcad.generation.Path.home',return_value=root):
                self.assertEqual(engine_config(),(source.resolve(),Path(sys.executable).resolve(),weights.resolve()))
                (weights/'model.ckpt').unlink()
                self.assertIsNone(engine_config())
    def test_device_probe(self):
        import subprocess
        for available in ('CPU','CUDA'):
            response=subprocess.CompletedProcess([],0,stdout=available+'\n',stderr='')
            with patch('ezcad.generation.subprocess.run',return_value=response):
                self.assertEqual(probe_device((Path('.'),Path(sys.executable),Path('.')),'auto'),'cuda:0' if available=='CUDA' else 'cpu')
                self.assertEqual(probe_device((Path('.'),Path(sys.executable),Path('.')),'cpu'),'cpu')
                if available=='CPU':
                    with self.assertRaisesRegex(ValueError,'CUDA requested'):probe_device((Path('.'),Path(sys.executable),Path('.')),'cuda:0')
    def test_offline_environment(self):
        e=engine_env()
        for k in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','TORCH_FORCE_WEIGHTS_ONLY_LOAD'):
            self.assertEqual(e[k],'1')
    def test_parameter_validation(self):
        with self.assertRaisesRegex(ValueError,'resolution'):photo_mesh(b'',True,resolution=512)
        with self.assertRaisesRegex(ValueError,'CPU or CUDA'):photo_mesh(b'',True,device='remote')
