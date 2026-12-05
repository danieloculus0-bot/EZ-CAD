"""Explicit, local STEP handoff to the separate experimental EZ-FEA solver."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile

# No downloaded code, user-supplied command, shell, or network access.
# Only the CAD process owner's environment can select the separate installation.
_CHILD = """
import sys, shutil
from pathlib import Path
source = Path(sys.argv[1])
try:
    from app import App
    window = App()
    if window.load_file(str(source)):
        window.mainloop()
    else:
        window.destroy()
finally:
    shutil.rmtree(source.parent, ignore_errors=True)
"""

def _configuration():
    root = os.environ.get("EZCAD_FEA_ROOT", "")
    interpreter = os.environ.get("EZCAD_FEA_PYTHON", "")
    if not root or not interpreter:
        raise ValueError("Set EZCAD_FEA_ROOT and EZCAD_FEA_PYTHON for the separately installed desktop solver.")
    root, interpreter = Path(root), Path(interpreter)
    if not root.is_absolute() or not interpreter.is_absolute():
        raise ValueError("EZ FEA configuration requires absolute local paths.")
    if not (root / "app.py").is_file() or not interpreter.is_file():
        raise ValueError("The configured EZ FEA installation or Python interpreter was not found.")
    return root, interpreter

def status():
    try:
        _configuration()
    except ValueError as exc:
        return {"launch_available": False, "reason": str(exc), "scope": "STEP handoff"}
    return {"launch_available": True, "scope": "Configured launcher only; solver readiness is not verified"}

def native_properties(model):
    from .hybrid import active as hybrid_active
    from .kernel import preview
    if not isinstance(model, dict) or not isinstance(model.get("features"), list):
        raise ValueError("Expected a native CAD document.")
    if model.get("sheet_flat_view") or hybrid_active(model) or any(f.get("type") == "component" and not f.get("suppressed") for f in model["features"]):
        raise ValueError("Use one formed native solid part, not a flat-view, mesh or assembly document.")
    properties = preview(model).get("properties")
    if not properties or properties.get("solids") != 1 or not properties.get("volume", 0) > 0:
        raise ValueError("Create one closed native solid before starting EZ FEA.")
    return properties

def _export(model, target):
    from .kernel import export_model
    native_properties(model)
    export_model(model, target, "STEP")

def handle(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid EZ FEA request.")
    operation = data.get("operation")
    if operation == "status" and set(data) == {"operation"}:
        return status()
    if operation == "beam" and set(data) == {"operation", "model", "setup"}:
        from .beam_preview import solve
        return solve(native_properties(data["model"]), data["setup"])
    if operation not in ("export", "launch") or set(data) != {"operation", "model"}:
        raise ValueError("Unsupported EZ FEA operation.")
    if operation == "export":
        with tempfile.TemporaryDirectory(prefix="ezcad-fea-") as directory:
            target = Path(directory) / "part.step"
            _export(data["model"], target)
            return target.read_bytes()
    root, interpreter = _configuration()
    directory = Path(tempfile.mkdtemp(prefix="ezcad-fea-"))
    try:
        target = directory / "part.step"
        _export(data["model"], target)
        subprocess.Popen([str(interpreter), "-c", _CHILD, str(target)], cwd=str(root),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         shell=False)
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return {"message": "EZ FEA process started with a native STEP snapshot. Review the solver window; launch is not a completed analysis."}
