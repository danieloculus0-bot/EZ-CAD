"""Offline release package manifest builder; no network or user data access."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import quote

ORIGIN = "https://github.com/danieloculus0-bot/EZ-CAD/releases/download/"
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")

def digest(path):
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
            size += len(block)
    return h.hexdigest(), size

def build_manifest(version, tag, packages):
    if not TOKEN.fullmatch(version) or not TOKEN.fullmatch(tag):
        raise ValueError("Invalid version or release tag")
    records = []
    names = set()
    groups = set()
    for group, path in sorted(packages, key=lambda pair: pair[0]):
        path = Path(path)
        if not TOKEN.fullmatch(group) or not TOKEN.fullmatch(path.name):
            raise ValueError("Invalid package group or asset name")
        if group.casefold() in groups or path.name.casefold() in names:
            raise ValueError("Duplicate package group or asset name")
        groups.add(group.casefold())
        names.add(path.name.casefold())
        sha, size = digest(path)
        if not size:
            raise ValueError("Empty package")
        records.append({"group": group, "name": path.name, "sha256": sha,
                        "size": size, "url": ORIGIN + quote(tag) + "/" + quote(path.name)})
    if not records:
        raise ValueError("No packages")
    return {"schema": 1, "version": version, "tag": tag, "packages": records}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("packages", nargs="+", help="group=local_asset_path")
    args = parser.parse_args()
    pairs = [item.split("=", 1) for item in args.packages]
    manifest = build_manifest(args.version, args.tag, pairs)
    args.output.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
