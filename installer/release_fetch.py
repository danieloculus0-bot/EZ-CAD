"""Retrieve a version-pinned release manifest from the EZ-CAD GitHub origin."""
import json
from urllib.parse import urlsplit
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler

from installer.package_cache import ORIGIN, TOKEN, validate_manifest

MAX_BYTES = 256 * 1024
HOSTS = {"github.com", "release-assets.githubusercontent.com",
         "objects.githubusercontent.com"}


def _approved(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in HOSTS
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443)):
        raise ValueError("Unapproved release redirect")


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _approved(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_manifest(tag, *, opener=None):
    if not isinstance(tag, str) or not TOKEN.fullmatch(tag):
        raise ValueError("Invalid release tag")
    url = ORIGIN + tag + "/EZ-CAD-manifest.json"
    if opener is None:
        opener = build_opener(ReleaseRedirect()).open
    with opener(Request(url, headers={"Accept-Encoding": "identity"}), timeout=30) as response:
        _approved(response.geturl())
        if response.status != 200:
            raise ValueError("Manifest download failed")
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Manifest exceeds size limit")
    manifest = json.loads(raw)
    validate_manifest(manifest)
    if manifest["tag"] != tag:
        raise ValueError("Manifest release tag mismatch")
    return manifest
