import hashlib
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

# The embedded Windows interpreter intentionally excludes the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from installer import staged_install as install
    from installer.package_cache import ORIGIN
finally:
    sys.path.pop(0)


class StagedInstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.root = self.base / "install"

    def package(self, version, entries, group="cad"):
        path = self.base / (version + "-" + group + ".zip")
        with zipfile.ZipFile(path, "w") as z:
            for name, data in entries:
                # Explicit ZipInfo preserves raw backslashes on Windows;
                # writestr(str, ...) otherwise normalizes them to forward slashes.
                if isinstance(name, str):
                    name = zipfile.ZipInfo(name)
                    name.filename = name.orig_filename
                z.writestr(name, data)
        data = path.read_bytes()
        record = {"group": group, "name": path.name, "size": len(data),
                  "sha256": hashlib.sha256(data).hexdigest(),
                  "url": ORIGIN + version + "/" + path.name}
        return record, path

    def payload(self, version, entries=None):
        record, path = self.package(version, entries or [("app/version.txt", version)])
        return ({"schema": 1, "version": version, "tag": version, "packages": [record]},
                {"cad": path})

    def deploy(self, version, health=lambda p: True, entries=None):
        manifest, packages = self.payload(version, entries)
        return install.activate(manifest, packages, self.root, health_check=health)

    def test_fresh_update_and_rollback(self):
        self.assertIsNone(install.active_path(self.root))
        first = self.deploy("v1")
        def health(candidate):
            self.assertEqual(install.active_path(self.root), first)
            return (candidate / "app/version.txt").read_text() == "v2"
        second = self.deploy("v2", health)
        self.assertEqual(install.active_path(self.root), second)
        self.assertEqual((first / "app/version.txt").read_text(), "v1")
        self.assertEqual(install.rollback(self.root, health_check=lambda p: True), first)
        self.assertEqual(install.active_path(self.root), first)

    def test_failed_health_preserves_previous(self):
        first = self.deploy("v1")
        with self.assertRaises(RuntimeError):
            self.deploy("v2", lambda p: False)
        self.assertEqual(install.active_path(self.root), first)
        self.assertEqual(list((self.root / "versions").iterdir()), [first])

    def test_failed_pointer_replace_preserves_previous(self):
        first = self.deploy("v1")
        with patch.object(install.os, "replace", side_effect=OSError("simulated sharing violation")):
            with self.assertRaises(OSError):
                self.deploy("v2")
        self.assertEqual(install.active_path(self.root), first)
        self.assertFalse(list(self.root.glob(".active-*")))

    def test_interruption_after_pointer_replace_preserves_selected_payload(self):
        original = install._write_state
        self.deploy("v1")
        def interrupt(root, state):
            original(root, state)
            raise KeyboardInterrupt
        with patch.object(install, "_write_state", side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.deploy("v2")
        self.assertEqual((install.active_path(self.root) / "app/version.txt").read_text(), "v2")
        install.rollback(self.root, health_check=lambda p: True)
        self.assertEqual((install.active_path(self.root) / "app/version.txt").read_text(), "v1")

    def test_corrupt_archive_refused_before_activation(self):
        first = self.deploy("v1")
        manifest, packages = self.payload("v2")
        packages["cad"].write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "Unverified"):
            install.activate(manifest, packages, self.root, health_check=lambda p: True)
        self.assertEqual(install.active_path(self.root), first)

    def test_unsafe_archive_paths_and_symlinks(self):
        first = self.deploy("v1")
        link = zipfile.ZipInfo("link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for name in ("../escape", "/absolute", "C:/escape", "a\\b", "NUL.txt",
                     "file:stream", "folder./file", link):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.deploy("v2", entries=[(name, "bad")])
                self.assertEqual(install.active_path(self.root), first)
        self.assertFalse((self.base / "escape").exists())

    def test_package_overlap_and_case_collision(self):
        first = self.deploy("v1")
        for collision in ("app/file", "App/other", "app/FILE", "app"):
            with self.subTest(collision=collision):
                r1, p1 = self.package("v2", [("app/file", "one")])
                r2, p2 = self.package("v2", [(collision, "two")], "runtime")
                manifest = {"schema": 1, "version": "v2", "tag": "v2", "packages": [r1, r2]}
                with self.assertRaises(ValueError):
                    install.activate(manifest, {"cad": p1, "runtime": p2}, self.root,
                                     health_check=lambda p: True)
                self.assertEqual(install.active_path(self.root), first)

    def test_failed_rollback_preserves_current(self):
        self.deploy("v1")
        second = self.deploy("v2")
        with self.assertRaises(RuntimeError):
            install.rollback(self.root, health_check=lambda p: False)
        self.assertEqual(install.active_path(self.root), second)


if __name__ == "__main__":
    unittest.main()
