"""Check assembled bootstrap assets against the exact release identity."""
import argparse
import hashlib
import json
from pathlib import Path

from installer.package_cache import validate_manifest, verified

EXPECTED = {"cad": "EZ-CAD-application.zip", "runtime": "EZ-CAD-runtime.zip"}


def check_receipt(root, name):
    path = root / name
    receipt = (root / (name + ".sha256")).read_text(encoding="ascii").split()
    if len(receipt) != 2 or receipt[1] != name:
        raise ValueError("Invalid receipt: " + name)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("Missing release asset: " + name)
    if not verified(path, {"size": path.stat().st_size, "sha256": receipt[0]}):
        raise ValueError("Release asset digest mismatch: " + name)


def verify_release(root, tag, version):
    root = Path(root)
    check_receipt(root, "EZ-CAD-manifest.json")
    check_receipt(root, "EZ-CAD-Bootstrap.exe")
    check_receipt(root, "EZ-CAD-Setup-x64.exe")
    manifest = json.loads((root / "EZ-CAD-manifest.json").read_text(encoding="utf-8"))
    packages = validate_manifest(manifest)
    if manifest["tag"] != tag or manifest["version"] != version:
        raise ValueError("Release identity mismatch")
    if {p["group"]: p["name"] for p in packages} != EXPECTED:
        raise ValueError("Unexpected release package layout")
    for p in packages:
        if not verified(root / p["name"], p):
            raise ValueError("Release package verification failed: " + p["name"])
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    verify_release(args.directory, args.tag, args.version)
    print("Release identity and all asset SHA-256 receipts verified.")


if __name__ == "__main__":
    main()
