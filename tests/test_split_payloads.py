import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from installer import split_payloads
    from installer.staged_install import activate
finally:
    sys.path.pop(0)


class SplitPayloadTests(unittest.TestCase):
    def test_reproducible_split_and_reassembly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = root / "build"
            paths = {
                "runtime/python.exe": b"python",
                "runtime/pythonw.exe": b"pythonw",
                "runtime/Lib/site-packages/ezcad/__main__.py": b"version one",
                "runtime/Lib/site-packages/cadquery/__init__.py": b"dependency",
                "runtime/Lib/site-packages/ezcad/__pycache__/main.pyc": b"volatile",
                "runtime/python312._pth": b".",
                "EZ-CAD.exe": b"launcher",
                "ezcad.ico": b"icon",
            }
            for name, data in paths.items():
                path = build / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            license_file = root / "LICENSE"
            license_file.write_text("MIT", encoding="utf-8")
            def generate(tag):
                out = root / tag
                manifest = split_payloads.package(build, license_file, out, tag, tag)
                return manifest, {p["group"]: out / p["name"] for p in manifest["packages"]}
            first, packages = generate("v1")
            for name in paths:
                os.utime(build / name, (1700000000, 1700000000))
            second, _ = generate("v1-repeat")
            self.assertEqual([p["sha256"] for p in first["packages"]],
                             [p["sha256"] for p in second["packages"]])
            with zipfile.ZipFile(packages["cad"]) as archive:
                self.assertIn("EZ-CAD.exe", archive.namelist())
                self.assertNotIn("runtime/python.exe", archive.namelist())
            with zipfile.ZipFile(packages["runtime"]) as archive:
                self.assertIn("runtime/python.exe", archive.namelist())
                self.assertNotIn("runtime/Lib/site-packages/ezcad/__main__.py", archive.namelist())
            (build / "runtime/Lib/site-packages/ezcad/__main__.py").write_bytes(b"version two")
            third, new_packages = generate("v2")
            a = {p["group"]: p["sha256"] for p in first["packages"]}
            b = {p["group"]: p["sha256"] for p in third["packages"]}
            self.assertEqual(a["runtime"], b["runtime"])
            self.assertNotEqual(a["cad"], b["cad"])
            installed = activate(third, new_packages, root / "installation",
                                 health_check=lambda p: (p / "runtime/python.exe").is_file())
            for name, data in paths.items():
                if "__pycache__" in name:
                    self.assertFalse((installed / name).exists())
                elif name.endswith("__main__.py"):
                    self.assertEqual((installed / name).read_bytes(), b"version two")
                else:
                    self.assertEqual((installed / name).read_bytes(), data)

    def test_incomplete_build_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                split_payloads.package(root, root / "LICENSE", root / "out", "v1", "v1")


if __name__ == "__main__":
    unittest.main()
