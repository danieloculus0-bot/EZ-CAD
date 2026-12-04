import hashlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("package_cache", Path(__file__).resolve().parents[1] / "installer" / "package_cache.py")
cache = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cache)


def manifest(data, tag="beta-1", group="cad"):
    return {"schema": 1, "version": tag, "tag": tag, "packages": [{
        "group": group, "name": "cad.zip", "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "url": cache.ORIGIN + tag + "/cad.zip"}]}


class Response(io.BytesIO):
    def __init__(self, data, status=200, headers=None):
        super().__init__(data)
        self.status = status
        self.headers = headers or {}


class PackageCacheTests(unittest.TestCase):
    def test_cross_release_cache_reuse_and_offline(self):
        data = b"same package"
        with tempfile.TemporaryDirectory() as tmp:
            calls = []
            def opener(request, timeout):
                calls.append(request.full_url)
                return Response(data)
            first = cache.acquire(manifest(data), tmp, opener=opener)
            second = cache.acquire(manifest(data, "beta-2"), tmp, opener=opener)
            third = cache.acquire(manifest(data, "beta-3"), tmp, offline=True, opener=opener)
            self.assertEqual(first, second)
            self.assertEqual(second, third)
            self.assertEqual(len(calls), 1)
            self.assertEqual(first["cad"].read_bytes(), data)

    def test_resume_after_short_response(self):
        data = b"123456789"
        m = manifest(data)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(IOError):
                cache.acquire(m, tmp, opener=lambda *a, **k: Response(data[:4]))
            partial = Path(tmp) / (m["packages"][0]["sha256"] + ".part")
            self.assertEqual(partial.read_bytes(), data[:4])
            def resume(request, timeout):
                self.assertEqual(request.get_header("Range"), "bytes=4-")
                return Response(data[4:], 206, {"Content-Range": "bytes 4-8/9"})
            result = cache.acquire(m, tmp, opener=resume)
            self.assertEqual(result["cad"].read_bytes(), data)
            self.assertFalse(partial.exists())

    def test_ignored_range_restarts(self):
        data = b"123456789"
        m = manifest(data)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(IOError):
                cache.acquire(m, tmp, opener=lambda *a, **k: Response(data[:4]))
            result = cache.acquire(m, tmp, opener=lambda *a, **k: Response(data))
            self.assertEqual(result["cad"].read_bytes(), data)

    def test_corruption_not_promoted_and_offline_refuses(self):
        m = manifest(b"good")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                cache.acquire(m, tmp, opener=lambda *a, **k: Response(b"evil"))
            self.assertEqual(list(Path(tmp).iterdir()), [])
            with self.assertRaises(FileNotFoundError):
                cache.acquire(m, tmp, offline=True, opener=lambda *a, **k: self.fail("offline network"))

    def test_invalid_range_does_not_append(self):
        m = manifest(b"123456")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(IOError):
                cache.acquire(m, tmp, opener=lambda *a, **k: Response(b"12"))
            with self.assertRaisesRegex(ValueError, "content range"):
                cache.acquire(m, tmp, opener=lambda *a, **k: Response(b"3456", 206, {"Content-Range": "bytes 1-4/6"}))
            self.assertEqual(next(Path(tmp).iterdir()).read_bytes(), b"12")

    def test_production_redirect_rejects_untrusted_origins(self):
        from urllib.request import Request
        redirect = cache.AssetRedirect()
        request = Request(cache.ORIGIN + "beta-1/cad.zip")
        for url in ("http://github.com/file", "https://github.com.evil.example/file",
                    "https://user@github.com/file", "https://github.com:444/file",
                    "https://example.com/file"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "Unapproved"):
                redirect.redirect_request(request, None, 302, "Found", {}, url)
        for host in ("release-assets.githubusercontent.com", "objects.githubusercontent.com"):
            url = "https://" + host + "/asset"
            self.assertEqual(redirect.redirect_request(request, None, 302, "Found", {}, url).full_url, url)

    def test_production_open_rejects_untrusted_initial_url(self):
        from urllib.request import Request
        from unittest.mock import patch
        with patch.object(cache, "build_opener") as build:
            with self.assertRaisesRegex(ValueError, "Unapproved"):
                cache.open_asset(Request("https://example.com/file"), timeout=1)
            build.assert_not_called()

    def test_manifest_validation_before_network(self):
        m = manifest(b"good")
        m["packages"][0]["url"] = "https://example.com/file"
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                cache.acquire(m, tmp, opener=lambda *a, **k: self.fail("unexpected network"))

    def test_incremental_two_package_update(self):
        runtime = b"unchanged runtime"
        first, second = b"old cad", b"new cad"
        with tempfile.TemporaryDirectory() as tmp:
            calls = []
            def combined(data, tag):
                m = manifest(data, tag)
                r = manifest(runtime, tag, "runtime")["packages"][0]
                r["name"] = "runtime.zip"
                r["url"] = cache.ORIGIN + tag + "/runtime.zip"
                m["packages"].append(r)
                return m
            def opener(request, timeout):
                calls.append(request.full_url)
                if request.full_url.endswith("runtime.zip"):
                    return Response(runtime)
                return Response(first if "/beta-1/" in request.full_url else second)
            a = cache.acquire(combined(first, "beta-1"), tmp, opener=opener)
            b = cache.acquire(combined(second, "beta-2"), tmp, opener=opener)
            self.assertEqual(len(calls), 3)
            self.assertEqual(a["runtime"], b["runtime"])
            self.assertEqual(b["cad"].read_bytes(), second)


if __name__ == "__main__":
    unittest.main()
