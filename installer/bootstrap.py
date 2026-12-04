"""Explicit update, rollback and launch entrypoint for the Windows bootstrap.

Run with the bootstrap's own Python runtime, not the installed CAD runtime.
The caller supplies an approved local release manifest. No silent updates.
"""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys

from installer.package_cache import acquire
from installer.release_fetch import fetch_manifest, discover_release
from installer.staged_install import activate, active_path, rollback

HEALTH = """
import json
import math
import threading
from urllib.request import build_opener, ProxyHandler
import cadquery
from ezcad.__main__ import Handler, ThreadingHTTPServer
from ezcad.workbenches import status
assert math.isclose(cadquery.Workplane('XY').box(10, 20, 30).val().Volume(), 6000)
assert all(item['available'] for item in status().values()), status()
server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    client = build_opener(ProxyHandler({}))
    url = 'http://127.0.0.1:%s/' % server.server_port
    with client.open(url, timeout=10) as response:
        assert response.status == 200 and b'EZ-CAD' in response.read()
    with client.open(url + 'api/workbenches', timeout=10) as response:
        assert all(item['available'] for item in json.load(response).values())
finally:
    server.shutdown()
    server.server_close()
    thread.join()
"""


@contextmanager
def exclusive(root):
    """OS-owned advisory lock, automatically released on process death."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".bootstrap.lock").open("a+b") as stream:
        if stream.seek(0, os.SEEK_END) == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def health_check(path):
    required = ("EZ-CAD.exe", "ezcad.ico", "runtime/python.exe", "runtime/pythonw.exe")
    if not all((path / name).is_file() for name in required):
        return False
    result = subprocess.run([str(path / "runtime/python.exe"), "-B", "-c", HEALTH],
                            cwd=path, timeout=120, check=False,
                            stdin=subprocess.DEVNULL)
    return result.returncode == 0


def update(root, manifest, *, offline=False, health=health_check):
    root = Path(root).resolve()
    with exclusive(root):
        packages = acquire(manifest, root / "cache", offline=offline)
        return activate(manifest, packages, root, health_check=health)


def restore(root, *, health=health_check):
    root = Path(root).resolve()
    with exclusive(root):
        return rollback(root, health_check=health)


def launch(root):
    root = Path(root).resolve()
    with exclusive(root):
        path = active_path(root)
        if path is None:
            raise RuntimeError("No installed version; run install first")
        exe = path / "EZ-CAD.exe"
        if not exe.is_file():
            raise FileNotFoundError("Installed launcher missing")
        return subprocess.Popen([str(exe)], cwd=path)


def default_root():
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs" / "EZ-CAD-Bootstrap"


def gui(root, *, smoke=False):
    from installer.bootstrap_gui import run_gui
    return run_gui(root, discover=discover_release, fetch=fetch_manifest,
                   update=update, restore=restore, launch=launch,
                   active=active_path, smoke=smoke)


def main():
    if len(sys.argv) == 1 and os.name == "nt":
        return gui(default_root())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    install = commands.add_parser("install")
    source = install.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", type=Path)
    source.add_argument("--release", help="Exact published GitHub release tag")
    install.add_argument("--offline", action="store_true")
    commands.add_parser("rollback")
    commands.add_parser("launch")
    commands.add_parser("shortcut")
    interface = commands.add_parser("gui")
    interface.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.command == "install":
            if args.offline and args.release:
                raise ValueError("Offline install requires a local manifest")
            manifest = (fetch_manifest(args.release) if args.release else
                        json.loads(args.manifest.read_text(encoding="utf-8")))
            print(update(args.root, manifest, offline=args.offline))
        elif args.command == "rollback":
            print(restore(args.root))
        elif args.command == "shortcut":
            from installer.start_menu import install_shortcut
            print(install_shortcut(args.root))
        elif args.command == "gui":
            return gui(args.root, smoke=args.smoke)
        else:
            launch(args.root)
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
        print("EZ-CAD bootstrap: " + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
