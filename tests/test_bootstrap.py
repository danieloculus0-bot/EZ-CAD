import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from installer import bootstrap
    from installer.package_cache import ORIGIN
    from installer.staged_install import active_path
finally:
    sys.path.pop(0)


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "cache").mkdir()

    def seed(self, version):
        archive = self.root / (version + ".zip")
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("EZ-CAD.exe", version)
        data = archive.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        (self.root / "cache" / sha).write_bytes(data)
        return {"schema": 1, "version": version, "tag": version, "packages": [
            {"group": "cad", "name": archive.name, "sha256": sha,
             "size": len(data), "url": ORIGIN + version + "/" + archive.name}]}

    def test_offline_install_failed_update_rollback_and_launch(self):
        first = bootstrap.update(self.root, self.seed("v1"), offline=True,
                                 health=lambda p: True)
        with self.assertRaises(RuntimeError):
            bootstrap.update(self.root, self.seed("bad"), offline=True,
                             health=lambda p: False)
        self.assertEqual(active_path(self.root), first)
        second = bootstrap.update(self.root, self.seed("v2"), offline=True,
                                  health=lambda p: True)
        self.assertNotEqual(first, second)
        with patch.object(bootstrap.subprocess, "Popen") as spawn:
            bootstrap.launch(self.root)
            spawn.assert_called_once_with([str(second / "EZ-CAD.exe")], cwd=second)
        self.assertEqual(bootstrap.restore(self.root, health=lambda p: True), first)

    def test_lock_rejects_second_owner_and_releases_after_exception(self):
        with self.assertRaises(RuntimeError):
            with bootstrap.exclusive(self.root):
                with self.assertRaises(OSError):
                    with bootstrap.exclusive(self.root):
                        self.fail("second owner acquired lock")
                raise RuntimeError("failure")
        with bootstrap.exclusive(self.root):
            pass

    def test_health_rejects_incomplete_runtime(self):
        with patch.object(bootstrap.subprocess, "run") as run:
            self.assertFalse(bootstrap.health_check(self.root))
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
