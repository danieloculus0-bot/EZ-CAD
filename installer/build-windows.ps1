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
python -m pip install --only-binary=:all: --target $site -r requirements.txt
if($LASTEXITCODE){throw 'Dependency wheel installation failed'}
Copy-Item -Recurse ezcad (Join-Path $site 'ezcad')
@('python312.zip','.','Lib\site-packages','import site') | Set-Content -Encoding ascii (Join-Path $runtime 'python312._pth')
python -m pip install pillow
if($LASTEXITCODE){throw 'Icon dependency failed'}
python installer/make_icon.py
if($LASTEXITCODE){throw 'Icon generation failed'}
& "$runtime\python.exe" -c "import cadquery, cv2, pdfplumber, ezcad.kernel; print('Bundled runtime import OK')"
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
