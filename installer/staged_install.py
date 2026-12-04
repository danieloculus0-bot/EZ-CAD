"""Stage verified release ZIPs and atomically select a complete installation.

The bootstrap must serialize calls, launch via active_path(), and keep its
own files outside versions/. User CAD documents never belong in this store.
"""
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import uuid
import zipfile

from installer.package_cache import validate_manifest, verified

ID = re.compile(r"[0-9a-f]{32}\Z")
INVALID = re.compile(r'[<>:"|?*\x00-\x1f]')
RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{prefix}{n}" for prefix in ("COM", "LPT") for n in "123456789¹²³"
}


def _state(root):
    path = root / "active.json"
    if not path.exists():
        return {"schema": 1, "current": None, "previous": None}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise ValueError("Invalid activation state")
    for key in ("current", "previous"):
        item = value[key]
        if item is not None and (not isinstance(item, str) or not ID.fullmatch(item)):
            raise ValueError("Invalid installation identifier")
    return value


def _write_state(root, state):
    fd, name = tempfile.mkstemp(prefix=".active-", dir=root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, root / "active.json")
    finally:
        Path(name).unlink(missing_ok=True)


def _installed(root, identity):
    if identity is None:
        return None
    path = root / "versions" / identity
    if not path.is_dir() or path.is_symlink():
        raise FileNotFoundError("Selected installation missing")
    return path


def active_path(root):
    root = Path(root).resolve()
    return _installed(root, _state(root)["current"])


def _parts(info):
    name = info.filename
    if info.orig_filename != name or "\\" in name:
        raise ValueError("Unsafe archive path")
    if info.is_dir():
        name = name[:-1]
    parts = name.split("/")
    for part in parts:
        if (not part or part in (".", "..") or part.endswith((".", " "))
                or INVALID.search(part)
                or part.split(".")[0].rstrip(" ").upper() in RESERVED):
            raise ValueError("Unsafe archive path: " + name)
    mode = stat.S_IFMT(info.external_attr >> 16)
    if mode not in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG):
        raise ValueError("Unsupported archive member type")
    return parts


def _extract(archive, target, seen):
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            parts = _parts(info)
            for n in range(1, len(parts) + 1):
                relative = "/".join(parts[:n])
                key = relative.casefold()
                directory = n < len(parts) or info.is_dir()
                previous = seen.get(key)
                if previous and (previous != (relative, directory) or not directory):
                    raise ValueError("Conflicting archive entry: " + relative)
                seen[key] = (relative, directory)
            destination = target.joinpath(*parts)
            if info.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as source, destination.open("xb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)


def activate(manifest, packages, root, *, health_check):
    """Verify and unpack all packages, test complete payload, then switch.

    health_check(path) must return True only for a usable application. An
    exception or False leaves the old selection unchanged. Old versions
    remain available for explicit rollback. No files in the old install
    are modified.
    """
    records = validate_manifest(manifest)
    root = Path(root).resolve()
    versions = root / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    old = _state(root)
    _installed(root, old["current"])
    identity = uuid.uuid4().hex
    stage = Path(tempfile.mkdtemp(prefix=".stage-", dir=versions))
    destination = versions / identity
    moved = False
    switching = False
    try:
        seen = {}
        for record in records:
            archive = Path(packages[record["group"]])
            if not verified(archive, record):
                raise ValueError("Unverified package: " + record["group"])
            _extract(archive, stage, seen)
        stage.rename(destination)
        moved = True
        if health_check(destination) is not True:
            raise RuntimeError("Staged application failed health check")
        switching = True
        _write_state(root, {"schema": 1, "current": identity, "previous": old["current"]})
    except BaseException:
        # Once pointer publication begins, keep the candidate even if interrupted.
        # Deleting it could invalidate an already-published pointer.
        if not switching:
            shutil.rmtree(destination if moved else stage, ignore_errors=True)
        raise
    return destination


def rollback(root, *, health_check):
    """Check the previous version before atomically restoring its selection."""
    root = Path(root).resolve()
    state = _state(root)
    target = _installed(root, state["previous"])
    if target is None:
        raise RuntimeError("No previous installation")
    if health_check(target) is not True:
        raise RuntimeError("Previous application failed health check")
    _write_state(root, {"schema": 1, "current": state["previous"],
                        "previous": state["current"]})
    return target
