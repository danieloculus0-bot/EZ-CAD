import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("release_manifest", Path(__file__).resolve().parents[1] / "installer" / "release_manifest.py")
manifest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manifest)

class ReleaseManifestTests(unittest.TestCase):
    def test_digest_size_and_stable_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "runtime.zip"
            b = Path(tmp) / "cad.zip"
            a.write_bytes(b"runtime")
            b.write_bytes(b"cad")
            pairs = [("runtime", a), ("cad", b)]
            result = manifest.build_manifest("0.9.0-beta", "beta-1", pairs)
            self.assertEqual(result, manifest.build_manifest("0.9.0-beta", "beta-1", reversed(pairs)))
            self.assertEqual(result["packages"][0]["sha256"], hashlib.sha256(b"cad").hexdigest())
            self.assertEqual(result["packages"][0]["size"], 3)
            self.assertEqual(result["packages"][0]["url"], manifest.ORIGIN + "beta-1/cad.zip")
            b.write_bytes(b"cad2")
            updated = manifest.build_manifest("0.9.0-beta", "beta-2", pairs)
            self.assertEqual(result["packages"][1]["sha256"], updated["packages"][1]["sha256"])
            self.assertNotEqual(result["packages"][0]["sha256"], updated["packages"][0]["sha256"])

    def test_reject_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "runtime.zip"
            a.write_bytes(b"x")
            for version, tag, pairs in [
                ("../bad", "beta", [("runtime", a)]),
                ("beta", "../bad", [("runtime", a)]),
                ("beta", "beta", []),
                ("beta", "beta", [("runtime", a), ("Runtime", a)]),
                ("beta", "beta", [("../runtime", a)]),
            ]:
                with self.subTest(version=version, tag=tag, pairs=pairs):
                    with self.assertRaises(ValueError):
                        manifest.build_manifest(version, tag, pairs)
            a.write_bytes(b"")
            with self.assertRaises(ValueError):
                manifest.build_manifest("beta", "beta", [("runtime", a)])

if __name__ == "__main__":
    unittest.main()
