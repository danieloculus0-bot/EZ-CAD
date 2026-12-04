"""Build deterministic split ZIP payloads from the existing Windows build.

The CAD package contains the application and launcher. The runtime package
contains Python and third-party dependencies. Identical input bytes produce
identical ZIPs with the same Python/zlib build. No user files are included.
"""
import argparse
import json
from pathlib import Path
import shutil
import zipfile

from installer.release_manifest import build_manifest

APP = Path("runtime/Lib/site-packages/ezcad")
FIXED = (1980, 1, 1, 0, 0, 0)


def _files(root):
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        if path.is_symlink():
            raise ValueError("Symlink in release build: " + str(path))
        if path.is_file():
            relative = path.relative_to(root)
            if "__pycache__" in relative.parts or path.suffix.lower() in (".pyc", ".pyo"):
                continue
            yield relative, path


def _zip(destination, entries):
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6, allowZip64=True) as archive:
        for relative, source in sorted(entries, key=lambda pair: pair[0].as_posix()):
            info = zipfile.ZipInfo(relative.as_posix(), FIXED)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            info.file_size = source.stat().st_size
            with source.open("rb") as reader, archive.open(info, "w") as writer:
                shutil.copyfileobj(reader, writer, length=1024 * 1024)


def package(build, license_file, output, version, tag):
    build, license_file, output = map(Path, (build, license_file, output))
    required = ["runtime/python.exe", "runtime/pythonw.exe",
                "runtime/Lib/site-packages/ezcad/__main__.py",
                "EZ-CAD.exe", "ezcad.ico"]
    for name in required:
        if not (build / name).is_file():
            raise FileNotFoundError("Incomplete Windows build: " + name)
    if not license_file.is_file():
        raise FileNotFoundError("License missing")
    if output.resolve().is_relative_to((build / "runtime").resolve()):
        raise ValueError("Output must not be inside runtime")
    cad = [(Path("EZ-CAD.exe"), build / "EZ-CAD.exe"),
           (Path("ezcad.ico"), build / "ezcad.ico"),
           (Path("LICENSE"), license_file)]
    runtime = []
    for relative, source in _files(build / "runtime"):
        name = Path("runtime") / relative
        (cad if name.is_relative_to(APP) else runtime).append((name, source))
    output.mkdir(parents=True, exist_ok=True)
    assets = [("cad", output / "EZ-CAD-application.zip"),
              ("runtime", output / "EZ-CAD-runtime.zip")]
    _zip(assets[0][1], cad)
    _zip(assets[1][1], runtime)
    manifest = build_manifest(version, tag, assets)
    (output / "EZ-CAD-manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--license", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    package(args.build, args.license, args.output, args.version, args.tag)


if __name__ == "__main__":
    main()
