import io
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from installer.release_fetch import fetch_manifest, discover_release, REQUIRED_ASSETS, RELEASES_API, MAX_BYTES
    from installer.package_cache import ORIGIN
finally:
    sys.path.pop(0)


class Response(io.BytesIO):
    status = 200
    def __init__(self, data, url):
        super().__init__(data)
        self.url = url
    def geturl(self):
        return self.url


def manifest(tag="beta-1"):
    return {"schema": 1, "version": tag, "tag": tag, "packages": [
        {"group": "cad", "name": "cad.zip", "size": 10, "sha256": "a" * 64,
         "url": ORIGIN + tag + "/cad.zip"}]}


class ReleaseFetchTests(unittest.TestCase):
    def test_exact_tag_and_github_asset_redirect(self):
        def open_(request, timeout):
            self.assertEqual(request.full_url, ORIGIN + "beta-1/EZ-CAD-manifest.json")
            return Response(json.dumps(manifest()).encode(),
                            "https://release-assets.githubusercontent.com/asset")
        self.assertEqual(fetch_manifest("beta-1", opener=open_), manifest())

    def test_invalid_tag_never_fetches(self):
        with self.assertRaises(ValueError):
            fetch_manifest("../bad", opener=lambda *a, **k: self.fail("network"))

    def test_mismatched_tag_rejected(self):
        with self.assertRaisesRegex(ValueError, "tag mismatch"):
            fetch_manifest("beta-1", opener=lambda *a, **k: Response(
                json.dumps(manifest("beta-2")).encode(), ORIGIN + "beta-1/EZ-CAD-manifest.json"))

    def test_untrusted_final_url(self):
        for url in ("http://github.com/asset", "https://example.com/asset",
                    "https://github.com.evil.test/asset"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "redirect"):
                fetch_manifest("beta-1", opener=lambda *a, **k: Response(b"{}", url))

    def test_oversize_rejected(self):
        with self.assertRaisesRegex(ValueError, "size limit"):
            fetch_manifest("beta-1", opener=lambda *a, **k: Response(
                b"x" * (MAX_BYTES + 1), ORIGIN + "beta-1/EZ-CAD-manifest.json"))


    def test_discovery_ignores_drafts_and_incomplete_assets(self):
        def release(tag, names, draft=False):
            return {"tag_name": tag, "draft": draft, "assets": [
                {"name": name, "state": "uploaded"} for name in names]}
        records = [release("draft", REQUIRED_ASSETS, True),
                   release("offline-only", ["EZ-CAD-Setup-x64.exe"]),
                   release("complete", REQUIRED_ASSETS)]
        def open_(request, timeout):
            self.assertEqual(request.full_url, RELEASES_API)
            return Response(json.dumps(records).encode(), RELEASES_API)
        self.assertEqual(discover_release(opener=open_), "complete")

    def test_discovery_refuses_unpublished_or_missing_release(self):
        with self.assertRaisesRegex(RuntimeError, "No published bootstrap"):
            discover_release(opener=lambda *a, **k: Response(b"[]", RELEASES_API))


if __name__ == "__main__":
    unittest.main()
