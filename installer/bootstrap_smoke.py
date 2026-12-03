"""Windows CI acceptance for the staged bootstrap using the real bundled CAD.

Two releases share the runtime ZIP. The second CAD ZIP adds a test-only
marker; this fixture is never published. All packages are verified locally.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

from installer.bootstrap import update, restore, health_check
from installer.release_manifest import build_manifest
from installer.split_payloads import package
from installer.staged_install import active_path


def seed(root, manifest, assets):
    cache = root / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    for record in manifest["packages"]:
        target = cache / record["sha256"]
        if not target.exists():
            shutil.copyfile(assets[record["group"]], target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=Path("build"))
    parser.add_argument("--license", type=Path, default=Path("LICENSE"))
    parser.add_argument("--bootstrap-exe", type=Path)
    args = parser.parse_args()
    executable = args.bootstrap_exe.resolve(strict=True) if args.bootstrap_exe else None
    with tempfile.TemporaryDirectory(prefix="ezcad-bootstrap-") as temp:
        base = Path(temp)
        root = base / "install"
        out = base / "assets"
        first = package(args.build, args.license, out, "smoke-1", "smoke-1")
        assets = {p["group"]: out / p["name"] for p in first["packages"]}
        seed(root, first, assets)
        def install_release(manifest):
            if executable is None:
                return update(root, manifest, offline=True)
            path = base / (manifest["tag"] + ".json")
            path.write_text(json.dumps(manifest), encoding="utf-8")
            subprocess.run([str(executable), "--root", str(root), "install",
                            "--manifest", str(path), "--offline"], check=True, timeout=600)
            return active_path(root)
        one = install_release(first)
        assert health_check(one)
        newer = base / "EZ-CAD-application.zip"
        shutil.copyfile(assets["cad"], newer)
        with zipfile.ZipFile(newer, "a") as z:
            z.writestr("bootstrap-ci-marker.txt", "second release")
        next_assets = {"cad": newer, "runtime": assets["runtime"]}
        second = build_manifest("smoke-2", "smoke-2", list(next_assets.items()))
        before = {p["group"]: p["sha256"] for p in first["packages"]}
        after = {p["group"]: p["sha256"] for p in second["packages"]}
        assert before["runtime"] == after["runtime"] and before["cad"] != after["cad"]
        seed(root, second, next_assets)
        assert len(list((root / "cache").iterdir())) == 3
        try:
            update(root, second, offline=True, health=lambda _: False)
        except RuntimeError:
            pass
        else:
            raise AssertionError("Failed candidate activated")
        assert active_path(root) == one
        if executable is not None:
            # A valid ZIP/digest is not enough: the candidate lacks its launcher
            # and must be rejected by the frozen executable's real health check.
            broken = base / "broken" / "EZ-CAD-application.zip"
            broken.parent.mkdir()
            with zipfile.ZipFile(broken, "w") as z:
                z.writestr("broken-marker.txt", "not a usable application")
            bad_assets = {"cad": broken, "runtime": assets["runtime"]}
            bad = build_manifest("smoke-broken", "smoke-broken", list(bad_assets.items()))
            seed(root, bad, bad_assets)
            bad_manifest = base / "broken.json"
            bad_manifest.write_text(json.dumps(bad), encoding="utf-8")
            result = subprocess.run([str(executable), "--root", str(root), "install",
                                     "--manifest", str(bad_manifest), "--offline"],
                                    check=False, timeout=600)
            assert result.returncode == 1, result.returncode
            assert active_path(root) == one
            assert list((root.resolve() / "versions").iterdir()) == [one]
            assert health_check(one)
        two = install_release(second)
        assert active_path(root) == two
        assert (two / "bootstrap-ci-marker.txt").read_text() == "second release"
        assert not (one / "bootstrap-ci-marker.txt").exists()
        if executable is None:
            assert restore(root) == one
        else:
            subprocess.run([str(executable), "--root", str(root), "rollback"],
                           check=True, timeout=180)
        assert active_path(root) == one
        print(json.dumps({"fresh_install": True, "offline_update": True,
                          "unchanged_runtime_digest": after["runtime"],
                          "runtime_bytes": next(p["size"] for p in second["packages"] if p["group"] == "runtime"),
                          "changed_cad_bytes": newer.stat().st_size,
                          "failed_update_preserved_active": True, "rollback": True,
                          "standalone_executable": executable is not None}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
