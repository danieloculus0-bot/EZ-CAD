$ErrorActionPreference='Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$pythonVersion='3.12.10'
$build=Join-Path $PWD 'build'
$runtime=Join-Path $build 'runtime'
if(Test-Path $runtime){Remove-Item -Recurse -Force $runtime}
New-Item -ItemType Directory -Force $runtime | Out-Null
$zip=Join-Path $build 'python-embed.zip'
Invoke-WebRequest "https://www.python.org/ftp/python/$pythonVersion/python-$pythonVersion-embed-amd64.zip" -OutFile $zip
Expand-Archive -Path $zip -DestinationPath $runtime -Force
$site=Join-Path $runtime 'Lib\site-packages'
New-Item -ItemType Directory -Force $site | Out-Null
# Pin both original engines, not moving branches. Do not ship fixtures or customer files.
$moduleRoot=Join-Path $build 'workbench-sources'
if(Test-Path $moduleRoot){Remove-Item -Recurse -Force $moduleRoot}
New-Item -ItemType Directory -Force $moduleRoot | Out-Null
function Get-PinnedSource($name,$revision){
    $archive=Join-Path $moduleRoot "$name.zip"
    Invoke-WebRequest "https://codeload.github.com/danieloculus0-bot/$name/zip/$revision" -OutFile $archive
    Expand-Archive -Path $archive -DestinationPath $moduleRoot -Force
    $folder=Join-Path $moduleRoot "$name-$revision"
    if(!(Test-Path $folder)){throw "Missing pinned source $name"}
    return $folder
}
$fairLock=Get-Content -Raw ezcad/fair-source-lock.json | ConvertFrom-Json
$fair=Get-PinnedSource 'EZ-FAIR' $fairLock.revision
$cam=Get-PinnedSource 'EZ-CAM' 'e7fa46bfc0028a76fc5a4fb36cc64bcb785e66b8'
python -m pip install --only-binary=:all: --target $site -r requirements.txt -r (Join-Path $fair 'requirements.txt') 'onnxruntime==1.23.2' 'absl-py' 'certifi' 'flatbuffers' 'matplotlib' 'sounddevice'
if($LASTEXITCODE){throw 'Combined dependency wheel installation failed'}
# MediaPipe declares opencv-contrib-python; face tasks use the already bundled
# headless cv2 namespace. Avoid installing competing cv2 wheels into one target.
python -m pip install --only-binary=:all: --no-deps --target $site 'mediapipe==0.10.32'
if($LASTEXITCODE){throw 'Human landmark runtime installation failed'}
# Stage only hash-verified source; keep the existing CAD-native GUI.
python installer/stage-fair-engine.py $fair $site
if($LASTEXITCODE){throw 'Approved FAIR source staging failed'}
Copy-Item -Recurse (Join-Path $cam 'ezcam') $site
$notices=Join-Path $runtime 'licenses'
New-Item -ItemType Directory -Force $notices | Out-Null
Copy-Item (Join-Path $fair 'LICENSE') (Join-Path $notices 'EZ-FAIR-LICENSE.txt')
Copy-Item (Join-Path $cam 'LICENSE') (Join-Path $notices 'EZ-CAM-LICENSE.txt')
@(("EZ-FAIR " + $fairLock.revision),'EZ-CAM e7fa46bfc0028a76fc5a4fb36cc64bcb785e66b8','Application sources MIT; third-party libraries retain their own terms and metadata.') | Set-Content -Encoding ascii (Join-Path $notices 'WORKBENCH-SOURCES.txt')
Copy-Item -Recurse ezcad (Join-Path $site 'ezcad')
@('python312.zip','.','Lib\site-packages','import site') | Set-Content -Encoding ascii (Join-Path $runtime 'python312._pth')
python -m pip install 'Pillow==13.0.0'
if($LASTEXITCODE){throw 'Icon dependency failed'}
python installer/make_icon.py
if($LASTEXITCODE){throw 'Icon generation failed'}
& "$runtime\python.exe" -c "import cadquery, cv2, pdfplumber, ezcad.kernel, mediapipe, onnxruntime; assert hasattr(mediapipe.tasks.vision,'FaceLandmarker'); from ezcad.workbenches import status; assert all(v['available'] for v in status().values()), status(); print('Bundled runtime import OK')"
if($LASTEXITCODE){throw 'Bundled runtime smoke failed'}
# Keep the embedded runtime authoritative; append the checkout solely for
# source-only verification helpers (e.g. tools.feature_fidelity).
& "$runtime\python.exe" -c "import sys,unittest;from pathlib import Path;import ezcad;assert Path(ezcad.__file__).resolve().is_relative_to(Path(sys.executable).resolve().parent),ezcad.__file__;sys.path.insert(0,str(Path('tests').resolve()));sys.path.append(str(Path.cwd()));r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover('tests'));sys.exit(not r.wasSuccessful())"
if($LASTEXITCODE){throw 'Bundled geometry tests failed'}
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /platform:x64 /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /win32icon:build\ezcad.ico /out:build\EZ-CAD.exe installer\Launcher.cs
if($LASTEXITCODE){throw 'Launcher compilation failed'}
$compiler=Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Inno Setup 6\ISCC.exe'
if(!(Test-Path $compiler)){throw 'Inno Setup compiler unavailable'}
& $compiler installer\ezcad.iss
if($LASTEXITCODE){throw 'Installer compilation failed'}
