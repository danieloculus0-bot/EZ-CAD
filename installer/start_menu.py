"""Create an explicit per-user Start menu shortcut to the stable bootstrap.

The shortcut opens the current installation through the bootstrap rather than
pinning a version directory. No registry changes or automatic startup.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def install_shortcut(root, *, executable=None, appdata=None, runner=subprocess.run):
    if os.name != "nt":
        raise RuntimeError("Start menu integration requires Windows")
    if executable is None and not getattr(sys, "frozen", False):
        raise RuntimeError("Use the standalone bootstrap executable")
    source = Path(executable or sys.executable).resolve(strict=True)
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    stable = root / "EZ-CAD-Bootstrap.exe"
    if source != stable:
        fd, name = tempfile.mkstemp(prefix=".bootstrap-", suffix=".exe", dir=root)
        os.close(fd)
        try:
            shutil.copyfile(source, name)
            os.replace(name, stable)
        finally:
            Path(name).unlink(missing_ok=True)
    programs = Path(appdata or os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
    programs.mkdir(parents=True, exist_ok=True)
    shortcut = programs / "EZ-CAD (Bootstrap).lnk"
    env = dict(os.environ, EZCAD_SHORTCUT=str(shortcut), EZCAD_BOOTSTRAP=str(stable),
               EZCAD_ROOT=str(root))
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:EZCAD_SHORTCUT);"
              "$s.TargetPath=$env:EZCAD_BOOTSTRAP;"
              "$s.Arguments='--root \"'+$env:EZCAD_ROOT+'\" gui';"
              "$s.WorkingDirectory=$env:EZCAD_ROOT;$s.Save()")
    runner(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
           env=env, check=True, timeout=30)
    if not shortcut.is_file():
        raise RuntimeError("Start menu shortcut was not created")
    return shortcut
