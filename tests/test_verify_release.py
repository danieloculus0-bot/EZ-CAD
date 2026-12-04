import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from installer.release_manifest import build_manifest
    from installer.verify_release import verify_release
finally:
    sys.path.pop(0)


class ReleaseVerificationTests(unittest.TestCase):
    def test_identity_and_all_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("EZ-CAD-application.zip", "EZ-CAD-runtime.zip",
                         "EZ-CAD-Bootstrap.exe", "EZ-CAD-Setup-x64.exe"):
                (root / name).write_bytes(name.encode())
            manifest = build_manifest("abc123", "bootstrap-preview-abc123",
                [("cad", root / "EZ-CAD-application.zip"),
                 ("runtime", root / "EZ-CAD-runtime.zip")])
            (root / "EZ-CAD-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            for name in ("EZ-CAD-manifest.json", "EZ-CAD-Bootstrap.exe", "EZ-CAD-Setup-x64.exe"):
                digest = hashlib.sha256((root / name).read_bytes()).hexdigest()
                (root / (name + ".sha256")).write_text(digest + "  " + name, encoding="ascii")
            self.assertEqual(verify_release(root, manifest["tag"], manifest["version"]), manifest)
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                verify_release(root, manifest["tag"], "other")
            for name in ("EZ-CAD-runtime.zip", "EZ-CAD-application.zip",
                         "EZ-CAD-Bootstrap.exe", "EZ-CAD-Setup-x64.exe", "EZ-CAD-manifest.json"):
                with self.subTest(name=name):
                    path = root / name
                    original = path.read_bytes()
                    path.write_bytes(b"tampered")
                    with self.assertRaises(ValueError):
                        verify_release(root, manifest["tag"], manifest["version"])
                    path.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
