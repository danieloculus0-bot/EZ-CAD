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
$fair=Get-PinnedSource 'EZ-FAIR' '51208687be42b91c9ffed75fc5ae8f108b330e8f'
$cam=Get-PinnedSource 'EZ-CAM' 'e7fa46bfc0028a76fc5a4fb36cc64bcb785e66b8'
python -m pip install --only-binary=:all: --target $site -r requirements.txt -r (Join-Path $fair 'requirements.txt')
if($LASTEXITCODE){throw 'Combined dependency wheel installation failed'}
# FAIR's existing parser imports tkinter, even without opening the legacy GUI.
# Use the matching CPython installation's standard library and Tcl/Tk runtime.
$full=python -c "import sys; print(sys.base_prefix)"
$version=python -c "import platform; print(platform.python_version())"
if($version -ne $pythonVersion){throw "Need CPython $pythonVersion, found $version"}
Copy-Item -Recurse (Join-Path $full 'Lib\tkinter') $site
Copy-Item -Recurse (Join-Path $full 'tcl') $runtime
foreach($name in @('_tkinter.pyd','tcl86t.dll','tk86t.dll')){
    Copy-Item (Join-Path $full "DLLs\$name") $runtime
}
# Tcl/Tk can depend on the MSVC runtime shipped alongside full CPython.
Get-ChildItem (Join-Path $full 'vcruntime*.dll') -ErrorAction SilentlyContinue | Copy-Item -Destination $runtime -Force
$fairModules=@('controlled_handoff','dimension_tolerance','extractor_active','extractor_engine','extractor_fraction_weld_patch','extractor_precision_patch','ez_fai_builder','ez_fair','ez_fair_enhancements','fai_template_writer','hybrid_extraction','default_fai_template','local_test_runner','ocr_support','polished_gui')
foreach($name in $fairModules){Copy-Item (Join-Path $fair "$name.py") $site}
Copy-Item -Recurse (Join-Path $cam 'ezcam') $site
$notices=Join-Path $runtime 'licenses'
New-Item -ItemType Directory -Force $notices | Out-Null
Copy-Item (Join-Path $fair 'LICENSE') (Join-Path $notices 'EZ-FAIR-LICENSE.txt')
Copy-Item (Join-Path $cam 'LICENSE') (Join-Path $notices 'EZ-CAM-LICENSE.txt')
@('EZ-FAIR 51208687be42b91c9ffed75fc5ae8f108b330e8f','EZ-CAM e7fa46bfc0028a76fc5a4fb36cc64bcb785e66b8','Application sources MIT; third-party libraries retain their own terms and metadata.') | Set-Content -Encoding ascii (Join-Path $notices 'WORKBENCH-SOURCES.txt')
Copy-Item -Recurse ezcad (Join-Path $site 'ezcad')
@('python312.zip','.','Lib\site-packages','import site') | Set-Content -Encoding ascii (Join-Path $runtime 'python312._pth')
python -m pip install pillow
if($LASTEXITCODE){throw 'Icon dependency failed'}
python installer/make_icon.py
if($LASTEXITCODE){throw 'Icon generation failed'}
& "$runtime\python.exe" -c "import cadquery, cv2, pdfplumber, ezcad.kernel; from ezcad.workbenches import status; assert all(v['available'] for v in status().values()), status(); print('Bundled runtime import OK')"
if($LASTEXITCODE){throw 'Bundled runtime smoke failed'}
& "$runtime\python.exe" -c "import sys,unittest;sys.path.insert(0,r'tests');r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover('tests'));sys.exit(not r.wasSuccessful())"
if($LASTEXITCODE){throw 'Bundled geometry tests failed'}
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /platform:x64 /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /win32icon:build\ezcad.ico /out:build\EZ-CAD.exe installer\Launcher.cs
if($LASTEXITCODE){throw 'Launcher compilation failed'}
$compiler=Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Inno Setup 6\ISCC.exe'
if(!(Test-Path $compiler)){throw 'Inno Setup compiler unavailable'}
& $compiler installer\ezcad.iss
if($LASTEXITCODE){throw 'Installer compilation failed'}
