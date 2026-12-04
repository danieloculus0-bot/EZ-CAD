"""Provision the optional local TripoSR engine. No paid API or account needed."""
import argparse, hashlib, os, subprocess, sys, venv
from pathlib import Path

SOURCE='107cefdc244c39106fa830359024f6a2f1c78871'
WEIGHTS='2ba2f5591f8eb0821784764ab9ab99a12e1abb08'
WEIGHT_SHA='429e2c6b22a0923967459de24d67f05962b235f79cde6b032aa7ed2ffcd970ee'
CUBES='a9ac95aa329957ba646e7bb057f825f5dfa77f38'
def run(*args,**kw):subprocess.run([str(x) for x in args],check=True,**kw)
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,default=Path.home()/'.ezcad'/'triposr');p.add_argument('--torch-index',default='https://download.pytorch.org/whl/cpu',choices=['https://download.pytorch.org/whl/cpu','https://download.pytorch.org/whl/cu124']);a=p.parse_args()
    if sys.version_info[:2]!=(3,11):raise SystemExit('Use Python 3.11 for the separate inference environment')
    root=a.directory.resolve();root.mkdir(parents=True,exist_ok=True);src=root/'source';weights=root/'weights';env=root/'venv'
    # Never advertise a partially reinstalled engine as ready.
    (root/'engine.json').unlink(missing_ok=True)
    if not src.exists():run('git','clone','https://github.com/VAST-AI-Research/TripoSR.git',src)
    run('git','-C',src,'checkout','--detach',SOURCE)
    if not env.exists():venv.EnvBuilder(with_pip=True).create(env)
    py=env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    run(py,'-m','pip','install','--upgrade','pip','setuptools','wheel','cmake','ninja')
    run(py,'-m','pip','install','torch==2.6.0','--index-url',a.torch_index)
    run(py,'-m','pip','install','numpy==1.26.4','omegaconf==2.3.0','Pillow==10.4.0','einops==0.7.0','transformers==4.35.2','trimesh==4.11.1','rembg[cpu]==2.0.61','opencv-python-headless==4.11.0.86','huggingface-hub>=0.20,<1','imageio[ffmpeg]','xatlas==0.0.9','moderngl==5.10.0')
    # The pinned torchmcubes revision uses scikit-build-core, not setuptools.
    # Build against the already installed PyTorch ABI (no isolated second torch).
    run(py,'-m','pip','install','scikit-build-core>=1.0,<2','pybind11>=2.10,<4')
    torch_prefix=subprocess.check_output([str(py),'-c','import torch; print(torch.utils.cmake_prefix_path)'],text=True).strip()
    build_env={**os.environ,'CMAKE_PREFIX_PATH':torch_prefix+os.pathsep+os.environ.get('CMAKE_PREFIX_PATH','')}
    if a.torch_index.endswith('/cpu'):
        # A CPU wheel must not pick up an unrelated system CUDA compiler.
        build_env['CMAKE_ARGS']=(build_env.get('CMAKE_ARGS','')+' -DCMAKE_CUDA_COMPILER=NOTFOUND').strip()
    run(py,'-m','pip','install','--no-build-isolation','git+https://github.com/tatsy/torchmcubes.git@'+CUBES,env=build_env)
    run(py,'-c','import torch, torchmcubes; v,f=torchmcubes.marching_cubes(torch.arange(27,dtype=torch.float32).reshape(3,3,3),13.5); assert len(v)>0 and len(f)>0')
    weights.mkdir(exist_ok=True)
    run(py,'-c',"from huggingface_hub import hf_hub_download; import sys; [hf_hub_download('stabilityai/TripoSR', filename=f, revision=sys.argv[1], local_dir=sys.argv[2]) for f in ('config.yaml','model.ckpt')]; hf_hub_download('facebook/dino-vitb16', filename='config.json')",WEIGHTS,weights)
    if digest(weights/'model.ckpt')!=WEIGHT_SHA:raise SystemExit('Official checkpoint SHA256 mismatch')
    e={**os.environ,'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','TORCH_FORCE_WEIGHTS_ONLY_LOAD':'1'}
    # Provision the upstream checksum-verified segmentation weight at setup,
    # not when a private image is being reconstructed.
    run(py,'-c',"from rembg.sessions.u2net import U2netSession; U2netSession.download_models()",env={**e,'U2NET_HOME':str(weights)})
    with (weights/'u2net.onnx').open('rb') as handle:
        if hashlib.file_digest(handle,lambda:hashlib.md5(usedforsecurity=False)).hexdigest()!='60024c5c889badc19c04ad937298a77b':raise SystemExit('Background-removal checkpoint checksum mismatch')
    run(py,src/'run.py','--help',cwd=src,env=e)
    import json
    config={'root':str(src),'python':str(py),'weights':str(weights),'source_revision':SOURCE,'checkpoint_sha256':WEIGHT_SHA}
    pending=root/'engine.json.tmp';pending.write_text(json.dumps(config,indent=2),encoding='utf-8');pending.replace(root/'engine.json')
    print('Engine installed; real inference acceptance remains required.')
if __name__=='__main__':main()
