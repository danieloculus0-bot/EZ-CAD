"""Fail closed if the installed FAIR engine differs from the approved source."""
from __future__ import annotations

import hashlib
import importlib.metadata
import importlib.util
import json
import platform
from pathlib import Path


def source_lock():
    return json.loads(Path(__file__).with_name("fair-source-lock.json").read_text(encoding="utf-8"))


def _blob(path):
    data = path.read_bytes()
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def verify_fair_engine():
    lock = source_lock()
    expected = {name: sha for name, sha in lock["files"].items() if name.endswith(".py")}
    spec = importlib.util.find_spec("hybrid_extraction")
    if spec is None or not spec.origin:
        raise ImportError("Approved FAIR engine is not installed")
    folder = Path(spec.origin).resolve().parent
    try:
        receipt = json.loads((folder / "fair_engine_receipt.json").read_text(encoding="utf-8"))
        if (receipt.get("schema") != 1 or receipt.get("revision") != lock["revision"]
                or receipt.get("source_files") != lock["files"]
                or receipt.get("adaptation") != "legacy Tk desktop UI removal only"
                or set(receipt.get("installed_files", {})) != set(expected)):
            raise ValueError("FAIR source receipt does not match approved baseline")
        for name, sha in expected.items():
            module = importlib.util.find_spec(name[:-3])
            if module is None or not module.origin:
                raise ValueError(f"FAIR module missing: {name}")
            path = Path(module.origin).resolve()
            if path != folder / name:
                raise ValueError(f"Unexpected FAIR module location: {name}")
            actual = _blob(path)
            if actual != receipt["installed_files"][name]:
                raise ValueError(f"FAIR installed hash mismatch: {name}")
            if name != "ez_fai_builder.py" and actual != sha:
                raise ValueError(f"FAIR baseline hash mismatch: {name}")
        for name, version in lock["dependencies"].items():
            if importlib.metadata.version(name) != version:
                raise ValueError(f"FAIR dependency differs from baseline: {name} (expected {version})")
    except (OSError, ValueError, KeyError, TypeError, importlib.metadata.PackageNotFoundError) as exc:
        raise ImportError(f"Approved FAIR engine verification failed: {exc}") from exc
    return {"revision": lock["revision"], "source_verified": True,
            "python_runtime": platform.python_version(),
            "standalone_python": lock["standalone_python"],
            "adapter": receipt["adaptation"]}

